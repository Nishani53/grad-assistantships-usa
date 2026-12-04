"""Daily update: collect -> check -> publish.

Run locally with:   python -m pipeline.run
Useful options:     --no-search   (skip Tavily)   --no-ai (rules only)   --limit N
"""
from __future__ import annotations

import argparse
import re
import time
from datetime import date, timedelta

from . import ai, config, rules, sources, store, web
from . import pages as position_pages


def days_since(iso: str, today: date) -> int:
    try:
        return (today - date.fromisoformat(iso)).days
    except (TypeError, ValueError):
        return 10_000


def plan_checks(candidates: list[dict], state: dict, published: dict[str, dict], today: date) -> list[dict]:
    """Decide which pages to open today, most valuable first."""
    pages = state.setdefault("pages", {})
    queue, seen = [], set()

    def add(c, priority):
        norm = web.normalize_url(c["url"])
        if norm in seen:
            return
        info = pages.get(norm)
        if info and info.get("status") == "pasted":
            return  # added by hand from a post the robot cannot open (e.g. LinkedIn): never re-check it
        if info:
            status, age = info.get("status"), days_since(info.get("checked"), today)
            if status == "published" and age < config.RECHECK_PUBLISHED_AFTER_DAYS:
                return
            if status == "rejected" and age < config.RECHECK_REJECTED_AFTER_DAYS:
                return
            if status == "error" and info.get("fails", 0) >= 3 and age < config.RECHECK_REJECTED_AFTER_DAYS:
                return
        seen.add(norm)
        queue.append((priority, c))

    for c in candidates:
        if c["source"] in ("Watch list", "Submitted by a visitor"):
            add(c, 0)
        elif c.get("graduate_tag"):
            add(c, 1)
        elif c["source"] == "Web search":
            add(c, 3)
        else:
            add(c, 2)
    # Pages already published must be re-confirmed regularly even if no board lists them today.
    for norm, info in pages.items():
        if info.get("status") == "published":
            add(dict(url=info["url"], title=info.get("title", ""), snippet="", source=info.get("source", "Recheck"),
                     kind=info.get("kind", "posting"), text=""), 4)
    queue.sort(key=lambda x: x[0])
    return [c for _, c in queue]


def run(use_search=True, use_ai=True, limit=None, today=None) -> dict:
    today = today or date.today()
    started = time.monotonic()
    state = store.read_json(store.STATE, {"pages": {}, "pending": []})
    old_data = store.read_json(store.LISTINGS, {"listings": []})
    old_by_id = {x["id"]: x for x in old_data.get("listings", []) if isinstance(x, dict) and x.get("id")}
    pages = state.setdefault("pages", {})
    if not state.get("past_deadline_kept"):
        # Older versions rejected pages whose deadline had passed; give those another look.
        for info in pages.values():
            if info.get("status") == "rejected" and re.search(r"deadline|expired|passed", info.get("reason", ""), re.I):
                info["checked"] = "2000-01-01"
        state["past_deadline_kept"] = True
    if state.get("prompt_version", 1) < ai.PROMPT_VERSION:
        # The checker's instructions changed: re-check published pages with the new instructions.
        for info in pages.values():
            if info.get("status") == "published":
                info["hash"] = ""
                info["checked"] = "2000-01-01"
        state["prompt_version"] = ai.PROMPT_VERSION

    # 1. Collect -----------------------------------------------------------
    candidates, health = sources.collect_boards()
    if use_search:
        found, health["Web search (Tavily)"] = sources.search_tavily(today)
        candidates += found
    for url in store.read_manual_urls():
        candidates.append(sources.candidate(url, "", "Watch list", kind="page"))
    candidates += sources.collect_submissions()
    candidates += state.get("pending", [])

    # 2. Plan ----------------------------------------------------------------
    queue = plan_checks(candidates, state, old_by_id, today)
    gemini = ai.Gemini() if use_ai else ai.Gemini(api_key="")
    budget = limit if limit is not None else config.AI_CHECKS_PER_RUN
    mode = "AI" if gemini.available else "rules"
    print(f"[PLAN] {len(candidates)} candidates, {len(queue)} pages to open; checker = {mode}")

    listings_by_page: dict[str, list[dict]] = {}
    for item in old_by_id.values():
        listings_by_page.setdefault(web.normalize_url(item["url"]), []).append(item)

    stats = dict(opened=0, unchanged=0, ai_checks=0, rule_checks=0, published_pages=0, rejected_pages=0,
                 fetch_errors=0, carried_over=0)
    pending, quota_hit = [], False
    drop_log = []

    # 3. Check ----------------------------------------------------------------
    for c in queue:
        norm = web.normalize_url(c["url"])
        info = pages.get(norm, {})
        if quota_hit or (mode == "AI" and stats["ai_checks"] >= budget):
            if info.get("status") != "published":
                pending.append({k: v for k, v in c.items() if k != "text"})
            stats["carried_over"] += 1
            continue
        stats["opened"] += 1
        title, text = c.get("title", ""), c.get("text", "")
        if len(text) < 200:
            try:
                page_title, text = web.fetch_text(c["url"])
                title = title or page_title
            except web.FetchError as exc:
                stats["fetch_errors"] += 1
                fails = info.get("fails", 0) + 1
                pages[norm] = {**info, "url": c["url"], "status": info.get("status", "error") if fails < 3 else "error",
                               "fails": fails, "checked": info.get("checked", today.isoformat()),
                               "last_error": str(exc)[:120], "source": c["source"]}
                if fails >= 3:
                    listings_by_page.pop(norm, None)  # page gone for 3 runs: unpublish
                continue
        digest = store.text_hash(text)
        if info.get("status") == "published" and info.get("hash") == digest:
            for item in listings_by_page.get(norm, []):
                item["last_checked"] = today.isoformat()
                item["sources"] = sorted(set(item.get("sources", [])) | {c["source"]})
            pages[norm] = {**info, "checked": today.isoformat(), "fails": 0}
            stats["unchanged"] += 1
            continue

        checked_by = "rules"
        if mode == "AI":
            try:
                result = gemini.check_page(c["url"], title, text, today)
                stats["ai_checks"] += 1
                positions, reason, checked_by = result["positions"], result["reason"], "AI"
            except ai.QuotaExhausted:
                print("[AI] Daily quota reached - remaining pages wait for the next run")
                quota_hit = True
                if info.get("status") != "published":
                    pending.append({k: v for k, v in c.items() if k != "text"})
                stats["carried_over"] += 1
                continue
            except Exception as exc:  # noqa: BLE001
                print(f"[AI] error on {c['url'][:80]}: {str(exc)[:120]}")
                pages[norm] = {**info, "url": c["url"], "status": info.get("status", "error"),
                               "fails": info.get("fails", 0) + 1, "checked": today.isoformat(),
                               "last_error": str(exc)[:120], "source": c["source"]}
                continue
        else:
            verdict = rules.rule_verdict(title, text, c["url"], today)
            positions, reason = store.rule_positions(verdict), verdict["reason"]
            stats["rule_checks"] += 1

        new_items, drops = store.make_listings(positions, c["url"], c["source"], today, checked_by, old_by_id)
        drop_log += drops
        listings_by_page[norm] = new_items
        status = "published" if new_items else "rejected"
        stats["published_pages" if new_items else "rejected_pages"] += 1
        pages[norm] = {"url": c["url"], "title": title[:200], "source": c["source"], "kind": c.get("kind", "posting"),
                       "status": status, "checked": today.isoformat(), "hash": digest, "fails": 0,
                       "reason": reason[:200], "checked_by": checked_by}

    # 4. Publish -------------------------------------------------------------
    listings = store.finalize([x for items in listings_by_page.values() for x in items], today)
    # Forget very old rejected pages so state.json stays small.
    cutoff = (today - timedelta(days=365)).isoformat()
    state["pages"] = {k: v for k, v in pages.items() if v.get("status") == "published" or v.get("checked", "") >= cutoff}
    unique_pending, seen = [], set()
    for p in pending:
        n = web.normalize_url(p["url"])
        if n not in seen:
            seen.add(n)
            unique_pending.append(p)
    state["pending"] = unique_pending[: config.MAX_PENDING]

    report = dict(date=today.isoformat(), checker=mode, model=gemini.model or None, listings=len(listings),
                  minutes=round((time.monotonic() - started) / 60, 1), stats=stats, sources=health,
                  pending=len(state["pending"]), sample_drops=drop_log[:40])
    if not listings and old_by_id:
        raise SystemExit("[STOP] This run produced 0 listings while the site has some - refusing to wipe the site. "
                         "Check the log above for a broken source or key.")
    store.save_outputs(listings, state, report)
    print(f"[RESULT] {len(listings)} listings published | {stats}")
    try:  # each position's own page; a problem here never blocks the data update or the Facebook post
        position_pages.build(listings, today, previous=old_by_id)
    except Exception as exc:  # noqa: BLE001
        print(f"[PAGES] skipped: {exc}")
    return report


def main():
    ap = argparse.ArgumentParser(description="Update the graduate assistantship listings")
    ap.add_argument("--no-search", action="store_true", help="skip Tavily web search")
    ap.add_argument("--no-ai", action="store_true", help="use keyword rules instead of Gemini")
    ap.add_argument("--limit", type=int, default=None, help="max AI checks this run")
    a = ap.parse_args()
    run(use_search=not a.no_search, use_ai=not a.no_ai, limit=a.limit)


if __name__ == "__main__":
    main()

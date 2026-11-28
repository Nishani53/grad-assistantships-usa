"""Collect candidate postings from known boards and from web search.

Every collector returns a list of "candidates":
    {url, title, snippet, source, kind, text}
kind  = "posting" (one position per page) or "page" (may list several)
text  = page text if we already have it (saves a download), else ""
"""
from __future__ import annotations

import math
import os
import re
from datetime import date

import feedparser
import requests

from . import config, rules, web


def candidate(url, title, source, snippet="", kind="posting", text=""):
    return dict(url=url, title=web.clean(title)[:300], snippet=web.clean(snippet)[:800],
                source=source, kind=kind, text=text)


# --------------------------------------------------------------------------
# Texas A&M Natural Resources Job Board
# --------------------------------------------------------------------------
def parse_tamu(html: str, source: str) -> list[dict]:
    """The search page holds each job as a tab (#job-ID) plus a hidden panel with full details."""
    soup = web.soup_of(html)
    out, seen = [], set()
    for anchor in soup.select('a[id^="job-"][id$="-result"]'):
        m = re.fullmatch(r"job-(\d+)-result", anchor.get("id", ""))
        if not m or m.group(1) in seen:
            continue
        job_id = m.group(1)
        panel = soup.find(id=f"job-{job_id}")
        heading = anchor.find(["h2", "h3", "h4", "h5", "h6"]) or (panel.find(["h2", "h3", "h4", "h5"]) if panel else None)
        title = web.clean(heading.get_text(" ")) if heading else ""
        if not title:
            continue
        seen.add(job_id)
        panel_text = web.clean(panel.get_text(" ")) if panel else ""
        employer = web.clean(anchor.find("p").get_text(" ")) if anchor.find("p") else ""
        c = candidate(f"https://jobs.rwfm.tamu.edu/view-job/?id={job_id}", title, source,
                      snippet=f"{employer} {panel_text[:500]}", text=f"{title}\n{employer}\n{panel_text}")
        # The board tags graduate postings explicitly - a strong, free signal.
        c["graduate_tag"] = bool(re.search(r"Tags:.{0,80}Graduate Opportunities", panel_text, re.I))
        out.append(c)
    return out


def collect_tamu(board) -> list[dict]:
    found, ids = [], set()
    for page in range(1, board.get("pages", 3) + 1):
        r = web.get(board["url"].format(page=page))
        items = parse_tamu(r.text, board["name"])
        new = [c for c in items if c["url"] not in ids]
        if not new:
            break
        ids.update(c["url"] for c in new)
        found.extend(new)
    return [c for c in found if c.get("graduate_tag") or rules.looks_graduate(c["title"], c["snippet"], mixed=True)]


# --------------------------------------------------------------------------
# Generic collectors
# --------------------------------------------------------------------------
def parse_links(html: str, base_url: str, board) -> list[dict]:
    soup = web.soup_of(html)
    pattern = re.compile(board.get("link_pattern") or ".", re.I)
    base_norm = web.normalize_url(base_url)
    out, seen = [], set()
    for a in soup.select("a[href]"):
        href = web.absolute(base_url, a.get("href"))
        if not web.safe_url(href) or "#" in href.split("/")[-1][:1]:
            continue
        norm = web.normalize_url(href)
        if norm in seen or norm == base_norm or not pattern.search(href):
            continue
        title = web.clean(a.get_text(" "))
        container = a.find_parent(["li", "tr", "article", "div"])
        snippet = web.clean(container.get_text(" "))[:600] if container else ""
        if not rules.looks_graduate(title, snippet, mixed=board.get("mixed", True)):
            continue
        seen.add(norm)
        out.append(candidate(href, title, board["name"], snippet=snippet))
    return out[:80]


def collect_links(board) -> list[dict]:
    r = web.get(board["url"])
    found = parse_links(r.text, board["url"], board)
    if not found:
        # The site's layout may have changed: fall back to any graduate-looking link on the same site.
        host = re.escape(web.host_of(board["url"]))
        found = parse_links(r.text, board["url"], dict(board, link_pattern=rf"^https?://(?:www\.)?{host}/"))
    return found


def collect_rss(board) -> list[dict]:
    r = web.get(board["url"])
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries[:150]:
        title, link = e.get("title", ""), e.get("link", "")
        summary = web.html_to_text(e.get("summary", ""))[1] if e.get("summary") else ""
        if web.safe_url(link) and rules.looks_graduate(title, summary, mixed=board.get("mixed", True)):
            out.append(candidate(link, title, board["name"], snippet=summary))
    return out


def collect_page(board) -> list[dict]:
    """A department/lab page: check the page itself, and every position it links to on the same site.

    Many pages show only titles and link to each position's own page, so following the
    links catches positions whose details are not on the main page.
    """
    r = web.get(board["url"])
    title, text = web.html_to_text(r.text)
    found = [candidate(board["url"], title or board["name"], board["name"], kind="page", text=text)]
    host = re.escape(web.host_of(board["url"]))
    links = parse_links(r.text, board["url"], dict(name=board["name"], mixed=True,
                                                  link_pattern=rf"^https?://(?:www\.)?{host}/"))
    return found + links[:25]


COLLECTORS = {"tamu": collect_tamu, "links": collect_links, "rss": collect_rss, "page": collect_page}


def collect_boards() -> tuple[list[dict], dict]:
    """Run every board. Returns (candidates, health report)."""
    all_found, health = [], {}
    for board in config.BOARDS:
        try:
            found = COLLECTORS[board["kind"]](board)
            health[board["name"]] = {"ok": True, "candidates": len(found)}
            all_found.extend(found)
            print(f"[BOARD] {board['name']}: {len(found)} candidates")
        except Exception as exc:  # noqa: BLE001 - one broken board must not stop the rest
            health[board["name"]] = {"ok": False, "candidates": 0, "error": str(exc)[:200]}
            print(f"[BOARD] {board['name']}: FAILED - {str(exc)[:160]}")
    return all_found, health


# --------------------------------------------------------------------------
# Positions submitted by visitors through GitHub Issues (label: submission)
# --------------------------------------------------------------------------
URL_IN_TEXT = re.compile(r"https?://[^\s<>()\"']+")


def collect_submissions() -> list[dict]:
    """Read open issues labelled 'submission' and check every link in them.

    Uses the GITHUB_TOKEN that GitHub Actions provides automatically.
    Submissions still go through the same AI check, so spam is not published.
    """
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repo or not token:
        return []
    try:
        r = requests.get(f"https://api.github.com/repos/{repo}/issues",
                         params={"labels": "submission", "state": "open", "per_page": 50},
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                         timeout=30)
        r.raise_for_status()
    except requests.RequestException as exc:
        print(f"[SUBMIT] could not read issues: {str(exc)[:100]}")
        return []
    out = []
    for issue in r.json():
        for url in URL_IN_TEXT.findall(f"{issue.get('title', '')} {issue.get('body') or ''}")[:5]:
            url = url.rstrip(".,;")
            if web.safe_url(url) and "github.com" not in url:
                out.append(candidate(url, "", "Submitted by a visitor", kind="page"))
    print(f"[SUBMIT] {len(out)} submitted links")
    return out


# --------------------------------------------------------------------------
# Web search (Tavily)
# --------------------------------------------------------------------------
def todays_queries(today: date, n: int) -> list[str]:
    """Rotate through every topic x pattern combination, n per day."""
    combos = [p.format(topic=t) for p in config.SEARCH_PATTERNS for t in config.SEARCH_TOPICS]
    # Interleave so one day's batch covers many different topics.
    step = next(s for s in (41, 43, 47, 53, 1) if math.gcd(s, len(combos)) == 1)
    combos = [combos[(i * step) % len(combos)] for i in range(len(combos))]
    start = (today.toordinal() * n) % len(combos)
    return [combos[(start + i) % len(combos)] for i in range(min(n, len(combos)))]


def search_tavily(today: date, api_key: str | None = None) -> tuple[list[dict], dict]:
    key = (api_key or os.environ.get("TAVILY_API_KEY", "")).strip()
    if not key:
        print("[SEARCH] TAVILY_API_KEY not set - web search skipped")
        return [], {"ok": False, "candidates": 0, "error": "no API key"}
    out, seen, ok, errors = [], set(), 0, []
    jobs = [(q, "Web search", {"exclude_domains": config.SEARCH_EXCLUDE_DOMAINS})
            for q in todays_queries(today, config.TAVILY_SEARCHES_PER_RUN)]
    jobs += [(s["query"], s["name"], {"include_domains": [s["domain"]]}) for s in config.SITE_SEARCHES]
    for query, label, extra in jobs:
        try:
            r = requests.post("https://api.tavily.com/search", timeout=60,
                              headers={"Authorization": f"Bearer {key}"},
                              json={"query": query, "search_depth": "basic", "topic": "general",
                                    "max_results": config.TAVILY_RESULTS_PER_SEARCH, "time_range": "month",
                                    "include_raw_content": True, **extra})
            if r.status_code in (401, 403):
                return out, {"ok": False, "candidates": len(out), "error": f"Tavily rejected the key (HTTP {r.status_code})"}
            if r.status_code == 429 or r.status_code == 432:
                errors.append("Tavily quota/limit reached")
                break
            r.raise_for_status()
            ok += 1
            for res in r.json().get("results", []):
                url = res.get("url", "")
                norm = web.normalize_url(url)
                if not web.safe_url(url) or norm in seen:
                    continue
                seen.add(norm)
                title, snippet = res.get("title", ""), res.get("content", "")
                if not rules.looks_graduate(title, snippet, mixed=True):
                    continue
                out.append(candidate(url, title, label, snippet=snippet,
                                     kind="page", text=web.clean(res.get("raw_content") or "")[:20000]))
        except (requests.RequestException, ValueError) as exc:
            errors.append(str(exc)[:120])
    print(f"[SEARCH] {ok} searches done, {len(out)} candidates")
    return out, {"ok": ok > 0, "candidates": len(out), "searches": ok,
                 **({"error": "; ".join(errors[:3])} if errors else {})}

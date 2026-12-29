"""One-off announcements on Facebook and Instagram, written by hand in announce/posts.json.

Facebook: scheduled in advance (up to a week), so it can be seen and changed in Meta Business Suite.
Instagram: cannot be scheduled by a program, so it is posted by the first run after the time has come.
Each announcement is posted once per platform; the record is data/announced.json.

    python -m pipeline.announce [--preview]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import instagram as ig

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "announce"
RECORD = ROOT / "data" / "announced.json"
AHEAD = timedelta(days=7)         # Facebook: hand the post over at most a week before
LEAD = timedelta(minutes=20)      # Facebook wants at least 10 minutes
LATE = timedelta(days=2)          # never post something more than two days late


def facebook(page_id: str, token: str, text: str, png: bytes, when: datetime | None) -> str:
    data = {"message": text, "access_token": token}
    if when:
        data.update(published="false", scheduled_publish_time=str(int(when.timestamp())))
    r = requests.post(f"{ig.GRAPH}/{page_id}/photos", data=data, files={"source": ("post.png", png, "image/png")}, timeout=120)
    d = ig._check(r, "Facebook post")
    return d.get("post_id") or d["id"]


def run(posts: list[dict], record: dict, now: datetime, page_id: str, token: str, ig_id: str, preview: bool = False) -> int:
    errors = 0
    for p in posts:
        when = datetime.fromisoformat(p["when"])
        done = record.setdefault(p["id"], {})
        if preview:
            for k in ("facebook", "instagram"):
                size = (FOLDER / p[k]["image"]).stat().st_size // 1024
                print(f"--- {k}, {when:%Y-%m-%d %H:%M} UTC, picture {p[k]['image']} ({size} KB), already done: {done.get(k, 'no')} ---\n{p[k]['text']}\n")
            continue
        if now > when + LATE:
            continue
        for k in ("facebook", "instagram"):
            if done.get(k) or (k == "facebook" and now < when - AHEAD) or (k == "instagram" and now < when):
                continue
            try:
                png = (FOLDER / p[k]["image"]).read_bytes()
                if k == "facebook":
                    later = when if now < when - LEAD else None
                    done[k] = facebook(page_id, token, p[k]["text"], png, later)
                    print(f"Facebook: {p['id']} " + (f"scheduled for {when:%Y-%m-%d %H:%M} UTC" if later else "posted") + f" ({done[k]}).")
                else:
                    done[k] = ig.publish(ig_id, token, {"image_url": ig.hosted_png(page_id, token, png), "caption": p[k]["text"]})
                    print(f"Instagram: {p['id']} posted ({done[k]}).")
            except Exception as e:  # noqa: BLE001  (the other platform still gets its turn)
                errors += 1
                print(f"{k}: {p['id']} failed. {e}", file=sys.stderr)
        if not done.get("instagram") and now < when:
            print(f"Instagram: {p['id']} waits until {when:%Y-%m-%d %H:%M} UTC.")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    a = ap.parse_args(argv)
    page_id, token, ig_id = (os.environ.get(k, "").strip() for k in ("FB_PAGE_ID", "FB_PAGE_TOKEN", "IG_USER_ID"))
    posts = json.loads((FOLDER / "posts.json").read_text(encoding="utf-8"))
    record = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else {}
    preview = a.preview or not (page_id and token and ig_id)
    before = json.dumps(record)
    errors = run(posts, record, datetime.now(timezone.utc), page_id, token, ig_id, preview)
    record = {k: v for k, v in record.items() if v}
    if not preview and json.dumps(record) != before:
        RECORD.write_text(json.dumps(record, indent=1), encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

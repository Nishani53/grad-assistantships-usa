"""Polite web fetching and text helpers.

* Identifies itself with a clear User-Agent.
* Respects robots.txt.
* Waits a moment between requests to the same website.
* Turns HTML (and PDF) into plain text.
"""
from __future__ import annotations

import io
import re
import time
from urllib import robotparser
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from . import config

MAX_BYTES = 3_000_000
TIMEOUT = 20
PER_HOST_DELAY = 1.0  # seconds between requests to the same website

_session = requests.Session()
_session.headers.update({"User-Agent": config.USER_AGENT, "Accept-Language": "en-US,en;q=0.8"})
_robots: dict[str, robotparser.RobotFileParser | None] = {}
_last_hit: dict[str, float] = {}


class FetchError(Exception):
    pass


def clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def safe_url(url: str) -> bool:
    try:
        p = urlparse(url)
        return p.scheme in ("http", "https") and bool(p.netloc)
    except (ValueError, TypeError):
        return False


_TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|source$)", re.I)


def normalize_url(url: str) -> str:
    """A stable form of a URL used to recognise the same page twice."""
    try:
        p = urlparse(url.strip())
        query = [(k, v) for k, v in parse_qsl(p.query) if not _TRACKING.match(k)]
        host = p.netloc.lower().removeprefix("www.")
        path = p.path.rstrip("/") or "/"
        return urlunparse(("https", host, path, "", urlencode(sorted(query)), ""))
    except (ValueError, TypeError, AttributeError):
        return str(url)


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def allowed_by_robots(url: str) -> bool:
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            r = _session.get(base + "/robots.txt", timeout=10)
            if r.status_code >= 400:
                rp = None  # no robots.txt -> allowed
            else:
                rp.parse(r.text.splitlines())
        except requests.RequestException:
            rp = None
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(config.USER_AGENT, url)


def get(url: str) -> requests.Response:
    """Fetch a URL politely. Raises FetchError on any problem."""
    if not safe_url(url):
        raise FetchError("unsafe URL")
    if not allowed_by_robots(url):
        raise FetchError("blocked by robots.txt")
    host = host_of(url)
    wait = PER_HOST_DELAY - (time.monotonic() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.monotonic()
    try:
        r = _session.get(url, timeout=TIMEOUT, stream=True)
        content = r.raw.read(MAX_BYTES + 1, decode_content=True)
    except requests.RequestException as exc:
        raise FetchError(str(exc)[:160]) from exc
    if len(content) > MAX_BYTES:
        raise FetchError("page too large")
    r._content = content  # make .text / .content work after streaming
    if r.status_code >= 400:
        raise FetchError(f"HTTP {r.status_code}")
    return r


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def html_to_text(html: str) -> tuple[str, str]:
    """Return (page_title, main_text) from HTML."""
    soup = soup_of(html)
    title = clean(soup.title.get_text()) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "form", "svg", "iframe"]):
        tag.decompose()
    main = soup.select_one("main") or soup.select_one("article") or soup.select_one("#content") or soup.body or soup
    return title, clean(main.get_text(" ", strip=True))


def pdf_to_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return clean(" ".join((page.extract_text() or "") for page in reader.pages[:6]))
    except Exception:  # noqa: BLE001 - any broken PDF is just skipped
        return ""


def fetch_text(url: str) -> tuple[str, str]:
    """Download a page (HTML or PDF) and return (title, text)."""
    r = get(url)
    ctype = r.headers.get("Content-Type", "").lower()
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        return "", pdf_to_text(r.content)
    if "html" not in ctype and "xml" not in ctype and "text" not in ctype and ctype:
        raise FetchError(f"unsupported content type {ctype[:40]}")
    return html_to_text(r.text)


def absolute(base: str, href: str) -> str:
    return urljoin(base, href or "")

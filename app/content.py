import re
from dataclasses import dataclass
from html import unescape

import httpx
from trafilatura import extract

ARTICLE_TIMEOUT_SECONDS = 15.0

# Refusals aimed at servers. The page usually opens in a reader's browser.
REFUSED_STATUS = frozenset({401, 403, 405, 406, 429, 503})

_META = re.compile(r"<meta\s[^>]*>", re.I)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_LANGUAGE = re.compile(r"<html[^>]*\slang=[\"']?([a-zA-Z]{2})", re.I)
# schema.org flag publishers set for search engines on subscriber-only pages.
_PAYWALL = re.compile(r"[\"']isAccessibleForFree[\"']\s*:\s*[\"']?false", re.I)


@dataclass(frozen=True)
class Page:
    title: str | None = None
    text: str | None = None
    language: str | None = None
    paywalled: bool = False
    refused: bool = False


def _download(url: str) -> httpx.Response | None:
    try:
        return httpx.get(
            url,
            follow_redirects=True,
            timeout=ARTICLE_TIMEOUT_SECONDS,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 "
                    "(X11; Linux x86_64) "
                    "AppleWebKit/537.36 "
                    "(KHTML, like Gecko) "
                    "Chrome/140.0 Safari/537.36"
                )
            },
        )
    except httpx.HTTPError:
        return None


def _page_title(html: str) -> str | None:
    head = html[:200_000]
    found = None

    for tag in _META.findall(head):
        if re.search(r"[\"']og:title[\"']", tag, re.I):
            content = re.search(r"content=(\"[^\"]*\"|'[^']*')", tag, re.I | re.S)
            found = content[1][1:-1] if content else None
            break

    if not found:
        match = _TITLE.search(head)
        found = match[1] if match else None

    if not found:
        return None

    title = " ".join(unescape(found).split())
    # "Headline | Site" and "Headline - Site": the site is shown on its own line.
    head_part, separator, tail = title.rpartition(" | ")

    if not separator:
        head_part, separator, tail = title.rpartition(" - ")

    if separator and len(tail.split()) <= 3 and len(head_part.split()) >= 4:
        title = head_part

    return title or None


def read_page(url: str) -> Page:
    """The page as a reader without a subscription gets it. Never stored."""
    response = _download(url)

    if response is None:
        return Page()

    try:
        response.raise_for_status()
    except httpx.HTTPStatusError:
        return Page(refused=response.status_code in REFUSED_STATUS)

    html = response.text

    if not html.strip():
        return Page()

    text = extract(
        html,
        url=url,
        include_comments=False,
        include_tables=False,
        favor_recall=True,
    )
    language = _LANGUAGE.search(html[:5000])

    return Page(
        title=_page_title(html),
        text=(text or "").strip() or None,
        language=language[1].lower() if language else None,
        paywalled=_PAYWALL.search(html) is not None,
    )


def fetch_article_content(url: str) -> str | None:
    return read_page(url).text

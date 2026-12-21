"""Link identity: when two addresses are the same page, and whose page it is."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref_src", "smid", "partner")
_SITE_NAMES = {
    "github.com": "GitHub",
    "gist.github.com": "GitHub",
    "arxiv.org": "arXiv",
    "huggingface.co": "Hugging Face",
    "openai.com": "OpenAI",
    "anthropic.com": "Anthropic",
    "deepmind.google": "Google DeepMind",
    "blog.google": "Google",
    "apple.com": "Apple",
    "microsoft.com": "Microsoft",
    "lwn.net": "LWN",
}


def _is_tracking(name: str) -> bool:
    return name.casefold().startswith(_TRACKING)


def clean_url(url: str) -> str:
    """The same address without tracking parameters."""
    parts = urlsplit(url.strip())

    if not parts.query:
        return urlunsplit(parts)

    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k)
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.").casefold()


def url_key(url: str) -> str:
    """Equal for addresses that differ only in scheme, www, slash or fragment."""
    parts = urlsplit(clean_url(url))
    query = f"?{parts.query}" if parts.query else ""
    return f"{host(url)}{parts.path.rstrip('/')}{query}"


def on_domain(url: str, domains: list[str]) -> bool:
    name = host(url)
    return any(name == domain or name.endswith(f".{domain}") for domain in domains)


def source_sites(sources: list[dict]) -> dict[str, str]:
    """Address prefix of each configured source, so its pages keep one name."""
    return {
        source.get("site") or host(source["url"]).removeprefix("feeds."): source["name"]
        for source in sources
    }


def site_name(url: str, sites: dict[str, str] | None = None) -> str:
    """Who published a page found through an aggregator."""
    key = url_key(url)

    for prefix, source in (sites or {}).items():
        if key == prefix or key.startswith(f"{prefix}/") or key.startswith(f"{prefix}?"):
            return source

    name = host(url)
    return _SITE_NAMES.get(name, name)

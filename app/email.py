import html
import os
import time
import uuid
from datetime import datetime
from email.utils import parseaddr
from urllib.parse import urlsplit

import httpx

from app.db import _parse_article_datetime
from app.notes import note_paragraphs
from app.publication import site_url
from app.share import edition_date, share_links

RESEND_API_URL = "https://api.resend.com/emails"
RESEND_TIMEOUT_SECONDS = 15.0
RESEND_RETRY_WAITS = (1.0, 4.0)
MAX_RETRY_AFTER_SECONDS = 10.0
# Both arrive as 429, but only the per-second limit is worth waiting for.
_QUOTA_ERRORS = ("daily_quota_exceeded", "monthly_quota_exceeded")
DEFAULT_FROM = "Tech Digest <digest@digest.joaoac.com>"

# Web fonts do not load in Gmail; the system stack stays closest to the site's sans.
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Helvetica Neue', Helvetica, Arial, sans-serif"

# Same tokens as digest.joaoac.com (digest/src/styles/global.css).
PAPER = "#ffffff"
CANVAS = "#f5f5f7"
INK = "#1d1d1f"
COPY = "#424245"
MUTED = "#606065"
FAINT = "#68686e"
LINE = "#e5e5ea"

ACCENT = "#c4fa45"
_WEEKDAYS = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)
_MONTHS = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)
_MONTHS_SHORT = tuple(month[:3] for month in _MONTHS)
_TOPICS = {
    "Databases": "bancos de dados",
    "Systems": "sistemas",
    "AI models": "modelos de IA",
    "AI agents": "agentes de IA",
    "AI-assisted engineering": "engenharia com IA",
    "Developer tools": "ferramentas para devs",
    "Software engineering": "engenharia de software",
    "Engineering culture": "cultura de engenharia",
    "Security": "segurança",
    "Big tech developments": "novidades das big techs",
    "Apple": "Apple",
    "AI research": "pesquisa em IA",
    "Startups & SaaS": "startups e SaaS",
    "Tech business strategy": "estratégia de negócios",
    "Tech industry market": "mercado de tecnologia",
    "Software industry": "indústria de software",
    "Developer careers": "carreira em desenvolvimento",
    "Open source": "open source",
    "Languages & frameworks": "linguagens e frameworks",
    "Developer infrastructure": "infraestrutura para devs",
    "Self-hosting & local AI": "hospedagem própria e IA local",
    "Privacy": "privacidade",
    "Interesting software": "software interessante",
    "Deep infrastructure": "infraestrutura avançada",
    "Theoretical AI": "IA teórica",
    "Hardware projects": "projetos de hardware",
    "Generic consumer tech": "tecnologia de consumo",
    "Routine corporate news": "notícias corporativas",
    "Crypto & Web3": "cripto e Web3",
    "Gadget reviews": "análises de dispositivos",
    "Entertainment & culture": "entretenimento e cultura",
}


def localized_topic(value: str) -> str:
    return " · ".join(_TOPICS.get(part, part) for part in value.split(" · "))


def _get_api_key() -> str:
    api_key = os.getenv(
        "RESEND_API_KEY",
        "",
    ).strip()

    if not api_key:
        raise RuntimeError("RESEND_API_KEY is not configured")

    return api_key


def _get_recipients() -> list[str]:
    raw = os.getenv("RESEND_TO", "")

    recipients = [item.strip() for item in raw.split(",") if item.strip()]

    if not recipients:
        raise RuntimeError("RESEND_TO is not configured")

    return recipients


def _get_from() -> str:
    sender = os.getenv(
        "RESEND_FROM",
        "",
    ).strip()

    return sender or DEFAULT_FROM


def sender_address() -> str:
    return parseaddr(_get_from())[1].lower()


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _sans(weight: int = 400) -> str:
    return f"font-family:{FONT_SANS};font-weight:{weight};"


def _format_calendar_date(
    value: datetime,
    with_weekday: bool = False,
) -> str:
    label = f"{value.day} de {_MONTHS[value.month - 1]} de {value.year}"

    if not with_weekday:
        return label

    return f"{_WEEKDAYS[value.weekday()]}, {label}"


def _format_edition_date(
    value: datetime,
) -> tuple[str, str]:
    weekday = _WEEKDAYS[value.weekday()]
    long_date = f"{value.day} de {_MONTHS[value.month - 1]} de {value.year}"
    return weekday, long_date


def _format_article_date(
    value: str | None,
) -> str | None:
    parsed = _parse_article_datetime(value)

    if parsed is None:
        return None

    local = parsed.astimezone()

    return f"{local.day} {_MONTHS_SHORT[local.month - 1]}".lower()


SUBJECT_TITLE_LIMIT = 90
PREHEADER_TITLE_LIMIT = 60


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text

    cut = text[: limit - 1]
    # Break on a word when there is one to break on.
    head = cut.rsplit(" ", 1)[0] if " " in cut else cut

    return head.rstrip(" ,;:-") + "…"


def digest_subject(
    sent_at: datetime | None = None,
    articles: list[dict] | None = None,
) -> str:
    sent_at = sent_at or datetime.now().astimezone()
    first = (articles or [{}])[0]
    lead = _clean(first.get("title_pt_br") or first.get("title"))

    if not lead:
        return "Tech Digest, " + _format_calendar_date(sent_at)

    # The news itself, nothing before it: inboxes cut the line from the right.
    return _shorten(" ".join(lead.split()), SUBJECT_TITLE_LIMIT)


def digest_preheader(articles: list[dict]) -> str:
    """The line inboxes show after the subject: what else is inside."""
    titles = (_clean(a.get("title_pt_br") or a.get("title")) for a in articles[1:])
    others = [_shorten(" ".join(title.split()), PREHEADER_TITLE_LIMIT) for title in titles if title]
    return "E mais: " + " · ".join(others) if others else ""


def _article_href(url: str) -> str:
    if url.startswith(("http://", "https://")):
        return url
    return ""


def _edition_stamp(value: datetime) -> str:
    weekday = _WEEKDAYS[value.weekday()].removesuffix("-feira")
    return f"{weekday}, {value.day} {_MONTHS_SHORT[value.month - 1]}"


def _clean(value: object) -> str:
    return str(value or "").strip()


def _story_meta(
    article: dict,
    show_score: bool,
    show_topics: bool,
) -> str:
    source = _clean(article.get("source"))
    published = _format_article_date(article.get("published_at"))
    why = localized_topic(_clean(article.get("why_interesting")))
    parts = [part for part in (source, published, why) if part]

    if show_topics:
        topics = (localized_topic(_clean(topic)) for topic in article.get("topics") or [])
        parts.extend(topic for topic in topics if topic)

    if show_score and article.get("relevance_score") is not None:
        parts.append(f"nota {article['relevance_score']}")

    return " · ".join(parts)


FEATURED_LABEL = "destaque do dia"
MORE_LABEL = "e mais"


def _row(content: str, top: int = 0) -> str:
    # Spacing lives on the cell: Outlook ignores margins on most other elements.
    return f'<tr><td style="padding-top:{top}px;">{content}</td></tr>'


def _text(content: str, size: int, line: int, color: str, weight: int = 400, top: int = 0) -> str:
    return (
        f'<p style="margin:{top}px 0 0;{_sans(weight)}font-size:{size}px;line-height:{line}px;'
        f'color:{color};">{content}</p>'
    )


def _tag(label: str) -> str:
    return (
        f'<span style="background-color:{ACCENT};padding:4px 8px;border-radius:4px;{_sans(700)}'
        f'font-size:13px;line-height:22px;color:{INK};">{label}</span>'
    )


def _linked(label: str, href: str) -> str:
    if not href:
        return _esc(label)
    return f'<a href="{_esc(href)}" style="color:{INK};text-decoration:none;">{_esc(label)}</a>'


def _site_name(href: str) -> str:
    return (urlsplit(href).hostname or "").removeprefix("www.")


def _render_button(label: str, href: str) -> str:
    # The color sits on the cell, so the button survives clients that drop link padding.
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td bgcolor="{ACCENT}" style="background-color:{ACCENT};border-radius:8px;">'
        f'<a href="{_esc(href)}" style="display:inline-block;padding:12px 20px;{_sans(700)}'
        f'font-size:15px;line-height:20px;color:{INK};text-decoration:none;">'
        f"{_esc(label)}&nbsp;&rarr;</a></td></tr></table>"
    )


def _title(article: dict) -> str:
    return _clean(article.get("title_pt_br") or article.get("title")) or "sem título"


def _render_lead(article: dict, show_score: bool, show_topics: bool, labeled: bool) -> str:
    href = _article_href(_clean(article.get("url")))
    meta = _story_meta(article, show_score, show_topics)
    rows = []

    if labeled:
        rows.append(_row(_tag(FEATURED_LABEL), top=28))

    rows.append(
        _row(
            f'<h1 class="lead" style="margin:0;{_sans(800)}font-size:30px;line-height:36px;'
            f'letter-spacing:-0.02em;color:{INK};">{_linked(_title(article), href)}</h1>',
            top=14 if labeled else 28,
        )
    )

    if meta:
        rows.append(_row(_text(_esc(meta), 14, 20, MUTED), top=10))

    if href:
        rows.append(_row(_render_button(f"ler em {_site_name(href)}", href), top=20))

    return "\n".join(rows)


def _render_story(number: int, article: dict, show_score: bool, show_topics: bool) -> str:
    href = _article_href(_clean(article.get("url")))
    meta = _story_meta(article, show_score, show_topics)
    border = f"border-top:1px solid {LINE};"

    return (
        "<tr>"
        f'<td width="40" valign="top" style="width:40px;padding:18px 0;{border}'
        f'{_sans(700)}font-size:14px;line-height:24px;color:{MUTED};">{number:02d}</td>'
        f'<td valign="top" style="padding:18px 0;{border}">'
        f'<h2 class="story" style="margin:0;{_sans(700)}font-size:18px;line-height:24px;'
        f'color:{INK};">{_linked(_title(article), href)}</h2>'
        f"{_text(_esc(meta), 13, 18, MUTED, top=5) if meta else ''}"
        "</td></tr>"
    )


def _render_stories(
    articles: list[dict], show_score: bool, show_topics: bool, first: int, top: int
) -> str:
    stories = "\n".join(
        _render_story(number, article, show_score, show_topics)
        for number, article in enumerate(articles, start=first)
    )
    return _row(
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="border-bottom:1px solid {LINE};">\n{stories}\n</table>',
        top=top,
    )


SHARE_TITLE = "compartilhe esta edição"
SHARE_LINE = "conhece alguém que ia gostar de saber disso? encaminhe este e-mail."
SHARE_LINK_LABEL = "link da edição"


def digest_share_links(sent_at: datetime) -> dict[str, str]:
    date = edition_date(sent_at)
    _, long_date = _format_edition_date(datetime.fromisoformat(date))
    text = f"Tech Digest, {long_date}: o que aconteceu de importante no mundo da tecnologia."
    return share_links(date, text)


def _render_links(links: list[tuple[str, str]], color: str, size: int) -> str:
    style = (
        f"{_sans()}font-size:{size}px;line-height:22px;color:{color};"
        "text-decoration:underline;text-underline-offset:2px;"
    )
    separator = f'<span style="{_sans()}font-size:{size}px;color:{FAINT};">&nbsp;· </span>'
    return separator.join(
        f'<a href="{_esc(href)}" style="{style}">{_esc(label)}</a>' for label, href in links
    )


def _render_box(content: str) -> str:
    # The box has its own background, so the gap above it is a row, not padding.
    return (
        '<tr><td height="28" style="height:28px;font-size:0;line-height:0;">&nbsp;</td></tr>'
        f'<tr><td class="box" bgcolor="{CANVAS}" style="background-color:{CANVAS};'
        f'padding:22px 24px;border-radius:10px;">{content}</td></tr>'
    )


def _render_share(links: dict[str, str]) -> str:
    targets = [
        (SHARE_LINK_LABEL, links["link"]),
        ("x", links["x"]),
        ("linkedin", links["linkedin"]),
    ]
    return _render_box(
        _text(SHARE_TITLE, 15, 22, INK, weight=700)
        + _text(SHARE_LINE, 14, 20, COPY, top=2)
        + f'<p style="margin:8px 0 0;">{_render_links(targets, color=INK, size=14)}</p>'
    )


NOTE_LABEL = "uma nota do joão"
NOTE_CTA = "ler o artigo completo"


def _render_note(note: dict) -> str:
    href = _article_href(_clean(note.get("url")))
    title = _clean(note.get("title"))
    paragraphs = "".join(
        _text(_esc(paragraph), 15, 23, COPY, top=10)
        for paragraph in note_paragraphs(_clean(note.get("intro")))
    )
    cta_html = ""
    # A note without a link is a short comment, not a pointer to a post.
    if href:
        cta_html = (
            f'<p style="margin:14px 0 0;"><a href="{_esc(href)}" style="{_sans(700)}'
            f"font-size:14px;line-height:20px;color:{INK};text-decoration:underline;"
            f'text-underline-offset:2px;">{NOTE_CTA}&nbsp;&rarr;</a></p>'
        )

    return _row(
        f'<div style="border-left:4px solid {ACCENT};padding:2px 0 2px 20px;">'
        f"{_text(NOTE_LABEL, 13, 18, MUTED, weight=700)}"
        f'<h2 class="story" style="margin:6px 0 0;{_sans(700)}font-size:18px;line-height:24px;'
        f'color:{INK};">{_linked(title, href)}</h2>'
        f"{paragraphs}{cta_html}</div>",
        top=32,
    )


def _render_paragraph(text: str, top: int, color: str = COPY) -> str:
    return _row(_text(_esc(text), 16, 25, color), top=top)


SUBSCRIBED_REASON = "você recebe este e-mail porque se inscreveu no tech digest."


def _render_footer(unsubscribe_url: str | None, reason: str = SUBSCRIBED_REASON) -> str:
    site = site_url()
    links = [
        ("edições anteriores", f"{site}/digest"),
        ("x", "https://x.com/techdigestbr"),
        ("joaoac.com", "https://joaoac.com"),
    ]
    if unsubscribe_url:
        links.append(("cancelar inscrição", unsubscribe_url))

    return (
        _text("tech digest, por joão coelho", 13, 20, FAINT, weight=700)
        + _text(_esc(reason), 13, 20, FAINT)
        + f'<p style="margin:8px 0 0;">{_render_links(links, color=FAINT, size=13)}</p>'
    )


def _render_document(preheader: str, date_label: str, rows: str, footer: str) -> str:
    # The site is light only, so the email declares only light and ships no dark styles.
    # The name next to the logo is text: it still shows when the inbox blocks images.
    # Trailing backslashes only wrap long source lines; the rendered HTML is unchanged.
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<style>
:root {{ color-scheme: light; supported-color-schemes: light; }}
h1,h2,a {{ overflow-wrap:anywhere; }}
body, table, td, p, h1, h2, a {{ -webkit-text-size-adjust:100%; }}
@media only screen and (max-width: 620px) {{
  .canvas-pad {{ padding:0 0 28px !important; }}
  .sheet {{ padding:24px 22px 30px !important; border-radius:0 !important; }}
  .footer {{ padding:24px 22px 0 !important; }}
  .lead {{ font-size:26px !important; line-height:32px !important; }}
  .story {{ font-size:17px !important; line-height:23px !important; }}
  .box {{ padding:20px !important; }}
}}
</style>
<title>tech digest</title>
</head>
<body bgcolor="{CANVAS}" style="margin:0;padding:0;background-color:{CANVAS};">
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;">\
{_esc(preheader)}&#847;&zwnj;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" \
bgcolor="{CANVAS}" style="background-color:{CANVAS};">
<tr><td align="center" class="canvas-pad" bgcolor="{CANVAS}" \
style="padding:32px 16px 40px;background-color:{CANVAS};">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" \
style="width:100%;max-width:600px;">
<tr><td class="sheet" bgcolor="{PAPER}" \
style="padding:32px 40px 40px;background-color:{PAPER};border-radius:14px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" \
style="border-bottom:2px solid {INK};">
<tr><td style="padding-bottom:20px;white-space:nowrap;">
<a href="{_esc(site_url())}/" style="text-decoration:none;color:{INK};">
<img src="https://digest.joaoac.com/digest.png" width="44" height="44" \
alt="" style="vertical-align:middle;border:0;border-radius:9px;">
<span style="{_sans(800)}font-size:25px;line-height:44px;letter-spacing:-0.04em;\
padding-left:6px;vertical-align:middle;">tech digest</span></a>
</td>
<td align="right" style="padding-bottom:20px;{_sans()}font-size:14px;line-height:20px;\
color:{MUTED};">{_esc(date_label)}</td></tr>
</table>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
{rows}
</table>
</td></tr>
<tr><td class="footer" style="padding:24px 40px 0;">
{footer}
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


def render_html_digest(
    digest: dict,
    show_score: bool = False,
    show_topics: bool = False,
    sent_at: datetime | None = None,
    unsubscribe_url: str | None = None,
) -> str:
    sent_at = sent_at or datetime.now().astimezone()
    articles = digest.get("articles") or []
    note = digest.get("note")

    if articles:
        lead, *others = articles
        rows = [_render_lead(lead, show_score, show_topics, labeled=bool(others))]
        if others:
            rows.append(_row(_text(MORE_LABEL, 15, 22, INK, weight=700), top=36))
            rows.append(_render_stories(others, show_score, show_topics, first=2, top=10))
        # The news comes first. The note only ever rides along with a curated edition.
        if note:
            rows.append(_render_note(note))
        rows.append(_render_share(digest_share_links(sent_at)))
    else:
        rows = [_render_paragraph("nenhuma notícia nesta edição.", top=28)]

    return _render_document(
        preheader=digest_preheader(articles) or _format_calendar_date(sent_at, with_weekday=True),
        date_label=_edition_stamp(sent_at),
        rows="\n".join(rows),
        footer=_render_footer(unsubscribe_url),
    )


WELCOME_SUBJECT = "Boas-vindas ao Tech Digest"
WELCOME_LINES = (
    "obrigado por se inscrever.",
    "todo dia às 7h de Brasília, você recebe até cinco links com o que aconteceu de importante no "
    "mundo da tecnologia. eles abrem direto na fonte, no idioma original.",
)
WELCOME_LATEST = "enquanto a próxima não chega, confira a última edição."
WELCOME_FIRST = "sua primeira edição chega no próximo envio, às 7h de Brasília."


def render_html_welcome(
    edition: dict | None,
    show_score: bool = False,
    show_topics: bool = False,
    sent_at: datetime | None = None,
    unsubscribe_url: str | None = None,
) -> str:
    sent_at = sent_at or datetime.now().astimezone()
    articles = (edition or {}).get("articles") or []
    rows = [
        _row(
            f'<h1 class="lead" style="margin:0;{_sans(800)}font-size:30px;line-height:36px;'
            f'letter-spacing:-0.02em;color:{INK};">boas-vindas ao tech digest</h1>',
            top=28,
        ),
        _render_paragraph(" ".join(WELCOME_LINES), top=12),
    ]

    if articles:
        published = ((edition or {}).get("delivered_at") or sent_at).astimezone()
        rows += [
            _render_paragraph(WELCOME_LATEST, top=12),
            _row(_tag("última edição"), top=32),
            _row(_text(_format_calendar_date(published, with_weekday=True), 14, 20, MUTED), top=6),
            _render_stories(articles, show_score, show_topics, first=1, top=14),
        ]
        preheader = f"{WELCOME_LINES[0]} {WELCOME_LATEST}"
    else:
        rows.append(_render_paragraph(WELCOME_FIRST, top=12))
        preheader = f"{WELCOME_LINES[0]} {WELCOME_FIRST}"

    return _render_document(
        preheader=preheader,
        date_label="",
        rows="\n".join(rows),
        footer=_render_footer(unsubscribe_url),
    )


CONFIRMATION_SUBJECT = "Confirme sua inscrição no Tech Digest"
CONFIRMATION_LINE = (
    "clique no botão abaixo para começar a receber o tech digest, todo dia às 7h de Brasília."
)
CONFIRMATION_IGNORE = (
    "não foi você? é só ignorar este e-mail. sem a confirmação, nenhuma edição é enviada."
)


def render_html_confirmation(confirm_url: str) -> str:
    return _render_document(
        preheader=CONFIRMATION_LINE,
        date_label="",
        rows="\n".join(
            [
                _row(
                    f'<h1 class="lead" style="margin:0;{_sans(800)}font-size:30px;'
                    f'line-height:36px;letter-spacing:-0.02em;color:{INK};">'
                    "falta só confirmar</h1>",
                    top=28,
                ),
                _render_paragraph(CONFIRMATION_LINE, top=12),
                _row(_render_button("confirmar inscrição", confirm_url), top=24),
                _render_paragraph(CONFIRMATION_IGNORE, top=24, color=MUTED),
            ]
        ),
        footer=_render_footer(
            None,
            reason="você recebe este e-mail porque este endereço foi informado no tech digest.",
        ),
    )


def render_text_confirmation(confirm_url: str) -> str:
    return "\n\n".join(
        [
            CONFIRMATION_SUBJECT,
            "abra o link abaixo para começar a receber o tech digest, todo dia às 7h de Brasília.",
            confirm_url,
            CONFIRMATION_IGNORE,
        ]
    )


def one_click_headers(url: str) -> dict[str, str]:
    """RFC 8058: the inbox shows its own unsubscribe button, which POSTs to this URL."""
    return {
        "List-Unsubscribe": f"<{url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


class EmailSendError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False, retry_after: float = 0.0):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


def _response_error(response: httpx.Response) -> EmailSendError:
    detail = response.text.strip()
    status = response.status_code
    retryable = (
        status >= 500
        or (status == 429 and not any(name in detail for name in _QUOTA_ERRORS))
        # The first attempt with this key is still running at Resend.
        or (status == 409 and "concurrent_idempotent_requests" in detail)
    )

    try:
        retry_after = float(response.headers.get("retry-after", "0"))
    except ValueError:
        retry_after = 0.0

    return EmailSendError(
        f"Resend API error ({status}): {detail}",
        retryable=retryable,
        retry_after=min(max(retry_after, 0.0), MAX_RETRY_AFTER_SECONDS),
    )


def _post_email(message: dict, idempotency_key: str) -> dict:
    try:
        response = httpx.post(
            RESEND_API_URL,
            headers={
                "Authorization": (f"Bearer {_get_api_key()}"),
                "Content-Type": "application/json",
                "Idempotency-Key": idempotency_key,
            },
            json=message,
            timeout=RESEND_TIMEOUT_SECONDS,
        )
    except httpx.TransportError as error:
        raise EmailSendError(
            f"Resend unreachable: {type(error).__name__}: {error}", retryable=True
        ) from error

    if not response.is_success:
        raise _response_error(response)

    payload = response.json()

    if "id" not in payload:
        raise RuntimeError(f"Resend API error: {payload}")

    return payload


def send_email(
    subject: str,
    html_body: str,
    text: str,
    to: list[str] | None = None,
    headers: dict[str, str] | None = None,
    idempotency_key: str | None = None,
    retry_waits: tuple[float, ...] = RESEND_RETRY_WAITS,
) -> dict:
    """Send one email, retrying what may pass on its own.

    Every attempt carries the same key, so Resend never delivers twice when the first attempt
    was accepted and only its answer was lost.
    """
    message: dict = {
        "from": _get_from(),
        "to": to or _get_recipients(),
        "subject": subject,
        "html": html_body,
        "text": text,
    }
    if headers:
        message["headers"] = headers
    key = idempotency_key or str(uuid.uuid4())

    for wait in retry_waits:
        try:
            return _post_email(message, key)
        except EmailSendError as error:
            if not error.retryable:
                raise
            time.sleep(max(wait, error.retry_after))

    return _post_email(message, key)

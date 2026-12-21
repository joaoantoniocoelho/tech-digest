import html
import os
from datetime import datetime

import httpx

from app.db import _parse_article_datetime
from app.notes import note_paragraphs
from app.share import edition_date, share_links

RESEND_API_URL = "https://api.resend.com/emails"
RESEND_TIMEOUT_SECONDS = 15.0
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
    return f"{value.day} {_MONTHS_SHORT[value.month - 1]}".lower()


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


def _render_story(
    number: int,
    article: dict,
    last: bool,
    show_score: bool,
    show_topics: bool,
    featured: bool = False,
) -> str:
    title = _clean(article.get("title_pt_br") or article.get("title")) or "sem título"
    href = _article_href(_clean(article.get("url")))
    meta = _story_meta(article, show_score, show_topics)
    title_size = (
        "font-size:22px;line-height:28px;" if featured else "font-size:18px;line-height:24px;"
    )
    label_html = ""
    if featured:
        label_html = (
            f'<p style="margin:0 0 4px;{_sans(600)}font-size:13px;line-height:18px;'
            f'color:{MUTED};">{FEATURED_LABEL}</p>'
        )

    title_html = _esc(title)
    if href:
        title_html = (
            f'<a href="{_esc(href)}" style="color:{INK};text-decoration:none;">{title_html}</a>'
        )

    meta_html = ""
    if meta:
        meta_html = (
            f'<p style="margin:4px 0 0;{_sans()}font-size:13px;line-height:18px;'
            f'color:{MUTED};">{_esc(meta)}</p>'
        )

    border = f"border-top:1px solid {LINE};"
    if last:
        border += f"border-bottom:1px solid {LINE};"

    return (
        "<tr>"
        f'<td width="36" valign="top" style="width:36px;padding:18px 12px 18px 0;{border}'
        f'{_sans()}font-size:13px;line-height:24px;color:{INK};">'
        f'<span style="background:{ACCENT};padding:4px;font-weight:700;">{number:02d}</span></td>'
        f'<td valign="top" style="padding:18px 0;{border}">'
        f"{label_html}"
        f'<h2 class="story" style="margin:0;{_sans(600)}{title_size}'
        f'color:{INK};">{title_html}</h2>'
        f"{meta_html}"
        "</td></tr>"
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
        f"{_sans()}font-size:{size}px;line-height:20px;color:{color};"
        "text-decoration:underline;text-underline-offset:2px;"
    )
    separator = f'<span style="color:{FAINT};">&nbsp;·&nbsp;</span>'
    return separator.join(
        f'<a href="{_esc(href)}" style="{style}">{_esc(label)}</a>' for label, href in links
    )


def _render_share(links: dict[str, str]) -> str:
    separated = _render_links(
        [
            (SHARE_LINK_LABEL, links["link"]),
            ("x", links["x"]),
            ("linkedin", links["linkedin"]),
        ],
        color=COPY,
        size=13,
    )

    return (
        # The box has its own background, so the gap above it is a row, not padding.
        '<tr><td height="28" style="height:28px;font-size:0;line-height:0;">&nbsp;</td></tr>'
        f'<tr><td bgcolor="{ACCENT}" style="padding:20px;border-radius:10px;">'
        f'<p style="margin:0;{_sans(600)}font-size:15px;'
        f'line-height:22px;color:{INK};">{SHARE_TITLE}</p>'
        f'<p style="margin:4px 0 0;{_sans()}font-size:14px;'
        f'line-height:20px;color:{COPY};">{SHARE_LINE}</p>'
        f'<p style="margin:8px 0 0;">{separated}</p>'
        "</td></tr>"
    )


NOTE_LABEL = "uma nota do joão"
NOTE_CTA = "ler o artigo completo"


def _render_note(note: dict) -> str:
    href = _esc(_article_href(_clean(note.get("url"))))
    title_html = _esc(_clean(note.get("title")))
    cta_html = ""
    # A note without a link is a short comment, not a pointer to a post.
    if href:
        title_html = f'<a href="{href}" style="color:{INK};text-decoration:none;">{title_html}</a>'
        cta_html = (
            f'<p style="margin:12px 0 0;"><a href="{href}" style="{_sans(600)}font-size:14px;'
            f"line-height:20px;color:{INK};text-decoration:underline;"
            f'text-underline-offset:2px;">{NOTE_CTA}&nbsp;&rarr;</a></p>'
        )
    paragraphs = "".join(
        f'<p style="margin:10px 0 0;{_sans()}font-size:15px;line-height:22px;'
        f'color:{COPY};">{_esc(paragraph)}</p>'
        for paragraph in note_paragraphs(_clean(note.get("intro")))
    )

    return (
        '<tr><td style="padding-top:28px;">'
        f'<p style="margin:0;{_sans(600)}font-size:13px;line-height:18px;'
        f'color:{MUTED};">{NOTE_LABEL}</p>'
        f'<h2 class="story" style="margin:6px 0 0;{_sans(600)}font-size:18px;line-height:24px;'
        f'color:{INK};">{title_html}</h2>'
        f"{paragraphs}"
        f"{cta_html}"
        "</td></tr>"
    )


def _render_footer(unsubscribe_url: str | None) -> str:
    links = [("site", "https://joaoac.com"), ("x", "https://x.com/techdigestbr")]
    if unsubscribe_url:
        links.append(("cancelar inscrição", unsubscribe_url))

    separated = _render_links(links, color=FAINT, size=12)

    return (
        '<tr><td style="padding-top:32px;">'
        f'<p style="margin:0;{_sans()}font-size:12px;line-height:20px;color:{FAINT};">'
        f'tech digest, por joão coelho<span style="color:{FAINT};">&nbsp;·&nbsp;</span>'
        f"{separated}</p>"
        "</td></tr>"
    )


def _render_stories(
    articles: list[dict],
    show_score: bool,
    show_topics: bool,
    top: str = "28px",
) -> str:
    stories = "\n".join(
        _render_story(
            index,
            article,
            last=index == len(articles),
            show_score=show_score,
            show_topics=show_topics,
            # A lone article needs no "pick" label.
            featured=index == 1 and len(articles) > 1,
        )
        for index, article in enumerate(articles, start=1)
    )
    return (
        f'<tr><td style="padding-top:{top};">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">\n'
        f"{stories}\n"
        "</table>"
        "</td></tr>"
    )


def _render_paragraph(text: str, top: str = "28px", color: str = COPY) -> str:
    return (
        f'<tr><td style="padding-top:{top};">'
        f'<p style="margin:0;{_sans()}font-size:15px;line-height:22px;color:{color};">'
        f"{_esc(text)}</p>"
        "</td></tr>"
    )


def _render_document(
    preheader: str,
    stamp: str,
    heading: str,
    subtitle: str,
    rows: str,
) -> str:
    # The site is light only, so the email declares only light and ships no dark styles.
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
  .canvas-pad {{ padding:12px 8px !important; }}
  .sheet {{ padding:28px 22px 28px !important; }}
  .heading {{ font-size:24px !important; line-height:28px !important; }}
  .story {{ font-size:16px !important; line-height:22px !important; }}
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
style="padding:32px 16px;background-color:{CANVAS};">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" \
bgcolor="{PAPER}" style="width:100%;max-width:600px;background-color:{PAPER};border-radius:14px;">
<tr><td class="sheet" bgcolor="{PAPER}" \
style="border-top:8px solid {ACCENT};padding:36px 42px 32px;\
background-color:{PAPER};border-radius:14px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td style="padding-bottom:24px;">
<a href="https://digest.joaoac.com/" style="text-decoration:none;color:{INK};">
<img src="https://digest.joaoac.com/digest.png" width="36" height="36" \
alt="" style="vertical-align:middle;border:0;border-radius:6px;">
<span style="{_sans(900)}font-size:25px;letter-spacing:-1px;\
vertical-align:middle;">tech digest</span></a>
</td>
<td align="right" style="padding-bottom:24px;">
<span style="background-color:{ACCENT};color:{INK};padding:5px 8px;{_sans(700)}\
font-size:13px;white-space:nowrap;">{_esc(stamp)}</span>
</td></tr>
<tr><td colspan="2" style="border-top:3px solid {INK};padding-top:22px;">
<h1 class="heading" style="margin:0;{_sans(900)}font-size:38px;\
line-height:41px;letter-spacing:-0.045em;color:{INK};">{_esc(heading)}</h1>
<p style="margin:8px 0 0;{_sans()}font-size:14px;\
line-height:20px;color:{MUTED};">{_esc(subtitle)}</p>
</td></tr>
</table>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
{rows}
</table>
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


def _edition_label(count: int, lookback_hours: int) -> str:
    noun = "artigo" if count == 1 else "artigos"
    period = "da última hora" if lookback_hours == 1 else f"das últimas {lookback_hours} horas"
    return f"{count} {noun} {period}"


def _edition_line(value: datetime, count: int, lookback_hours: int) -> str:
    weekday, long_date = _format_edition_date(value)
    return f"{weekday}, {long_date} · {_edition_label(count, lookback_hours)}".lower()


def render_html_digest(
    digest: dict,
    show_score: bool = False,
    show_topics: bool = False,
    sent_at: datetime | None = None,
    unsubscribe_url: str | None = None,
) -> str:
    sent_at = sent_at or datetime.now().astimezone()
    articles = digest.get("articles") or []
    edition_line = _edition_line(sent_at, len(articles), digest.get("lookback_hours", 24))

    note = digest.get("note")

    if articles:
        rows = (
            _render_stories(articles, show_score, show_topics)
            + "\n"
            + _render_share(digest_share_links(sent_at))
        )
        # The note only ever rides along with a curated edition.
        if note:
            rows = _render_note(note) + "\n" + rows
    else:
        rows = _render_paragraph("nenhum artigo atingiu a pontuação mínima.")

    return _render_document(
        preheader=digest_preheader(articles) or f"{edition_line}.",
        stamp=_edition_stamp(sent_at),
        heading="edição de hoje",
        subtitle=edition_line,
        rows=f"{rows}\n{_render_footer(unsubscribe_url)}",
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
    delivered_at = (edition or {}).get("delivered_at")
    intro = _render_paragraph(WELCOME_LINES[1])

    if articles:
        published = (delivered_at or sent_at).astimezone()
        edition_line = _edition_line(
            published,
            len(articles),
            (edition or {}).get("lookback_hours", 24),
        )
        rows = (
            intro
            + "\n"
            + _render_paragraph(WELCOME_LATEST, top="16px")
            + "\n"
            + _render_paragraph(f"última edição · {edition_line}", top="20px", color=MUTED)
            + "\n"
            + _render_stories(articles, show_score, show_topics, top="16px")
        )
        preheader = f"{WELCOME_LINES[0]} {WELCOME_LATEST}"
    else:
        rows = intro + "\n" + _render_paragraph(WELCOME_FIRST, top="16px")
        preheader = f"{WELCOME_LINES[0]} {WELCOME_FIRST}"

    return _render_document(
        preheader=preheader,
        stamp="olá!",
        heading="boas-vindas ao tech digest",
        subtitle=WELCOME_LINES[0],
        rows=f"{rows}\n{_render_footer(unsubscribe_url)}",
    )


def send_email(
    subject: str,
    html_body: str,
    text: str,
    to: list[str] | None = None,
) -> dict:
    recipients = to or _get_recipients()

    response = httpx.post(
        RESEND_API_URL,
        headers={
            "Authorization": (f"Bearer {_get_api_key()}"),
            "Content-Type": "application/json",
        },
        json={
            "from": _get_from(),
            "to": recipients,
            "subject": subject,
            "html": html_body,
            "text": text,
        },
        timeout=RESEND_TIMEOUT_SECONDS,
    )

    if not response.is_success:
        detail = response.text.strip()

        raise RuntimeError(f"Resend API error ({response.status_code}): {detail}")

    payload = response.json()

    if "id" not in payload:
        raise RuntimeError(f"Resend API error: {payload}")

    return payload

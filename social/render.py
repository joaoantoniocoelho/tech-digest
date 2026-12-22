"""Renders the Tech Digest images for X (1600x900 PNG) from JSON. Guide: docs/social.md.

scripts/social social/examples/news.json
scripts/social --edition today
"""

import argparse
import base64
import html
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

SOCIAL = Path(__file__).resolve().parent
ASSETS = SOCIAL / "assets"
OUTPUT = SOCIAL.parent / "preview" / "social"
API = "https://api.digest.joaoac.com/digests"
WIDTH, HEIGHT = 1600, 900

FONTS = {"Inter Tight": "inter-tight", "Inter": "inter", "IBM Plex Sans": "ibm-plex-sans"}
LATIN_EXT = "U+0100-02BA,U+1E00-1E9F,U+20A0-20AB,U+20AD-20C4"
MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
MONTHS = [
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
]
WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]

SITE = "digest.joaoac.com"
MAX_HEADLINES = 5
MAX_ROWS = 6

# --assets adds a folder of the caller's, looked up after the official one.
asset_folders = [ASSETS]

# Shrinks the text from data-max to data-min until it fits its box. Never truncates.
FIT_SCRIPT = """
async () => {
  await document.fonts.ready;
  await Promise.all([...document.images].map((image) => image.decode()));
  const fits = (box) =>
    box.scrollHeight <= box.clientHeight && box.scrollWidth <= box.clientWidth;
  for (const box of document.querySelectorAll('[data-max]')) {
    let size = Number(box.dataset.max);
    const set = () => box.style.setProperty('--fit', `${size}px`);
    for (set(); !fits(box) && size > Number(box.dataset.min); set()) size -= 1;
    if (!fits(box)) return box.dataset.name;
  }
  for (const line of document.querySelectorAll('.line')) {
    const box = line.getBoundingClientRect();
    const value = line.querySelector('.value').getBoundingClientRect();
    if (value.height > box.height || value.right > box.right) return 'chart';
  }
  return null;
}
"""


def _check(data: dict, where: str, required: tuple[str, ...], optional: tuple[str, ...]) -> None:
    """A typo in a field name should fail, not silently disappear from the image."""
    if not isinstance(data, dict):
        raise ValueError(f"{where}: expected an object")
    missing = [key for key in required if data.get(key) in (None, "", [])]
    unknown = sorted(set(data) - set(required) - set(optional))
    if missing:
        raise ValueError(f"{where}: missing {', '.join(missing)}")
    if unknown:
        raise ValueError(f"{where}: unknown {', '.join(unknown)}")


def _choice(value: str, where: str, options: tuple[str, ...]) -> str:
    if value not in options:
        raise ValueError(f"{where}: '{value}' is not one of {', '.join(options)}")
    return value


def _data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def asset(name: str) -> str:
    """Only files inside the asset folders: the JSON may come from an automated agent."""
    for folder in asset_folders:
        path = (folder / name).resolve()
        if path.is_relative_to(folder.resolve()) and path.is_file():
            if path.suffix.lower() not in MIME:
                raise ValueError(f"unsupported asset type: {name}")
            return _data_uri(path, MIME[path.suffix.lower()])
    raise ValueError(f"asset not found: {name}")


def _lower_word(match: re.Match[str]) -> str:
    word = match[0]
    # Acronyms stay: "ia" alone reads as a verb. IA, 3D, LLMs and GPT-Ada, but not OpenAI.
    first = word.split("-")[0]
    is_acronym = first.removesuffix("s").isupper() and len(first) > 1
    return word if is_acronym or word == "Brasília" else word.lower()


def _text(value: object) -> str:
    """Brand text: lowercase, with typographic quotes."""
    text = re.sub(r"[^\W_]+(?:-[^\W_]+)*", _lower_word, str(value))
    text = re.sub(r"(?<!\w)(['\"])(.+?)\1(?!\w)", r"“\2”", text)
    return html.escape(text)


def _title(data: dict) -> str:
    title = _text(data["title"])
    highlight = _text(data.get("highlight") or "")
    if highlight not in title:
        raise ValueError(f"highlight: '{data['highlight']}' is not in the title")
    return title.replace(highlight, f"<mark>{highlight}</mark>", 1) if highlight else title


def _optional(css_class: str, value: object) -> str:
    return f'<p class="{css_class}">{_text(value)}</p>' if value else ""


def _brand() -> str:
    symbol = asset("brand/digest.png")
    return (
        f'<div class="brand"><div class="symbol"><img src="{symbol}"></div>'
        '<span class="wordmark">tech digest</span></div>'
    )


def _day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"date: '{value}' is not YYYY-MM-DD") from error


def _credit(data: dict) -> str:
    parts = [f"fonte: {data['source']}"]
    if data.get("date"):
        day = _day(data["date"])
        parts.append(f"{day.day} {MONTHS[day.month - 1][:3]}")
    # DATA has a narrow column: there the site goes under the chart.
    site = f'<span class="site">{SITE}</span>' if data["template"] == "news" else ""
    return f'<p class="credit"><span>{_text(" · ".join(parts))}</span>{site}</p>'


def _column(data: dict, largest: int, smallest: int) -> str:
    return f"""<div class="column">{_brand()}
<div class="story" data-name="title" data-max="{largest}" data-min="{smallest}">
{_optional("category", data["category"])}<h1>{_title(data)}</h1>
{_optional("deck", data.get("deck"))}
</div>{_credit(data)}</div>"""


def _image(image: dict) -> str:
    _check(image, "image", ("src",), ("mode", "treatment", "width", "anchor", "x", "y", "flip"))
    uri = asset(image["src"])
    mode = _choice(image.get("mode", "cutout"), "image.mode", ("cutout", "photo"))
    treatment = _choice(image.get("treatment", "print"), "image.treatment", ("print", "none"))
    classes = f"art {treatment}{' flip' if image.get('flip') else ''}"

    if mode == "photo":
        style = (
            "left:960px;right:0;top:0;bottom:0;object-fit:cover;--mask:linear-gradient(#000,#000)"
        )
        picture = f'<div class="{classes}" style="{style}"><img src="{uri}"></div>'
        return f'<div class="slab">{picture}</div>'

    vertical = _choice(image.get("anchor", "bottom"), "image.anchor", ("top", "bottom"))
    style = (
        f"width:{int(image.get('width', 760))}px;{vertical}:0;right:0;"
        f"translate:{int(image.get('x', 0))}px {int(image.get('y', 0))}px;"
        f"--mask:url({uri})"
    )
    return f'<div class="{classes}" style="{style}"><img src="{uri}"></div>'


def news(data: dict) -> str:
    _check(
        data,
        "news",
        ("category", "title", "source"),
        ("template", "highlight", "deck", "date", "backdrop", "image", "logo"),
    )
    # One lime mark per image: the highlight or the panel.
    default = "ink" if data.get("highlight") else "lime"
    backdrop = _choice(data.get("backdrop", default), "backdrop", ("lime", "ink", "none"))
    parts = [] if backdrop == "none" else [f'<div class="slab {backdrop}"></div>']
    if data.get("image"):
        parts.append(_image(data["image"]))
    if data.get("logo"):
        place = "badge" if data.get("image") else "solo"
        parts.append(f'<div class="logo {place}"><img src="{asset(data["logo"])}"></div>')
    if data.get("image") or data.get("logo"):
        return "".join([*parts, _column(data, 108, 64)])
    return f'<div class="wide">{"".join(parts)}{_column(data, 176, 84)}</div>'


def _number(value: float) -> str:
    return f"{value:,}".translate(str.maketrans(",.", ".,"))


def _value(row: dict, unit: str) -> str:
    return f"{_number(row['value'])}{'' if unit in ('', '%') else ' '}{unit}"


def _row(row: dict, largest: float, unit: str, room: int) -> str:
    share = row["value"] / largest if largest else 0
    width = f"calc((100% - {room}px) * {share:.5f})"
    return f"""<div class="row{" on" if row.get("highlight") else ""}">
<span class="name">{_text(row["label"])}</span>
<div class="line"><div class="bar" style="width:{width}"></div>
<span class="value">{html.escape(_value(row, unit))}</span></div></div>"""


def _note(figure: dict) -> str:
    return f'<p class="note"><span>{_text(figure.get("note", ""))}</span><span>{SITE}</span></p>'


def _chart(chart: dict) -> str:
    _check(chart, "chart", ("groups",), ("unit", "note"))
    rows = []
    for group in chart["groups"]:
        _check(group, "chart.groups", ("rows",), ("label",))
        for row in group["rows"]:
            _check(row, "chart.rows", ("label", "value"), ("highlight",))
            if isinstance(row["value"], bool) or not isinstance(row["value"], int | float):
                raise ValueError(f"chart.rows: value of '{row['label']}' must be a number")
            if row["value"] < 0:
                raise ValueError("chart.rows: negative values are not supported")
            rows.append(row)
    if len(rows) > MAX_ROWS:
        raise ValueError(f"chart: at most {MAX_ROWS} bars")

    largest = max(row["value"] for row in rows)
    size = 76 if len(rows) <= 4 else 52
    unit = chart.get("unit", "")
    # The same room for every bar, or their lengths would not be comparable.
    room = round(max(len(_value(row, unit)) for row in rows) * size * 0.54) + 20
    groups = "".join(
        '<section class="group">'
        f"{f'<h2>{_text(group["label"])}</h2>' if group.get('label') else ''}"
        f'<div class="rows">'
        f"{''.join(_row(row, largest, unit, room) for row in group['rows'])}"
        "</div></section>"
        for group in chart["groups"]
    )
    return (
        f'<div class="chart" style="--value:{size}px">'
        f'<div class="groups">{groups}</div>{_note(chart)}</div>'
    )


def _stat(stat: dict) -> str:
    _check(stat, "stat", ("value", "label"), ("note",))
    return f"""<div class="chart">
<div class="stat-box" data-name="stat" data-max="400" data-min="120">
<div class="stat">{html.escape(str(stat["value"]))}</div>
{_optional("stat-label", stat["label"])}</div>
{_note(stat)}</div>"""


def data_card(data: dict) -> str:
    _check(
        data,
        "data",
        ("category", "title", "source"),
        ("template", "deck", "date", "chart", "stat"),
    )
    if bool(data.get("chart")) == bool(data.get("stat")):
        raise ValueError("data: needs either a chart or a stat")
    figure = _chart(data["chart"]) if data.get("chart") else _stat(data["stat"])
    return f'<div class="slab ink"></div>{_column(data, 84, 50)}{figure}'


def daily(data: dict) -> str:
    _check(data, "daily", ("date", "headlines"), ("template",))
    headlines = data["headlines"]
    if not isinstance(headlines, list) or len(headlines) > MAX_HEADLINES:
        raise ValueError(f"daily: headlines must be a list of up to {MAX_HEADLINES}")
    day = _day(data["date"])
    few = len(headlines) <= 3
    items = "".join(f"<li>{_text(headline)}</li>" for headline in headlines)
    return f"""<div class="slab paper"></div>{_brand()}
<div class="date"><div class="day">{day.day}</div>
<p class="month">de {MONTHS[day.month - 1]}, {WEEKDAYS[day.weekday()]}</p>
<p class="site">{SITE}</p></div>
<ol class="headlines{" few" if few else ""}" data-name="headlines" data-max="{70 if few else 48}"
 data-min="34">{items}</ol>"""


TEMPLATES = {"news": news, "data": data_card, "daily": daily}


def _font_faces() -> str:
    faces = []
    for family, slug in FONTS.items():
        for subset, scope in (("latin-ext", f"unicode-range:{LATIN_EXT};"), ("latin", "")):
            uri = _data_uri(ASSETS / "fonts" / f"{slug}-{subset}-wght-normal.woff2", "font/woff2")
            faces.append(
                f"@font-face{{font-family:'{family}';font-weight:100 900;{scope}src:url({uri})}}"
            )
    return "".join(faces)


def build_html(data: dict) -> str:
    template = _choice(data.get("template", ""), "template", tuple(TEMPLATES))
    body = TEMPLATES[template](data)
    css = (SOCIAL / "style.css").read_text(encoding="utf-8")
    return (
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        f'<style>{_font_faces()}{css}</style><body class="{template}">{body}</body></html>'
    )


def alt_text(data: dict) -> str:
    if data["template"] == "daily":
        day = _day(data["date"])
        titles = "; ".join(data["headlines"])
        return f"tech digest de {day.day} de {MONTHS[day.month - 1]}: {titles}."
    parts = [data["title"], data.get("deck", "")]
    if chart := data.get("chart"):
        for group in chart["groups"]:
            values = ", ".join(
                f"{row['label']} {_value(row, chart.get('unit', ''))}" for row in group["rows"]
            )
            parts.append(f"{group['label']}: {values}" if group.get("label") else values)
    if stat := data.get("stat"):
        parts.append(f"{stat['value']} {stat['label']}")
    parts.append(f"fonte: {data['source']}")
    return ". ".join(part.rstrip(".") for part in parts if part) + "."


def edition(day: str) -> dict:
    """The JSON of the daily image for a published edition."""
    if day == "today":
        day = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    _day(day)
    response = httpx.get(f"{API}/{day}", headers={"User-Agent": "tech-digest-social"}, timeout=15)
    if response.status_code == 404:
        raise ValueError(f"no edition on {day}")
    response.raise_for_status()
    articles = response.json()["articles"][:MAX_HEADLINES]
    return {
        "template": "daily",
        "name": f"daily-{day}",
        "date": day,
        "headlines": [article.get("title_pt_br") or article["title"] for article in articles],
    }


def _named(data: dict, fallback: str) -> tuple[str, dict]:
    if not isinstance(data, dict):
        raise ValueError(f"{fallback}: expected an object")
    fields = {key: value for key, value in data.items() if key != "name"}
    name = str(data.get("name") or fallback)
    if not re.fullmatch(r"[\w-]+", name):
        raise ValueError(f"name: '{name}' may only have letters, digits, - and _")
    return name, fields


def load(source: str) -> list[tuple[str, dict]]:
    """One image or a list of them, from a file or from stdin (-)."""
    raw = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    content = json.loads(raw)
    items = content if isinstance(content, list) else [content]
    stem = None if source == "-" else Path(source).stem
    return [
        _named(
            item,
            (stem or str(item.get("template") if isinstance(item, dict) else "stdin"))
            + (f"-{number}" if len(items) > 1 else ""),
        )
        for number, item in enumerate(items, 1)
    ]


def render(images: list[tuple[str, dict]], folder: Path) -> list[dict]:
    # Only the renderer needs a browser; validation and tests do not.
    from playwright.sync_api import sync_playwright

    names = [name for name, _ in images]
    if len(set(names)) != len(names):
        raise ValueError("name: two images would be saved to the same file")
    # Every image is validated before the first one is written.
    pages = [(name, data, build_html(data)) for name, data in images]
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        for name, data, content in pages:
            page.set_content(content)
            overflow = page.evaluate(FIT_SCRIPT)
            if overflow:
                raise ValueError(f"{name}: {overflow} does not fit, shorten the text")
            output = (folder / f"{name}.png").resolve()
            page.screenshot(path=output)
            results.append(
                {"file": str(output), "template": data["template"], "alt": alt_text(data)}
            )
        browser.close()
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/social", description=__doc__)
    parser.add_argument("sources", nargs="*", metavar="JSON", help="JSON files, or - for stdin.")
    parser.add_argument("--edition", metavar="DATE", help="Daily image: YYYY-MM-DD or today.")
    parser.add_argument("--assets", type=Path, metavar="DIR", help="Extra folder of images.")
    parser.add_argument("-o", "--output", type=Path, default=OUTPUT, metavar="DIR")
    args = parser.parse_args(argv)
    if not args.sources and not args.edition:
        parser.error("give a JSON file, - or --edition")

    asset_folders[1:] = [args.assets] if args.assets else []
    try:
        images = [image for source in args.sources for image in load(source)]
        if args.edition:
            images.append(_named(edition(args.edition), "daily"))
        results = render(images, args.output)
    except Exception as error:  # The caller is a bot: always one JSON line, never a traceback.
        message = str(error).strip() or type(error).__name__
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 1
    for result in results:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

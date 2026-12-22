import io
import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import httpx

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from social import render

EXAMPLES = Path("social/examples")
NEWS = {
    "template": "news",
    "category": "a",
    "title": "b",
    "source": "c",
    "logo": "brand/digest.png",
}


def chart(*values: float) -> dict:
    rows = [{"label": f"r{index}", "value": value} for index, value in enumerate(values)]
    return {
        "template": "data",
        "category": "a",
        "title": "b",
        "source": "c",
        "chart": {"unit": "ms", "groups": [{"rows": rows}]},
    }


class SocialTest(unittest.TestCase):
    def test_examples_are_valid(self):
        for path in EXAMPLES.glob("*.json"):
            with self.subTest(path.name):
                [(name, data)] = render.load(str(path))
                self.assertEqual(name, path.stem)
                self.assertIn("tech digest", render.build_html(data))
                self.assertTrue(render.alt_text(data))

    def test_rejects_invalid_content(self):
        cases = {
            "template": {"template": "poster"},
            "missing source": {**NEWS, "source": ""},
            "unknown titel": {**NEWS, "titel": "x"},
            "not in the title": {**NEWS, "highlight": "x"},
            "not YYYY-MM-DD": {**NEWS, "date": "22/12"},
            "asset not found": {**NEWS, "logo": "../../.env.example"},
            "at most 6": chart(*range(7)),
            "negative": chart(-1),
            "must be a number": chart(True),
            "up to 5": {"template": "daily", "date": "2026-12-22", "headlines": ["x"] * 6},
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                render.build_html(data)

    def test_escapes_text(self):
        page = render.build_html({**NEWS, "title": "<script>alert(1)</script>"})
        self.assertNotIn("<script>", page)

    def test_text_is_lowercase_except_acronyms(self):
        cases = {
            "OpenAI abre o GPT-Ada": "openai abre o GPT-Ada",
            "Chips de IA, LLMs e 3D": "chips de IA, LLMs e 3D",
            "A Wi-Fi do GitHub em Brasília": "a wi-fi do github em Brasília",
            "É o Git 2.98": "é o git 2.98",
        }
        for original, expected in cases.items():
            self.assertEqual(render._text(original), expected)

    def test_highlight_matches_regardless_of_case(self):
        page = render.build_html({**NEWS, "title": "Falha no GitHub", "highlight": "Github"})
        self.assertIn("falha no <mark>github</mark>", page)

    def test_quotes_become_typographic_and_apostrophes_stay(self):
        self.assertEqual(render._text("o 'terceiro polegar'"), "o “terceiro polegar”")
        self.assertEqual(render._text("copo d'água"), "copo d&#x27;água")

    def test_bars_share_the_same_scale(self):
        page = render.build_html(chart(1000.5, 500, 0))
        rooms = {part.split(")")[0] for part in page.split("calc((100% - ")[1:]}
        self.assertEqual(len(rooms), 1)
        self.assertIn("* 0.49975)", page)
        self.assertIn("1.000,5 ms", page)

    def test_edition_uses_translated_titles_and_falls_back(self):
        articles = [{"title": "One", "title_pt_br": "Um"}, {"title": "Two"}]
        response = httpx.Response(
            200, json={"articles": articles}, request=httpx.Request("GET", render.API)
        )
        with patch.object(render.httpx, "get", return_value=response) as get:
            data = render.edition("2026-12-22")
        self.assertTrue(get.call_args.args[0].endswith("/digests/2026-12-22"))
        self.assertEqual(data["headlines"], ["Um", "Two"])

    def test_missing_edition(self):
        with (
            patch.object(render.httpx, "get", return_value=httpx.Response(404)),
            self.assertRaisesRegex(ValueError, "no edition"),
        ):
            render.edition("2026-12-22")

    def test_reads_a_list_from_stdin(self):
        payload = json.dumps([NEWS, {**NEWS, "name": "npm"}])
        with patch("sys.stdin", io.StringIO(payload)):
            names = [name for name, _ in render.load("-")]
        self.assertEqual(names, ["news-1", "npm"])

    def test_error_is_one_json_line(self):
        errors = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, redirect_stderr(errors):
            path = Path(folder) / "bad.json"
            path.write_text(json.dumps({**NEWS, "name": "../bad"}))
            code = render.main([str(path), "-o", folder])
        self.assertEqual(code, 1)
        self.assertIn("name", json.loads(errors.getvalue())["error"])


if __name__ == "__main__":
    unittest.main()

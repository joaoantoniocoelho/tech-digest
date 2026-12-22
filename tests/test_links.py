import runpy
import unittest
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app.links import clean_url, host, on_domain, site_name, source_sites, url_key


class LinksTestCase(unittest.TestCase):
    def test_clean_url_drops_only_tracking(self):
        self.assertEqual(
            clean_url(" https://a.com/x?id=7&utm_source=rss&fbclid=1#part "),
            "https://a.com/x?id=7#part",
        )
        self.assertEqual(clean_url("https://a.com/x"), "https://a.com/x")

    def test_same_page_has_one_key(self):
        same = ("https://www.a.com/x/", "http://a.com/x#top", "https://A.com/x?utm_medium=m")

        self.assertEqual({url_key(url) for url in same}, {"a.com/x"})
        self.assertNotEqual(url_key("https://a.com/x?id=1"), url_key("https://a.com/x?id=2"))

    def test_domain_matches_subdomains_but_not_lookalikes(self):
        self.assertTrue(on_domain("https://www.wsj.com/a", ["wsj.com"]))
        self.assertTrue(on_domain("https://video.wsj.com/a", ["wsj.com"]))
        self.assertFalse(on_domain("https://notwsj.com/a", ["wsj.com"]))

    def test_site_name_prefers_the_configured_source(self):
        sites = source_sites(
            [
                {"name": "InfoQ", "url": "https://feed.infoq.com/", "site": "infoq.com"},
                {"name": "GitHub Blog", "url": "https://github.blog/feed/"},
            ]
        )

        self.assertEqual(site_name("https://www.infoq.com/news/1", sites), "InfoQ")
        self.assertEqual(site_name("https://github.blog/news", sites), "GitHub Blog")
        self.assertEqual(site_name("https://github.com/a/b", sites), "GitHub")
        self.assertEqual(site_name("https://infoq.computer/x", sites), "infoq.computer")
        self.assertEqual(host("https://www.Example.com/x"), "example.com")


if __name__ == "__main__":
    unittest.main()

"""Tests for hn_pickups. Fake responses only: no network, no account."""

import io
import json
import unittest
from urllib import error

from hn_pickups import HackerNewsLookup, SearchFailed, main

ARTICLE = "https://www.example.org/world/some-story-2026-01-01/"


def hit(story_id, url, points=1, comments=0, author="someone"):
    """Build one fake search hit."""
    return {
        "objectID": story_id,
        "url": url,
        "points": points,
        "num_comments": comments,
        "author": author,
        "created_at": "2026-01-01T12:00:00Z",
    }


def reply(hits, pages=1):
    """Encode a fake search response."""
    return json.dumps({"hits": hits, "nbPages": pages}).encode()


class Recorder:
    """Fake network. Returns queued replies, or raises queued errors, in order."""

    def __init__(self, *items):
        self.items = list(items)
        self.addresses = []

    def __call__(self, address):
        self.addresses.append(address)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def http_error(code):
    """Build a fake HTTP failure."""
    return error.HTTPError("https://x", code, "bad", {}, None)


class NormalizeTests(unittest.TestCase):
    """Cleaning addresses so variants compare equal."""

    def test_variants_match(self):
        """Scheme, www, query, fragment and trailing slash do not matter."""
        base = HackerNewsLookup.normalize(ARTICLE)
        for variant in [
            "http://example.org/world/some-story-2026-01-01",
            "https://EXAMPLE.org/world/some-story-2026-01-01/?utm_source=x&ref=a",
            "https://www.example.org/world/some-story-2026-01-01#top",
            "  https://example.org/world/some-story-2026-01-01/  ",
        ]:
            with self.subTest(variant=variant):
                self.assertEqual(HackerNewsLookup.normalize(variant), base)

    def test_different_paths_differ(self):
        """Path case and a different story still differ."""
        base = HackerNewsLookup.normalize(ARTICLE)
        self.assertNotEqual(
            base, HackerNewsLookup.normalize("https://example.org/world/Some-Story")
        )
        self.assertNotEqual(
            base, HackerNewsLookup.normalize("https://example.org/world/other-story")
        )

    def test_odd_ports_kept(self):
        """A non-standard port is part of the address."""
        self.assertEqual(
            HackerNewsLookup.normalize("https://example.org:8443/a/b"),
            "example.org:8443/a/b",
        )
        self.assertEqual(
            HackerNewsLookup.normalize("https://example.org:443/a/b"), "example.org/a/b"
        )

    def test_rejects_bad_links(self):
        """Not an absolute web link."""
        for bad in ["", "example.org/a", "ftp://example.org/a", "https://", "a b"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                HackerNewsLookup.normalize(bad)


class FindTests(unittest.TestCase):
    """Searching and filtering."""

    def test_keeps_only_exact_matches(self):
        """Hits that share words but point elsewhere are dropped."""
        net = Recorder(
            reply(
                [
                    hit("1", "http://example.org/world/some-story-2026-01-01?utm=1", 5),
                    hit("2", "https://example.org/other/some-story-2026-01-01", 99),
                    hit("3", "https://example.org/world/some-story-2026-01-01/", 20, 7),
                    hit("4", None, 50),
                ]
            )
        )
        result = HackerNewsLookup(opener=net).find(ARTICLE)
        self.assertEqual([p["story_id"] for p in result["pickups"]], ["3", "1"])
        top = result["pickups"][0]
        self.assertEqual((top["points"], top["comments"]), (20, 7))
        self.assertEqual(top["hn_url"], "https://news.ycombinator.com/item?id=3")
        self.assertFalse(result["more_results"])

    def test_messy_link_searches_the_slug_only(self):
        """The query holds the slug, restricted to the url field, stories only."""
        net = Recorder(reply([]))
        HackerNewsLookup(opener=net).find(ARTICLE + "?utm_source=x#y")
        self.assertEqual(len(net.addresses), 1)
        address = net.addresses[0]
        self.assertIn("query=some-story-2026-01-01&", address)
        self.assertIn("restrictSearchableAttributes=url", address)
        self.assertIn("tags=story", address)
        self.assertNotIn("utm_source", address)

    def test_no_matches_is_an_empty_list(self):
        """A completed search with no hits is a real zero."""
        result = HackerNewsLookup(opener=Recorder(reply([]))).find(ARTICLE)
        self.assertEqual(result["pickups"], [])
        self.assertNotIn("error", result)

    def test_ties_sort_by_story_id(self):
        """Equal points give a steady order."""
        net = Recorder(
            reply([hit("9", ARTICLE, 3), hit("2", ARTICLE, 3), hit("5", ARTICLE, 8)])
        )
        ids = [
            p["story_id"] for p in HackerNewsLookup(opener=net).find(ARTICLE)["pickups"]
        ]
        self.assertEqual(ids, ["5", "2", "9"])

    def test_more_pages_flagged(self):
        """More pages than were read means the list may be incomplete."""
        net = Recorder(reply([hit("1", ARTICLE)], pages=3))
        self.assertTrue(HackerNewsLookup(opener=net).find(ARTICLE)["more_results"])

    def test_missing_counts_become_zero(self):
        """Null points and comments do not crash."""
        odd = hit("1", ARTICLE)
        odd["points"] = None
        del odd["num_comments"]
        result = HackerNewsLookup(opener=Recorder(reply([odd]))).find(ARTICLE)
        self.assertEqual(result["pickups"][0]["points"], 0)
        self.assertEqual(result["pickups"][0]["comments"], 0)

    def test_homepage_and_section_fronts_refused(self):
        """No slug, no search, and no network call."""
        net = Recorder()
        for bad in ["https://example.org", "https://example.org/", "not a link"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                HackerNewsLookup(opener=net).find(bad)
        self.assertEqual(net.addresses, [])


class FailureTests(unittest.TestCase):
    """Failures must never look like "no stories"."""

    def test_retries_once_then_succeeds(self):
        """A rate limit then a good reply works."""
        pauses = []
        net = Recorder(http_error(429), reply([hit("1", ARTICLE)]))
        result = HackerNewsLookup(opener=net, sleep=pauses.append).find(ARTICLE)
        self.assertEqual(len(result["pickups"]), 1)
        self.assertEqual(len(net.addresses), 2)
        self.assertEqual(len(pauses), 1)

    def test_two_failures_raise(self):
        """Two server errors give up."""
        net = Recorder(http_error(503), http_error(503))
        with self.assertRaisesRegex(SearchFailed, "HTTP 503"):
            HackerNewsLookup(opener=net, sleep=lambda s: None).find(ARTICLE)

    def test_client_error_not_retried(self):
        """A 400 is not retried."""
        net = Recorder(http_error(400))
        with self.assertRaisesRegex(SearchFailed, "HTTP 400"):
            HackerNewsLookup(opener=net, sleep=lambda s: None).find(ARTICLE)
        self.assertEqual(len(net.addresses), 1)

    def test_unreachable(self):
        """A network failure twice gives a plain message."""
        net = Recorder(error.URLError("down"), error.URLError("down"))
        with self.assertRaisesRegex(SearchFailed, "could not be reached"):
            HackerNewsLookup(opener=net, sleep=lambda s: None).find(ARTICLE)

    def test_bad_bodies(self):
        """Non-JSON and wrong shapes are errors."""
        for body in [b"<html>blocked</html>", b"[]", b'{"hits": "x"}', b"{}"]:
            with self.subTest(body=body), self.assertRaises(SearchFailed):
                HackerNewsLookup(opener=Recorder(body)).find(ARTICLE)

    def test_one_failure_does_not_hide_the_rest(self):
        """find_all marks the failed link and still returns the others."""
        net = Recorder(reply([hit("1", ARTICLE)]), http_error(400), reply([]))
        results = HackerNewsLookup(opener=net, sleep=lambda s: None).find_all(
            [ARTICLE, "https://example.org/a/b-1", "https://example.org/c"]
        )
        self.assertEqual(len(results[0]["pickups"]), 1)
        self.assertIn("error", results[1])
        self.assertNotIn("pickups", results[1])
        self.assertEqual(results[2]["pickups"], [])

    def test_bad_link_in_batch(self):
        """A malformed link gets an error entry, not a crash."""
        results = HackerNewsLookup(opener=Recorder()).find_all(["nonsense"])
        self.assertIn("error", results[0])


class MainTests(unittest.TestCase):
    """The command line wrapper."""

    def run_main(self, text, lookup=None):
        """Run main with fake streams and return (code, stdout text)."""
        out = io.StringIO()
        code = main(io.StringIO(text), out, lookup)
        return code, out.getvalue()

    def test_prints_json(self):
        """Valid input prints one result per link."""
        lookup = HackerNewsLookup(opener=Recorder(reply([hit("1", ARTICLE, 4)])))
        code, text = self.run_main(json.dumps({"urls": [ARTICLE]}), lookup)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)[0]["pickups"][0]["points"], 4)

    def test_bad_input_exits_2(self):
        """Wrong shapes, empty lists and too many links are refused."""
        too_many = json.dumps({"urls": [ARTICLE] * 101})
        for text in [
            "",
            "nope",
            "{}",
            '{"urls": []}',
            '{"urls": [1]}',
            '{"urls": "x"}',
            "[]",
            too_many,
        ]:
            with self.subTest(text=text[:30]):
                code, out = self.run_main(text, HackerNewsLookup(opener=Recorder()))
                self.assertEqual(code, 2)
                self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()

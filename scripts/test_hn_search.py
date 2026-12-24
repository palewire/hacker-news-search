"""Tests for hn_search. Fake responses only: no network, no account."""

import io
import json
import unittest
from typing import ClassVar
from urllib import error, parse

from hn_search import HackerNewsSearch, SearchFailed, main, valid_request

ARTICLE = "https://www.example.org/world/some-story-2026-01-01/"


def story(object_id, url=ARTICLE, points=1, comments=0, title="A story", **extra):
    """Build one fake story hit."""
    raw = {
        "objectID": str(object_id),
        "url": url,
        "points": points,
        "num_comments": comments,
        "author": "someone",
        "title": title,
        "created_at": "2026-01-01T12:00:00Z",
    }
    raw.update(extra)
    return raw


def comment(object_id, text="<p>Hello &amp; welcome", **extra):
    """Build one fake comment hit."""
    raw = {
        "objectID": str(object_id),
        "comment_text": text,
        "author": "ann",
        "story_id": 99,
        "story_title": "Parent story",
        "story_url": "https://example.org/parent",
        "created_at": "2026-01-02T12:00:00Z",
    }
    raw.update(extra)
    return raw


def reply(hits, pages=1, total=None):
    """Encode a fake search response."""
    body = {
        "hits": hits,
        "nbPages": pages,
        "nbHits": len(hits) if total is None else total,
    }
    return json.dumps(body).encode()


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

    def params(self, n=0):
        """Return the query parameters of the nth call."""
        return dict(parse.parse_qsl(parse.urlsplit(self.addresses[n]).query))


def http_error(code):
    """Build a fake HTTP failure."""
    return error.HTTPError("https://x", code, "bad", {}, None)


def searcher(*items):
    """Build a searcher with fake network and no pauses."""
    net = Recorder(*items)
    return HackerNewsSearch(opener=net, sleep=lambda s: None), net


class HelperTests(unittest.TestCase):
    """Small helpers."""

    def test_normalize_variants_match(self):
        """Scheme, www, query, fragment and trailing slash do not matter."""
        base = HackerNewsSearch.normalize(ARTICLE)
        for variant in [
            "http://example.org/world/some-story-2026-01-01",
            "https://EXAMPLE.org/world/some-story-2026-01-01/?utm_source=x&ref=a",
            "https://www.example.org/world/some-story-2026-01-01#top",
        ]:
            with self.subTest(variant=variant):
                self.assertEqual(HackerNewsSearch.normalize(variant), base)
        self.assertNotEqual(
            base, HackerNewsSearch.normalize("https://example.org/world/Some-Story")
        )

    def test_normalize_rejects_bad_links(self):
        """Not an absolute web link."""
        for bad in ["", "example.org/a", "ftp://example.org/a", "https://", "a b"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                HackerNewsSearch.normalize(bad)

    def test_plain_text(self):
        """HTML becomes plain text and long text is cut."""
        self.assertEqual(
            HackerNewsSearch.plain("a &amp; b<p>c<a href='x'>d</a>"), "a & b\n\ncd"
        )
        self.assertEqual(HackerNewsSearch.plain(None), "")
        self.assertEqual(len(HackerNewsSearch.plain("x" * 5000)), 2000)

    def test_dates(self):
        """Dates read as UTC."""
        self.assertEqual(HackerNewsSearch._epoch("1970-01-02"), 86400)
        self.assertEqual(HackerNewsSearch._epoch("1970-01-01T01:00:00+01:00"), 0)
        with self.assertRaises(ValueError):
            HackerNewsSearch._epoch("yesterday")


class UrlTests(unittest.TestCase):
    """Exact-link lookup."""

    def test_keeps_only_exact_matches(self):
        """Hits that share words but point elsewhere are dropped."""
        sr, _ = searcher(
            reply(
                [
                    story(1, "http://example.org/world/some-story-2026-01-01?utm=1", 5),
                    story(2, "https://example.org/other/some-story-2026-01-01", 99),
                    story(3, ARTICLE, 20, 7),
                    story(4, None, 50),
                ]
            )
        )
        result = sr.find_url(ARTICLE)
        self.assertEqual([p["id"] for p in result["pickups"]], ["3", "1"])
        self.assertEqual(
            (result["pickups"][0]["points"], result["pickups"][0]["comments"]), (20, 7)
        )
        self.assertEqual(
            result["pickups"][0]["hn_url"], "https://news.ycombinator.com/item?id=3"
        )
        self.assertFalse(result["more_results"])

    def test_searches_the_slug_only(self):
        """The query holds the slug, restricted to the url field, stories only."""
        sr, net = searcher(reply([]))
        sr.find_url(ARTICLE + "?utm_source=x#y")
        sent = net.params()
        self.assertEqual(sent["query"], "some-story-2026-01-01")
        self.assertEqual(sent["restrictSearchableAttributes"], "url")
        self.assertEqual(sent["tags"], "story")

    def test_more_pages_flagged_and_ties_sorted(self):
        """More pages means the list may be incomplete, and ties sort by id."""
        sr, _ = searcher(
            reply(
                [story(9, ARTICLE, 3), story(2, ARTICLE, 3), story(5, ARTICLE, 8)],
                pages=3,
            )
        )
        result = sr.find_url(ARTICLE)
        self.assertEqual([p["id"] for p in result["pickups"]], ["5", "2", "9"])
        self.assertTrue(result["more_results"])

    def test_homepage_refused_without_a_call(self):
        """No slug, no search."""
        sr, net = searcher()
        for bad in ["https://example.org", "https://example.org/", "not a link"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sr.find_url(bad)
        self.assertEqual(net.addresses, [])


class SearchTests(unittest.TestCase):
    """Keyword, author, date and site search."""

    def test_defaults_search_stories_and_comments(self):
        """With no type, no tags are sent and both kinds come back."""
        sr, net = searcher(reply([story(1), comment(2)]))
        result = sr.search({"query": "rust"})
        self.assertNotIn("tags", net.params())
        self.assertIn("/search?", net.addresses[0])
        self.assertEqual([h["kind"] for h in result["hits"]], ["story", "comment"])

    def test_comment_fields(self):
        """A comment keeps its text, parent story and own link."""
        sr, _ = searcher(reply([comment(7)]))
        hit = sr.search({"query": "x", "type": "comment"})["hits"][0]
        self.assertEqual(hit["text"], "Hello & welcome")
        self.assertEqual((hit["story_id"], hit["story_title"]), ("99", "Parent story"))
        self.assertEqual(hit["story_url"], "https://example.org/parent")
        self.assertEqual(hit["hn_url"], "https://news.ycombinator.com/item?id=7")

    def test_filters_become_parameters(self):
        """Type, author, dates, points and sort reach the search."""
        sr, net = searcher(reply([]))
        sr.search(
            {
                "query": "rust",
                "type": "ask_hn",
                "author": "pg",
                "since": "1970-01-02",
                "until": "1970-01-03",
                "min_points": 50,
                "sort": "date",
            }
        )
        sent = net.params()
        self.assertIn("/search_by_date?", net.addresses[0])
        self.assertEqual(sent["tags"], "ask_hn,author_pg")
        self.assertEqual(
            sent["numericFilters"],
            "created_at_i>=86400,created_at_i<=172800,points>=50",
        )

    def test_author_alone_is_enough(self):
        """A search with only an author is allowed."""
        sr, net = searcher(reply([]))
        sr.search({"author": "dang"})
        self.assertEqual(net.params()["tags"], "author_dang")

    def test_pages_until_limit(self):
        """It pages and stops at the limit, and reports more."""
        page = [story(i) for i in range(100)]
        sr, net = searcher(
            reply(page, pages=5, total=500), reply(page, pages=5, total=500)
        )
        result = sr.search({"query": "x", "max_results": 150})
        self.assertEqual(len(result["hits"]), 150)
        self.assertEqual(net.params(1)["page"], "1")
        self.assertTrue(result["more_results"])
        self.assertEqual(result["total"], 500)

    def test_all_results_fit(self):
        """No more results when everything came back."""
        sr, _ = searcher(reply([story(1), story(2)], total=2))
        self.assertFalse(sr.search({"query": "x"})["more_results"])

    def test_zero_results_is_a_real_zero(self):
        """A completed search with no hits has no error."""
        sr, _ = searcher(reply([], total=0))
        result = sr.search({"query": "x"})
        self.assertEqual(result["hits"], [])
        self.assertNotIn("error", result)

    def test_domain_keeps_only_that_site(self):
        """A site search drops hits whose link is on another host."""
        sr, net = searcher(
            reply(
                [
                    story(1, "https://www.example.org/a"),
                    story(2, "https://news.example.org/b"),
                    story(3, "https://notexample.org/c"),
                    story(4, "https://other.com/example.org"),
                    story(5, None),
                ]
            )
        )
        result = sr.search({"domain": "example.org"})
        self.assertEqual([h["id"] for h in result["hits"]], ["1", "2"])
        self.assertEqual(net.params()["restrictSearchableAttributes"], "url")
        self.assertEqual(net.params()["tags"], "story")

    def test_bad_settings_fail_before_any_call(self):
        """Malformed settings never reach the network."""
        sr, net = searcher()
        for spec in [
            {},
            {"query": "  "},
            {"query": "x", "type": "video"},
            {"query": "x", "sort": "hot"},
            {"query": "x", "since": "yesterday"},
            {"query": "x", "min_points": 0},
            {"query": "x", "max_results": True},
            {"query": "x", "author": "not a user!"},
            {"domain": "https://example.org"},
            {"query": "x", "color": "red"},
        ]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                sr.search(spec)
        self.assertEqual(net.addresses, [])


class ItemTests(unittest.TestCase):
    """Reading a story with its comments."""

    TREE: ClassVar[dict] = {
        "id": 10,
        "type": "story",
        "title": "T",
        "url": "https://example.org/x",
        "author": "op",
        "points": 5,
        "created_at": "2026-01-01T00:00:00Z",
        "text": None,
        "children": [
            {
                "id": 11,
                "author": "a",
                "text": "<p>one",
                "created_at": "x",
                "children": [
                    {
                        "id": 12,
                        "author": "b",
                        "text": "two",
                        "created_at": "x",
                        "children": [],
                    }
                ],
            },
            {"id": 13, "author": None, "text": None, "children": []},
            {
                "id": 14,
                "author": "c",
                "text": "three",
                "created_at": "x",
                "children": [],
            },
        ],
    }

    def read(self, **kwargs):
        """Read the fake tree."""
        sr, _ = searcher(json.dumps(self.TREE).encode())
        return sr.item(10, **kwargs)

    def test_flat_list_with_depth_and_deleted_skipped(self):
        """Comments come in order with depth, and deleted ones are skipped."""
        result = self.read()
        self.assertEqual(
            [(c["id"], c["depth"]) for c in result["comments"]],
            [("11", 1), ("12", 2), ("14", 1)],
        )
        self.assertEqual(result["title"], "T")
        self.assertFalse(result["more_results"])

    def test_depth_and_count_limits_flag_more(self):
        """Limits cut the list and say so."""
        shallow = self.read(max_depth=1)
        self.assertEqual([c["id"] for c in shallow["comments"]], ["11", "14"])
        self.assertTrue(shallow["more_results"])
        short = self.read(max_comments=1)
        self.assertEqual(len(short["comments"]), 1)
        self.assertTrue(short["more_results"])

    def test_bad_id_and_limits(self):
        """Malformed ids and limits fail before any call."""
        sr, net = searcher()
        for bad in ["abc", "", True, -3, "1; drop"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sr.item(bad)
        with self.assertRaises(ValueError):
            sr.item(10, max_comments=0)
        self.assertEqual(net.addresses, [])


class FailureTests(unittest.TestCase):
    """Failures must never look like "nothing found"."""

    def test_retries_once_then_succeeds(self):
        """A rate limit then a good reply works."""
        pauses = []
        net = Recorder(http_error(429), reply([story(1)]))
        sr = HackerNewsSearch(opener=net, sleep=pauses.append)
        self.assertEqual(len(sr.search({"query": "x"})["hits"]), 1)
        self.assertEqual((len(net.addresses), len(pauses)), (2, 1))

    def test_two_failures_raise(self):
        """Two server errors give up."""
        sr, _ = searcher(http_error(503), http_error(503))
        with self.assertRaisesRegex(SearchFailed, "HTTP 503"):
            sr.search({"query": "x"})

    def test_client_error_not_retried(self):
        """A 400 is not retried."""
        sr, net = searcher(http_error(400))
        with self.assertRaisesRegex(SearchFailed, "HTTP 400"):
            sr.search({"query": "x"})
        self.assertEqual(len(net.addresses), 1)

    def test_unreachable_and_bad_bodies(self):
        """Network failure, non-JSON and wrong shapes are errors."""
        sr, _ = searcher(error.URLError("down"), error.URLError("down"))
        with self.assertRaisesRegex(SearchFailed, "could not be reached"):
            sr.search({"query": "x"})
        for body in [b"<html>blocked</html>", b"[]"]:
            with self.subTest(body=body), self.assertRaises(SearchFailed):
                searcher(body)[0].search({"query": "x"})

    def test_failure_on_second_page_is_an_error(self):
        """A half-read search is not returned as if complete."""
        sr, _ = searcher(
            reply([story(i) for i in range(100)], pages=3, total=300), http_error(400)
        )
        with self.assertRaises(SearchFailed):
            sr.search({"query": "x", "max_results": 200})

    def test_one_failure_does_not_hide_the_rest(self):
        """run marks the failed part and still returns the others."""
        sr, _ = searcher(reply([story(1)]), http_error(400), reply([], total=0))
        results = sr.run(
            {
                "urls": [ARTICLE, "https://example.org/a/b-1"],
                "searches": [{"query": "x"}],
                "items": [],
            }
        )
        self.assertEqual(len(results[0]["pickups"]), 1)
        self.assertIn("error", results[1])
        self.assertEqual(results[2]["hits"], [])

    def test_run_reports_bad_parts(self):
        """Malformed parts get error entries, not crashes."""
        sr, _ = searcher()
        results = sr.run(
            {"urls": ["nonsense"], "searches": [{}, "text"], "items": ["x"]}
        )
        self.assertEqual(len(results), 4)
        self.assertTrue(all("error" in r for r in results))


class MainTests(unittest.TestCase):
    """The command line wrapper and input checks."""

    def run_main(self, text, sr=None):
        """Run main with fake streams and return (code, stdout text)."""
        out = io.StringIO()
        return main(io.StringIO(text), out, sr), out.getvalue()

    def test_prints_json(self):
        """Valid input prints one result per part."""
        sr, _ = searcher(reply([story(1, points=4)]))
        code, text = self.run_main(json.dumps({"searches": [{"query": "x"}]}), sr)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)[0]["hits"][0]["points"], 4)

    def test_request_shapes(self):
        """The allowed and refused shapes."""
        good = [
            {"urls": [ARTICLE]},
            {"searches": [{"query": "x"}]},
            {"items": [1, "2"]},
            {"items": [1], "max_depth": 2},
        ]
        bad = [
            None,
            [],
            {},
            {"urls": []},
            {"urls": "x"},
            {"urls": [1]},
            {"urls": ["x"] * 51},
            {"searches": ["x"]},
            {"items": [None]},
            {"items": [True]},
            {"items": [1], "max_depth": "2"},
        ]
        for item in good:
            with self.subTest(good=item):
                self.assertTrue(valid_request(item))
        for item in bad:
            with self.subTest(bad=item):
                self.assertFalse(valid_request(item))

    def test_bad_input_exits_2(self):
        """Refused input prints nothing on stdout and exits 2."""
        for text in ["", "nope", "{}", '{"urls": []}']:
            with self.subTest(text=text):
                code, out = self.run_main(text, searcher()[0])
                self.assertEqual((code, out), (2, ""))


if __name__ == "__main__":
    unittest.main()

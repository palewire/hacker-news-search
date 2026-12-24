"""Search Hacker News. Read-only; standard library only.

Reads JSON on standard input and prints JSON. It calls the public Hacker News
search at hn.algolia.com. It needs no account or key, writes nothing and keeps
no state. A request can hold any mix of three parts:

    {"urls": ["https://example.org/news/some-story-2026-01-01/"],
     "searches": [{"query": "rust", "type": "comment", "since": "2026-01-01"}],
     "items": [30450336]}
"""

import html
import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import TextIO
from urllib import error, parse, request

API = "https://hn.algolia.com/api/v1"
HN_ITEM = "https://news.ycombinator.com/item?id="
PAGE_SIZE = 100
DEFAULT_RESULTS = 30
HARD_RESULTS = 500
MAX_ITEMS = 50
DEFAULT_COMMENTS = 50
HARD_COMMENTS = 500
TEXT_LIMIT = 2000
TIMEOUT = 20
RETRY_PAUSE = 2.0
CALL_PAUSE = 0.2
TYPES = {"story", "comment", "ask_hn", "show_hn", "poll", "job"}
SORTS = {"relevance": "search", "date": "search_by_date"}


class SearchFailedError(Exception):
    """The search could not be completed, so "no results" would be a false zero."""


@dataclass
class Hit:
    """One story or comment from a search.

    Attributes:
        id: Hacker News item number.
        kind: `story` or `comment`.
        author: Username of the poster.
        created_at: When it was posted, as an ISO 8601 UTC time.
        hn_url: Address of its Hacker News page.
        title: Story title, empty for a comment.
        url: The address a story links to, empty for a text post or comment.
        points: Upvotes when indexed (stories only).
        comments: Comment count when indexed (stories only).
        text: Comment text, or a text story's body, as plain text, cut to a limit.
        story_id: For a comment, the story it belongs to.
        story_title: For a comment, that story's title.
        story_url: For a comment, the address that story links to.
    """

    id: str
    kind: str
    author: str
    created_at: str
    hn_url: str
    title: str = ""
    url: str = ""
    points: int = 0
    comments: int = 0
    text: str = ""
    story_id: str = ""
    story_title: str = ""
    story_url: str = ""


class HackerNewsSearch:
    """Searches Hacker News stories and comments, by words, link, site or item.

    Args:
        opener: Function that takes a request address and returns the response
            body as bytes. Defaults to a real network call. Tests replace it.
        sleep: Function that pauses for some seconds. Tests replace it.
    """

    def __init__(
        self,
        opener: Callable[[str], bytes] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Set up the searcher.

        Args:
            opener: Fetches an address and returns the body. Defaults to the network.
            sleep: Pauses for some seconds.
        """
        self._opener = opener or self._open
        self._sleep = sleep

    @staticmethod
    def _open(address: str) -> bytes:
        """Fetch an address over the network.

        Args:
            address: Full https address.

        Returns:
            The response body.

        Raises:
            ValueError: If the address is not https.
        """
        if not address.startswith("https://"):
            raise ValueError("Only https addresses are allowed")
        req = request.Request(address, headers={"User-Agent": "hacker-news-search"})  # noqa: S310
        with request.urlopen(req, timeout=TIMEOUT) as response:  # noqa: S310
            return response.read()

    @staticmethod
    def normalize(url: str) -> str:
        """Reduce an address to a form that can be compared.

        Drops the scheme, a leading `www.`, the query string, the fragment and
        any trailing slash, and lowercases the host. The path keeps its case.

        Args:
            url: An absolute http or https address.

        Returns:
            For example `example.org/news/story-1`.

        Raises:
            ValueError: If the address is not an absolute http or https link.

        Example:
            >>> HackerNewsSearch.normalize("http://www.Example.org/a/b/?utm=1#x")
            'example.org/a/b'
        """
        text = url.strip()
        parts = parse.urlsplit(text)
        host = (parts.hostname or "").lower().removeprefix("www.")
        if parts.scheme not in ("http", "https") or not host or " " in text:
            raise ValueError("Expected an absolute http or https link")
        port = parts.port
        if port is not None and port != (443 if parts.scheme == "https" else 80):
            host += f":{port}"
        return f"{host}{parts.path.rstrip('/')}"

    @staticmethod
    def plain(text: str | None) -> str:
        r"""Turn Hacker News's HTML text into plain text, cut to a limit.

        Args:
            text: HTML as Hacker News stores it, or None.

        Returns:
            Plain text with paragraph breaks kept.

        Example:
            >>> HackerNewsSearch.plain("a &amp; b<p>c<a href='x'>d</a>")
            'a & b\n\ncd'
        """
        if not text:
            return ""
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = re.sub(r"<p>", "\n\n", text)
        text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        return text[:TEXT_LIMIT]

    @staticmethod
    def _epoch(stamp: str) -> int:
        """Read an ISO 8601 date or time as seconds since 1970, in UTC.

        Args:
            stamp: For example `2026-01-01` or `2026-01-01T12:00:00Z`.

        Returns:
            Whole seconds.

        Example:
            >>> HackerNewsSearch._epoch("1970-01-02")
            86400
        """
        parsed = datetime.fromisoformat(stamp.strip())
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return int(parsed.timestamp())

    @staticmethod
    def _count(value: int | None, default: int, hard: int, name: str) -> int:
        """Check a requested count and cap it.

        Args:
            value: The requested number, or None for the default.
            default: Used when value is None.
            hard: The most allowed.
            name: Field name for the error message.

        Returns:
            A whole number from 1 to `hard`.

        Raises:
            ValueError: If it is not a whole number of 1 or more.

        Example:
            >>> HackerNewsSearch._count(9999, 30, 500, "max_results")
            500
        """
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} must be a whole number of 1 or more")
        return min(value, hard)

    def _get(self, address: str) -> dict:
        """Fetch JSON, retrying once on a rate limit or server error.

        Args:
            address: Full address.

        Returns:
            The decoded JSON object.

        Raises:
            SearchFailedError: If it fails twice or returns something unexpected.
        """
        for attempt in (1, 2):
            try:
                data = json.loads(self._opener(address))
            except error.HTTPError as exc:
                if attempt == 1 and exc.code in (429, 500, 502, 503, 504):
                    self._sleep(RETRY_PAUSE)
                    continue
                raise SearchFailedError(f"Search returned HTTP {exc.code}") from exc
            except (error.URLError, TimeoutError, OSError) as exc:
                if attempt == 1:
                    self._sleep(RETRY_PAUSE)
                    continue
                raise SearchFailedError("Search could not be reached") from exc
            except ValueError as exc:
                raise SearchFailedError(
                    "Search returned something other than JSON"
                ) from exc
            if not isinstance(data, dict):
                raise SearchFailedError("Search returned an unexpected shape")
            return data
        raise SearchFailedError("Search failed")  # pragma: no cover

    def _hit(self, raw: dict) -> Hit:
        """Turn one search hit into a Hit.

        Args:
            raw: One item of the search's `hits` list.

        Returns:
            The hit, as a story or a comment.
        """
        item_id = str(raw.get("objectID", ""))
        comment = raw.get("comment_text") is not None
        return Hit(
            id=item_id,
            kind="comment" if comment else "story",
            author=raw.get("author") or "",
            created_at=raw.get("created_at") or "",
            hn_url=f"{HN_ITEM}{item_id}",
            title=raw.get("title") or "",
            url=raw.get("url") or "",
            points=raw.get("points") or 0,
            comments=raw.get("num_comments") or 0,
            text=self.plain(
                raw.get("comment_text") if comment else raw.get("story_text")
            ),
            story_id=str(raw.get("story_id") or "") if comment else "",
            story_title=raw.get("story_title") or "" if comment else "",
            story_url=raw.get("story_url") or "" if comment else "",
        )

    def find_url(self, article_url: str) -> dict:
        """Find stories that link to one article, keeping only exact matches.

        Hacker News search matches words, not whole addresses. It finds nothing
        for an address with `http://` or tracking parameters, and it returns
        other stories that share words with the address. This searches on the
        last path segment, then keeps hits whose cleaned address equals yours.

        Args:
            article_url: Absolute address of the article.

        Returns:
            A dict with `url`, `pickups` (list of story dicts, most points
            first) and `more_results` (true if the search had more pages).

        Raises:
            ValueError: If the address is malformed or has no path segment
                (a homepage or a section front).

        Example:
            >>> HackerNewsSearch(
            ...     opener=lambda a: b'{"hits": [], "nbPages": 0}'
            ... ).find_url("https://example.org/news/a-story-2026-01-01/")["pickups"]
            []
        """
        target = self.normalize(article_url)
        slug = target.rsplit("/", 1)[-1]
        if "/" not in target or not slug:
            raise ValueError("Needs an article address with a path, not a homepage")
        query = parse.urlencode({
            "query": slug,
            "tags": "story",
            "restrictSearchableAttributes": "url",
            "hitsPerPage": 50,
        })
        data = self._get(f"{API}/search?{query}")
        hits = []
        for raw in data.get("hits") or []:
            link = raw.get("url")
            try:
                same = bool(link) and self.normalize(link) == target
            except ValueError:
                same = False
            if same:
                hits.append(self._hit(raw))
        hits.sort(key=lambda h: (-h.points, h.id))
        return {
            "url": article_url,
            "pickups": [asdict(h) for h in hits],
            "more_results": (data.get("nbPages") or 0) > 1,
        }

    def search(self, spec: dict) -> dict:
        """Search stories or comments.

        Args:
            spec: Search settings. `query` (words; may be empty if `domain` or
                `author` is given), `type` (`story`, `comment`, `ask_hn`,
                `show_hn`, `poll` or `job`; default both stories and comments),
                `sort` (`relevance` or `date`; default relevance), `since` and
                `until` (ISO 8601 dates or times), `min_points`, `author`,
                `domain` (keep only stories linking to that site, such as
                `example.org`) and `max_results` (default 30, at most 500).

        Returns:
            A dict with `search` (the settings used), `total` (how many matched
            in all), `hits` (list of Hit dicts) and `more_results` (true if more
            matched than were returned).

        Raises:
            ValueError: If a setting is malformed or nothing to search for is given.
        """
        known = {
            "query",
            "type",
            "sort",
            "since",
            "until",
            "min_points",
            "author",
            "domain",
            "max_results",
        }
        extra = set(spec) - known
        if extra:
            raise ValueError(f"Unknown search setting: {min(extra)}")
        query = str(spec.get("query") or "").strip()
        author = spec.get("author")
        domain = spec.get("domain")
        if not (query or author or domain):
            raise ValueError("Give a query, an author or a domain")
        kind = spec.get("type")
        if kind is not None and kind not in TYPES:
            raise ValueError(f"type must be one of {sorted(TYPES)}")
        sort = spec.get("sort") or "relevance"
        if sort not in SORTS:
            raise ValueError("sort must be relevance or date")
        limit = self._count(
            spec.get("max_results"), DEFAULT_RESULTS, HARD_RESULTS, "max_results"
        )
        tags, filters = [], []
        if kind:
            tags.append(kind)
        if author:
            if not isinstance(author, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{2,15}", author
            ):
                raise ValueError("author must be a Hacker News username")
            tags.append(f"author_{author}")
        if spec.get("since"):
            filters.append(f"created_at_i>={self._epoch(spec['since'])}")
        if spec.get("until"):
            filters.append(f"created_at_i<={self._epoch(spec['until'])}")
        if spec.get("min_points") is not None:
            points = self._count(spec["min_points"], 1, 10**7, "min_points")
            filters.append(f"points>={points}")
        params = {"query": query, "hitsPerPage": min(PAGE_SIZE, limit)}
        if tags:
            params["tags"] = ",".join(tags)
        if filters:
            params["numericFilters"] = ",".join(filters)
        site = None
        if domain:
            if not isinstance(domain, str) or not re.fullmatch(
                r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}", domain.strip()
            ):
                raise ValueError("domain should look like example.org")
            site = domain.strip().lower().removeprefix("www.")
            params["query"] = (query + " " + site).strip()
            params["restrictSearchableAttributes"] = "url" if not query else "title,url"
            params.setdefault("tags", "story")
        hits, total, page = [], 0, 0
        endpoint = SORTS[sort]
        while len(hits) < limit:
            data = self._get(
                f"{API}/{endpoint}?{parse.urlencode(dict(params, page=page))}"
            )
            raw_hits = data.get("hits") or []
            total = data.get("nbHits") or 0
            for raw in raw_hits:
                if site:
                    try:
                        host = self.normalize(raw.get("url") or "").split("/")[0]
                    except ValueError:
                        continue
                    if host != site and not host.endswith("." + site):
                        continue
                hits.append(self._hit(raw))
            page += 1
            if not raw_hits or page >= (data.get("nbPages") or 0):
                break
            self._sleep(CALL_PAUSE)
        shown = hits[:limit]
        if site:
            more = page < (data.get("nbPages") or 0) or len(hits) > limit
        else:
            more = total > len(shown)
        return {
            "search": spec,
            "total": total,
            "hits": [asdict(h) for h in shown],
            "more_results": more,
        }

    def item(
        self,
        item_id: int | str,
        max_comments: int | None = None,
        max_depth: int | None = None,
    ) -> dict:
        """Read one story or comment with its replies.

        Args:
            item_id: Hacker News item number.
            max_comments: Most comments to return (default 50, at most 500).
            max_depth: Deepest reply level to include, 1 for top-level comments
                only. Default 3.

        Returns:
            A dict with the item (`id`, `kind`, `title`, `url`, `author`,
            `points`, `created_at`, `text`, `hn_url`), `comments` (a flat list,
            each with `depth`) and `more_results` (true if comments were left out).

        Raises:
            ValueError: If the id or a limit is malformed.
        """
        if isinstance(item_id, bool) or not str(item_id).isdigit():
            raise ValueError("item must be a whole number")
        limit = self._count(
            max_comments, DEFAULT_COMMENTS, HARD_COMMENTS, "max_comments"
        )
        depth = self._count(max_depth, 3, 20, "max_depth")
        data = self._get(f"{API}/items/{int(item_id)}")
        out, left_out = [], False

        def walk(children: list | None, level: int) -> None:
            nonlocal left_out
            for child in children or []:
                if child.get("author") is None and not child.get("text"):
                    continue
                if len(out) >= limit or level > depth:
                    left_out = True
                    continue
                out.append({
                    "id": str(child.get("id")),
                    "depth": level,
                    "author": child.get("author") or "",
                    "created_at": child.get("created_at") or "",
                    "text": self.plain(child.get("text")),
                    "hn_url": f"{HN_ITEM}{child.get('id')}",
                })
                walk(child.get("children"), level + 1)

        walk(data.get("children"), 1)
        return {
            "id": str(data.get("id")),
            "kind": data.get("type") or "",
            "title": data.get("title") or "",
            "url": data.get("url") or "",
            "author": data.get("author") or "",
            "points": data.get("points") or 0,
            "created_at": data.get("created_at") or "",
            "text": self.plain(data.get("text")),
            "hn_url": f"{HN_ITEM}{data.get('id')}",
            "comments": out,
            "more_results": left_out,
        }

    def run(self, payload: dict) -> list[dict]:
        """Run every part of a request. A failure never hides the others.

        Args:
            payload: The decoded input: optional `urls`, `searches` and
                `items` (lists), and `max_comments` and `max_depth` for items.

        Returns:
            One result per link, then per search, then per item, in order. A
            part that failed has an `error` message and no results: an error
            is not "nothing found".
        """
        results = []
        for url in payload.get("urls") or []:
            results.append(self._safe({"url": url}, lambda u=url: self.find_url(u)))
            self._sleep(CALL_PAUSE)
        for spec in payload.get("searches") or []:
            results.append(self._safe({"search": spec}, lambda s=spec: self.search(s)))
            self._sleep(CALL_PAUSE)
        for item_id in payload.get("items") or []:
            results.append(
                self._safe(
                    {"id": str(item_id)},
                    lambda i=item_id: self.item(
                        i, payload.get("max_comments"), payload.get("max_depth")
                    ),
                )
            )
            self._sleep(CALL_PAUSE)
        return results

    @staticmethod
    def _safe(label: dict, call: Callable[[], dict]) -> dict:
        """Run one lookup and turn a failure into an error entry.

        Args:
            label: Fields to show with an error, to say which lookup failed.
            call: Function that does the lookup.

        Returns:
            The lookup's result, or `label` plus an `error` message.
        """
        try:
            return call()
        except (ValueError, TypeError, SearchFailedError) as exc:
            return {**label, "error": str(exc)}


def valid_request(payload: object) -> bool:
    """Check the shape of the input.

    Args:
        payload: The decoded JSON input.

    Returns:
        True if it has at least one of `urls`, `searches` or `items`, each a
        short list of the right kind of thing.

    Example:
        >>> valid_request({"searches": [{"query": "rust"}]})
        True
    """
    if not isinstance(payload, dict):
        return False
    parts = {"urls": str, "searches": dict, "items": (int, str)}
    for key, kind in parts.items():
        value = payload.get(key)
        if value is None:
            continue
        if not isinstance(value, list) or len(value) > MAX_ITEMS:
            return False
        if not all(isinstance(v, kind) and not isinstance(v, bool) for v in value):
            return False
    for key in ("max_comments", "max_depth"):
        if payload.get(key) is not None and (
            isinstance(payload[key], bool) or not isinstance(payload[key], int)
        ):
            return False
    return any(payload.get(k) for k in parts)


def main(
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    search: HackerNewsSearch | None = None,
) -> int:
    """Read JSON from standard input and print results as JSON.

    Args:
        stdin: Input stream, defaults to standard input.
        stdout: Output stream, defaults to standard output.
        search: Searcher to use, defaults to a real one.

    Returns:
        0 on success, 2 if the input is not the expected JSON.

    Example:
        echo '{"searches": [{"query": "rust", "type": "story"}]}' |
        python3 -B hn_search.py
    """
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        payload = json.load(stdin)
    except ValueError:
        payload = None
    if payload is None or not valid_request(payload):
        print(
            'Expected JSON with "urls", "searches" and/or "items" lists '
            f"of at most {MAX_ITEMS} entries each.",
            file=sys.stderr,
        )
        return 2
    results = (search or HackerNewsSearch()).run(payload)
    json.dump(results, stdout, indent=2, ensure_ascii=False)
    stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

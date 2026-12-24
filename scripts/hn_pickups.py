"""Find Hacker News stories that link to an article. Read-only; standard library only.

Reads JSON on standard input, for example
`{"urls": ["https://example.org/news/some-story-2026-01-01/"]}`, and prints one
JSON result per link. It calls the public Hacker News search at
hn.algolia.com. It needs no key, writes nothing and keeps no state.
"""

import json
import sys
import time
from dataclasses import asdict, dataclass
from urllib import error, parse, request

SEARCH_URL = "https://hn.algolia.com/api/v1/search"
STORY_URL = "https://news.ycombinator.com/item?id="
PAGE_SIZE = 50
MAX_LINKS = 100
TIMEOUT = 20
RETRY_PAUSE = 2.0


@dataclass
class Pickup:
    """One Hacker News story whose link matches the article.

    Attributes:
        story_id: Hacker News item number.
        points: Upvotes when the search last indexed the story.
        comments: Comment count when the search last indexed the story.
        author: Hacker News username of the submitter.
        created_at: When the story was submitted, as an ISO 8601 UTC time.
        hn_url: Address of the discussion page.
        linked_url: The address the submitter posted, as stored by Hacker News.
    """

    story_id: str
    points: int
    comments: int
    author: str
    created_at: str
    hn_url: str
    linked_url: str


class SearchFailed(Exception):
    """The search could not be completed, so "no stories" would be a false zero."""


class HackerNewsLookup:
    """Looks up Hacker News stories by article link and keeps only exact matches.

    Hacker News search matches words, not whole addresses. It finds nothing for
    an address with `http://` or tracking parameters, and it also returns other
    stories that share words with the slug. This class cleans the address,
    searches on the last path segment, then keeps only hits whose cleaned
    address equals the article's.

    Args:
        opener: Function that takes a request address and returns the response
            body as bytes. Defaults to a real network call. Tests replace it.
        sleep: Function that pauses for some seconds. Tests replace it.
    """

    def __init__(self, opener=None, sleep=time.sleep):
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
            urllib.error.URLError: On network or HTTP failure.
        """
        req = request.Request(address, headers={"User-Agent": "hacker-news-pickups"})
        with request.urlopen(req, timeout=TIMEOUT) as response:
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
            >>> HackerNewsLookup.normalize("http://www.Example.org/a/b/?utm=1#x")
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

    def _get(self, address: str) -> dict:
        """Fetch JSON, retrying once on a rate limit or server error.

        Args:
            address: Full search address.

        Returns:
            The decoded JSON object.

        Raises:
            SearchFailed: If the search fails twice or returns something else.
        """
        for attempt in (1, 2):
            try:
                data = json.loads(self._opener(address))
            except error.HTTPError as exc:
                if attempt == 1 and exc.code in (429, 500, 502, 503, 504):
                    self._sleep(RETRY_PAUSE)
                    continue
                raise SearchFailed(f"Search returned HTTP {exc.code}") from exc
            except (error.URLError, TimeoutError, OSError) as exc:
                if attempt == 1:
                    self._sleep(RETRY_PAUSE)
                    continue
                raise SearchFailed("Search could not be reached") from exc
            except ValueError as exc:
                raise SearchFailed("Search returned something other than JSON") from exc
            if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
                raise SearchFailed("Search returned an unexpected shape")
            return data
        raise SearchFailed("Search failed")  # pragma: no cover

    def find(self, article_url: str) -> dict:
        """Find stories that link to the article.

        Args:
            article_url: Absolute address of the article.

        Returns:
            A dict with `url`, `pickups` (a list of Pickup dicts, most points
            first) and `more_results` (true if the search had more pages than
            were read, so there may be matches not shown).

        Raises:
            ValueError: If the address is malformed or has no usable last
                path segment (for example a homepage or a section front).
            SearchFailed: If the search could not be completed.

        Example:
            >>> HackerNewsLookup(opener=lambda a: b'{"hits": [], "nbPages": 0}').find(
            ...     "https://example.org/news/a-story-2026-01-01/"
            ... )["pickups"]
            []
        """
        target = self.normalize(article_url)
        slug = target.rsplit("/", 1)[-1]
        if "/" not in target or not slug:
            raise ValueError("Needs an article address with a path, not a homepage")
        query = parse.urlencode(
            {
                "query": slug,
                "tags": "story",
                "restrictSearchableAttributes": "url",
                "hitsPerPage": PAGE_SIZE,
            }
        )
        data = self._get(f"{SEARCH_URL}?{query}")
        pickups = []
        for hit in data["hits"]:
            link = hit.get("url")
            try:
                same = bool(link) and self.normalize(link) == target
            except ValueError:
                same = False
            if same:
                story_id = str(hit["objectID"])
                pickups.append(
                    Pickup(
                        story_id=story_id,
                        points=hit.get("points") or 0,
                        comments=hit.get("num_comments") or 0,
                        author=hit.get("author") or "",
                        created_at=hit.get("created_at") or "",
                        hn_url=f"{STORY_URL}{story_id}",
                        linked_url=link,
                    )
                )
        pickups.sort(key=lambda p: (-p.points, p.story_id))
        return {
            "url": article_url,
            "pickups": [asdict(p) for p in pickups],
            "more_results": (data.get("nbPages") or 0) > 1,
        }

    def find_all(self, urls: list[str]) -> list[dict]:
        """Look up several links. A failure on one link never hides the others.

        Args:
            urls: Article addresses.

        Returns:
            One result per link, in order. A link that could not be checked has
            an `error` message and no `pickups`: an error is not "no stories".
        """
        results = []
        for url in urls:
            try:
                results.append(self.find(url))
            except (ValueError, SearchFailed) as exc:
                results.append({"url": url, "error": str(exc)})
        return results


def main(stdin=None, stdout=None, lookup: HackerNewsLookup | None = None) -> int:
    """Read JSON from standard input and print results as JSON.

    Args:
        stdin: Input stream, defaults to standard input.
        stdout: Output stream, defaults to standard output.
        lookup: Lookup to use, defaults to a real one.

    Returns:
        0 on success, 2 if the input is not the expected JSON.

    Example:
        echo '{"urls": ["https://example.org/news/a-story-2026-01-01/"]}' |
        python3 -B hn_pickups.py
    """
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        payload = json.load(stdin)
        urls = payload["urls"]
        if (
            not isinstance(urls, list)
            or not urls
            or len(urls) > MAX_LINKS
            or not all(isinstance(u, str) for u in urls)
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        print(
            f'Expected JSON like {{"urls": ["https://..."]}} with 1 to {MAX_LINKS} links.',
            file=sys.stderr,
        )
        return 2
    results = (lookup or HackerNewsLookup()).find_all(urls)
    json.dump(results, stdout, indent=2)
    stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

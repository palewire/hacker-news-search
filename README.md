# hacker-news-search

An [OpenClaw](https://openclaw.ai) skill for searching Hacker News. It looks up stories and comments by words, author, date, site or exact article link, and reads a story with its comments. It was built for newsrooms tracking who shared their stories, and it works for any Hacker News research.

- **Three kinds of lookup, in one JSON request.** `urls` finds stories linking an exact article. `searches` finds stories or comments by words, type (including Ask HN and Show HN), author, site, date range and points. `items` reads a story with its comment tree.
- **Exact article matching.** Hacker News's search matches words, not whole addresses, and finds nothing for `http://` or tracking parameters. The helper cleans the address, searches on its last path segment, and keeps only stories whose cleaned address equals yours.
- **Honest failures.** A failed lookup returns an `error`, never an empty list. A partial result sets `more_results`.
- **Read-only.** No account, no key, no writes. It calls only `hn.algolia.com`.
- **Standard library only.** Python 3.11+.

## Use

```
echo '{"searches": [{"query": "heat storms", "type": "story", "since": "2026-10-01"}]}' | python3 -B skills/hacker-news-search/scripts/hn_search.py
echo '{"urls": ["https://example.org/news/some-story-2026-01-01/"]}' | python3 -B skills/hacker-news-search/scripts/hn_search.py
echo '{"items": [30450336], "max_comments": 20}' | python3 -B skills/hacker-news-search/scripts/hn_search.py
```

See [SKILL.md](skills/hacker-news-search/SKILL.md) for every setting and how an agent should read the results.

## Limits

- `urls` and `domain` find story submissions only. To find comments that mention a link, search comments for the address.
- Hacker News search is fuzzy on words. Open a result before quoting it.
- `urls` matches the address you give. A mirror, archive copy, short link or older address needs its own lookup.
- Counts are what the search last indexed and can lag.

## Install

Install from [ClawHub](https://clawhub.ai) once published, or copy `skills/hacker-news-search/` into your OpenClaw skills folder.

## Develop

```
make install
make verify
```

Tests use fake network responses only. See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) and [RELEASING.md](RELEASING.md).

## License

MIT. See [LICENSE](LICENSE).

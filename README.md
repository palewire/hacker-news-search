# hacker-news-search

An [OpenClaw](https://openclaw.ai) plugin, with a bundled skill, for searching Hacker News. It looks up stories and comments by words, author, date, site or exact article link, and reads a story with its comments. It was built for newsrooms tracking who shared their stories, and it works for any Hacker News research.

- **Three tools.** `hn_article_links` finds stories linking exact articles. `hn_search` finds stories or comments by words, type (including Ask HN and Show HN), author, site, date range and points. `hn_item` reads a story with its comment tree.
- **Exact article matching.** Hacker News's search matches words, not whole addresses, and finds nothing for `http://` or tracking parameters. The client cleans the address, searches on its last path segment, and keeps only stories whose cleaned address equals yours.
- **Honest failures.** A failed lookup throws, and `hn_article_links` reports each address on its own. Nothing fails into an empty list. A partial result sets `moreResults`.
- **Read-only.** No account, no key, no writes. It calls only `hn.algolia.com`.
- **One dependency.** TypeScript, with `typebox` for tool schemas.

## Install

```sh
openclaw plugins install @palewire/hacker-news-search
```

The bundled skill, [skills/hacker-news-search/SKILL.md](skills/hacker-news-search/SKILL.md), appears once the plugin is enabled and tells an agent when to use each tool and how to read the results.

## Limits

- `hn_article_links` and `domain` find story submissions only. To find comments that mention a link, search comments for the address.
- Hacker News search is fuzzy on words. Open a result before quoting it.
- `hn_article_links` matches the address you give. A mirror, archive copy, short link or older address needs its own lookup.
- Counts are what the search last indexed and can lag.

## Develop

```sh
npm ci --ignore-scripts
npm run check
```

Tests use fake network responses only. See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) and [RELEASING.md](RELEASING.md).

## License

MIT. See [LICENSE](LICENSE).

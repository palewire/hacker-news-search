# hacker-news-pickups

An [OpenClaw](https://openclaw.ai) skill that finds Hacker News stories linking to a given article, with points, comment counts and the discussion link. Built for newsrooms tracking pickups of their stories.

- **Exact matching.** Web search misses most Hacker News submissions and can't match a link exactly. This looks up Hacker News's public search (Algolia) on the link's last path segment, then keeps only stories whose cleaned address equals yours. `http` vs `https`, `www.`, tracking parameters, fragments and trailing slashes don't matter.
- **Honest failures.** A failed lookup returns an `error`, never an empty list. A full result page sets `more_results`.
- **Read-only.** No account, no key, no writes. It calls only `hn.algolia.com`.
- **Standard library only.** Python 3.11+.

## Use

```
echo '{"urls": ["https://example.org/news/some-story-2026-01-01/"]}' | python3 -B scripts/hn_pickups.py
```

Each result has `pickups` (most points first: `story_id`, `points`, `comments`, `author`, `created_at`, `hn_url`, `linked_url`), `more_results`, or an `error`. Up to 100 links per request. See [SKILL.md](SKILL.md) for how an agent should read the results.

## Limits

- Finds story submissions only, not comments that mention a link.
- Matches the address you give. A mirror, archive copy, short link or older address needs its own lookup.
- Counts are what the search last indexed and can lag.

## Install

Copy this folder into your OpenClaw skills folder, or install from ClawHub once published.

## Develop

```
python3 -B -m unittest discover -s scripts
python3 -I -m doctest scripts/hn_pickups.py
ruff check . && ruff format --check .
```

Tests use fake network responses only.

## License

MIT. See [LICENSE](LICENSE).

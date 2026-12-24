# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.2]

### Changed

- The ClawHub listing description no longer starts with "OpenClaw plugin and skill:".
- The minimum OpenClaw version is now 2026.12.18, the version the plugin was tested on. The 1.1.0 and 1.1.1 releases asked for 2026.12.19 and would not install on 2026.12.18.

### Added

- Each ClawHub release now also creates a GitHub release with the changelog entry and the published archive.

## [1.1.1]

### Added

- The Hacker News icon, so the plugin has a thumbnail in the catalog.
- A catalog category (`research`), three starter prompts and `replaySafe` tool metadata in the manifest.
- Package metadata: author, homepage, bug tracker, keywords and install hints.

### Changed

- The plugin loads on demand instead of at Gateway startup.
- The release archive now includes the icon, README and license, which `openclaw plugins pack` leaves out.

## [1.1.0]

### Added

- A plugin with three tools (`hn_search`, `hn_article_links`, `hn_item`), and the skill now ships inside it.

### Changed

- The code is TypeScript, and the Python helper is gone. The tools throw on failure instead of returning an `error` entry, except `hn_article_links`, which still reports each address on its own.
- Tooling moved from `uv`, Ruff and `ty` to `npm`, `oxlint`, `oxfmt`, `tsc` and `vitest`.
- Releases publish the plugin package to ClawHub from a version tag.

## [1.0.0]

First public release of the skill.

### Added

- `urls`: find stories that link to an exact article, ignoring `http` versus
  `https`, `www.`, tracking parameters and trailing slashes.
- `searches`: search stories or comments by words, type, author, site, dates and
  points.
- `items`: read a story with its comments.
- Failed lookups return an `error`, never an empty result.
- Project tooling (`uv`, `make`, Ruff, `ty`, Zizmor, pre-commit, CodeQL,
  Scorecard, Dependabot) and a release workflow that publishes the skill to
  ClawHub from a version tag.

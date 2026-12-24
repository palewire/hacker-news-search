# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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

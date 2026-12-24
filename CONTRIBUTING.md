# Contributing

Thanks for helping. Bug reports, ideas and pull requests are welcome.

## Set up

You need [uv](https://docs.astral.sh/uv/).

```sh
make install
make hooks      # runs the pre-commit checks once over everything
```

## Make a change

1. Branch from `main`.
2. Change the skill in `skills/hacker-news-search/` or its tests in `tests/`.
3. Add or update tests. They use fake responses and never touch the network.
4. Run `make verify`.
5. Add a line under `Unreleased` in `CHANGELOG.md` for any change a user would
   notice.
6. Open a pull request and fill in the template.

## Ground rules

- The skill stays read-only and standard library only.
- A failed lookup returns an error, never an empty list.
- Be kind. See the [code of conduct](CODE_OF_CONDUCT.md).

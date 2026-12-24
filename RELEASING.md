# Releasing

The skill is published to [ClawHub](https://clawhub.ai) by a GitHub Actions
workflow when a version tag is pushed. Nobody publishes from a laptop.

## How it works

1. Pushing a tag like `v1.0.1` starts `.github/workflows/release.yaml`.
2. The workflow runs every check, then reads the matching `## [1.0.1]` section
   of `CHANGELOG.md`. A tag with no matching section fails.
3. It calls ClawHub's own reusable workflow,
   [`skill-publish.yml`](https://github.com/openclaw/clawhub/blob/main/.github/workflows/skill-publish.yml),
   pinned to an exact commit, for the `skills/hacker-news-search` folder.

ClawHub picks the skill version: `1.0.0` for the first publish, then the next
patch version, and it skips a skill whose files did not change. The tag starts a
release but does not set the version. Keep the changelog section and the tag
number in step by hand.

Every pull request and push to `main` runs the same publish as a **dry run**,
which publishes nothing and needs no token.

## One-time setup (a person does this)

ClawHub does not support keyless (OIDC) publishing for skills yet, so a token is
required.

1. Create an API token for the publishing account on clawhub.ai, or with
   `clawhub login` on a trusted machine.
2. Add it as a repository secret named `CLAWHUB_TOKEN`
   (Settings → Secrets and variables → Actions). Use a token you can revoke.
3. Protect release tags so only maintainers can create `v*` tags
   (Settings → Rules → Rulesets → new tag ruleset). The secret is available to
   any workflow run from a tag, so the tag rule is what gates a release.

## Release checklist

- [ ] `make verify` passes on `main`.
- [ ] Move the `Unreleased` entries in `CHANGELOG.md` under a new
      `## [x.y.z]` heading.
- [ ] Get explicit approval for the release.
- [ ] Merge, then tag the merge commit: `git tag vX.Y.Z && git push origin vX.Y.Z`.
- [ ] Watch the **Release to ClawHub** run finish, then check the skill's page
      on clawhub.ai.

## Moving the ClawHub pin

The workflow runs ClawHub's code with the token in scope, so the pin is a
commit, not a branch. To update it, read the diff of
`.github/workflows/skill-publish.yml` between the old and new commit, then change
both `uses:` lines in `ci.yaml` and `release.yaml` together.

## Reusing this on another skill repository

Copy `release.yaml` and the `publish-dry-run` job from `ci.yaml`, change
`skill_path`, and add the `CLAWHUB_TOKEN` secret. If you later move to a shared
wrapper workflow, keep the same pinned ClawHub commit inside it.

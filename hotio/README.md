# Hotio Docker images

**Copy one existing edbfi `*-docker` repo in full.** Change only what the app requires, usually 3–6 files plus renames and branding. Preserve Hotio’s directory layout, workflows, entrypoint and s6 service model. Skip unrelated refactoring.

**Keep the runtime lean.** Reuse what the pinned base provides. For missing runtime dependencies, choose the lightest compatible option. Leave build tools and caches in the builder stage. Avoid extra scripts or stages for marginal size savings.

## Hotio family

Hotio’s CI covers caddy, qbittorrent, qflood, sabnzbd, bazarr-scribe-adapter-docker, gossnab-docker, obzorarr-docker, otpravkarr-docker, siluet-docker, zondarr-docker, base-image and website.

- In every clone, set `git config remote.origin.pushurl no-push-allowed` and never unset it. For authorised pushes use `git push git@github.com-edbfi:edbfi/<repo>.git <branch>`.
- **Pushing any branch except `workflows` can publish an image.** Open PRs from `workflows`. Treat channel merges, even pin bumps, and manual builds as releases.

## How updates reach users

In `edbfi-ci`, `sync-hotio.yml` mirrors [hotio/base](https://github.com/hotio/base) and [hotio/website](https://github.com/hotio/website). Change the generator or overlay, never the mirrors. [edbfi/base-image](https://github.com/edbfi/base-image) provides shared workflows on `workflows` and runtime images on `alpinevpn` (Alpine) and `noblevpn` (Ubuntu).

On its hourly schedule, `call-update.yml` checks app versions, [base tags](https://web.edb.fi/containers/base-image-tags.json) and packages. A bot push triggers `call-build.yml`, which builds both architectures, runs enabled smoke tests and publishes channel tags to GHCR.

For edbfi apps, `release` follows the latest GitHub Release that isn’t a prerelease. Its tag must be a plain `X.Y.Z`, and a tag without a Release publishes nothing. Publish only an owner-approved, tested commit from `main`, and never move a published tag.

Set the caller repository variable `HOTIO_RELEASE_ONLY` to `true` to limit update discovery to the existing `release` branch. Unset, empty or `false` keeps all branches except `workflows`. Builds are unchanged.

## Mirror maintenance

Every six hours, `watch-hotio.yml` checks for upstream and local changes, ignoring bot-only updates. Each sync builds one edbfi commit on Hotio’s head, skips identical trees and uses a lease to avoid overwriting concurrent bot updates. Changed upstream text stops the affected adaptation.

- Run `uv run --locked python -m hotio.mirror watch` to list due branches. Preview one with `uv run --locked python -m hotio.mirror sync --dry-run --branches base-image:workflows`. An empty preview compares all four. Bot-only package drift can show as `would push`. For live runs, select only branches listed by `watch`.
- List every edbfi `*-docker` image in [the overlay](website/overlay) with its page, navigation, index link and logo. The website sync publishes the content. Image builds update the tag JSON and tables, which the sync preserves.
- After either shared template changes, run `uv run --locked python -m hotio.check_workflows` with authenticated `gh`. Review pin differences separately. Update copies during an authorised release.

## Adding an image

Pick the closest match, such as [Obzorarr](https://github.com/edbfi/obzorarr-docker) for Bun or [Bazarr Scribe Adapter](https://github.com/edbfi/bazarr-scribe-adapter-docker) for Python. Copy `release` from `release` and `nightly` from `nightly`. Record each source commit. Add the repo and its channels to `REPOS` in [the drift check](check_workflows.py). Preserve all tracked files, modes and symlinks. Exclude `.git`.

- `meta.json` — set the source and smoke tests. Track a stable GitHub Release on `release` (default, `latest: true`) and the app’s `main` SHA on `nightly` (`latest: false`).
- `linux-amd64.Dockerfile` and `linux-arm64.Dockerfile` — adapt the build. Keep the pinned base, `IMAGE_STATS` and inherited `/init`.
- `root/etc/s6-overlay/` — adapt `init-setup-app/run` and `service-<app>/run`. Match dependency and bundle names. Run as `hotio` and persist state in `/config`.
- `README.md` — follow the [README guide](../guides/readme.md). Cover the required ports, mounts and settings.

Copy both edbfi callers byte for byte. Only `uses:` differs from Hotio, targeting `edbfi/base-image/.github/workflows/{build,update}-on-call.yml@workflows`. Keep `build.sh` and the licence unchanged. Leave `packages.txt` to automation.

**Only two shared CI templates belong in `*-docker` repos.** Keep both on `release` only. Check `pullfrog.yml` against the current `edbfi-ci` template before copying it. For `immortality.yml`, preserve the Hotio variant that checks the repository’s default branch instead of hardcoding `main`.

## Before publishing

- Review `__command` entries before `./build.sh update`. Reject empty, `null` or `*-null` pins. Run `./build.sh amd64` and `./build.sh arm64` on suitable hosts. Test startup, `test_url` and persistence.
- Verify write-default `GITHUB_TOKEN`, `PERSONAL_TOKEN` (`edbfi-hotio-container-sync`), `IMMORTALITY_TOKEN` and `DISCORD_WEBHOOK`.
- Keep `tags-table-body` in `docs/containers/<app>.md`. Omit the final `-docker` only from documentation paths. Keep it in GitHub and GHCR names.
- **Compare each channel’s tree with its recorded source commit. Justify every difference.**

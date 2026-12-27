# Adding a repo

The GitHub-side setup, which no file in a repo records. Order matters.

1. From [`shared_ci/templates/`](shared_ci/templates), copy the matching `workflows/ci-*.yml`, `workflows/pr-policy.yml`, `dependabot/dependabot.*.yml` and `pre-commit/<stack>/` config, adapted to the repo. Copy `actionlint/actionlint.pages.yaml` for Pages or `actionlint/actionlint.homebrew.yaml` for Homebrew to `.github/actionlint.yaml`. Biome repos also take `workflows/biome-migrate.yml` and repos with a scheduled workflow take `workflows/immortality.yml`. Repos that publish releases also take `scripts/release-virustotal.sh`. CI calls repo-local commands, so every check also runs locally.
   Pick distinct off-hour minutes for weekly CI, monthly keepalive and each Dependabot schedule across the account.
2. Merge it, so `ci-ok` and `pr-policy` have run: GitHub offers only checks that ran in the last 7 days.
3. Apply the settings and ruleset below.
4. Only then add [`dependabot-auto-merge.yml`](shared_ci/templates/workflows/dependabot-auto-merge.yml) and grant a Bun repo `edbfi-bun-maintenance`. Both enable auto-merge, which merges at once without the ruleset.
5. Turn on Dependabot security updates last: a security PR opened before `dependabot.yml` lands can't be rebased.
6. Fix required-peer mismatches on main before enabling `check-peers`, or main starts red.

## Settings

- Actions: enabled, SHA pinning required, default `GITHUB_TOKEN` permission read, "Allow GitHub Actions to create and approve pull requests" off.
- Merging: squash only, title `PR_TITLE` and message `COMMIT_MESSAGES`, auto-merge on, delete branch on merge, web commit sign-off required.
- Security: dependency graph, Dependabot alerts, security updates, grouped security updates (UI only), secret scanning and push protection. gitleaks runs only as a local hook.
- Pages repos: source "GitHub Actions"; the `github-pages` environment allows `main` only.

## Ruleset

One ruleset, `main`, on the default branch, and no classic branch protection:

- its only rule: required checks `ci-ok` and `pr-policy` from GitHub Actions, not strict;
- its only bypass actor: the repository admin role in mode `always`, so the owner and homebrew-taps' deploy key can push straight to main.

Every PAT and write deploy key acts as the owner, so the ruleset is a merge gate, not a security boundary.

## Credentials

Fine-grained PATs, each granted the repos that use it:

| Secret | Store | PAT and permissions | Used by |
|---|---|---|---|
| `DEPENDENCY_AUTOMERGE_TOKEN` | Dependabot, never Actions | `edbfi-dependabot-auto-merge`: Contents, Pull requests, Workflows RW | auto-merge, Biome migration |
| `BIOME_MIGRATE_TOKEN` | Dependabot | `edbfi-biome-migrate`: Contents RW | Biome migration |
| `IMMORTALITY_TOKEN` | Actions | `edbfi-workflow-immortality`: Actions RW, Metadata R | `immortality.yml` |
| `BUN_MAINTENANCE_TOKEN` | Actions, edbfi-ci only | `edbfi-bun-maintenance`: Contents, Pull requests RW | `bun-maintenance.yml` |
| `VT_API_KEY` | Actions | VirusTotal API key (not a PAT) | release `publish` and nightly `scan` jobs |
| `HOTIO_MIRROR_SYNC_TOKEN` | `edbfi-ci` Actions environment `hotio-sync` | `edbfi-hotio-mirror-sync` with Contents and Workflows RW on `base-image` and `website` only | `sync-hotio.yml` |

## Hotio mirrors

Restrict the `hotio-sync` environment to deployments from the `main` branch only. The mirror token needs no access to `edbfi-ci`. Keep the separate `edbfi-hotio-container-sync` token as `PERSONAL_TOKEN` in the base and Docker repos.

Before handing over, run **Sync Hotio mirrors** on `main` with `dry_run` checked. Disable the previous writer and drain its active runs. With `HOTIO_SYNC_ENABLED` unset, verify the deployed Pullfrog copies still match [the mirror input](hotio/pullfrog.yml). Run **Watch Hotio** manually and repeat the preview. Explain every selected branch before enabling publication.

Set the repository variable `HOTIO_SYNC_ENABLED` to `true` for scheduled watches, dispatch and publication. To pause, clear it and drain active syncs before restoring another writer. See the [Hotio guide](hotio/README.md) for branch selection.

## Pullfrog

Copy [`pullfrog.yml`](shared_ci/templates/workflows/pullfrog.yml). The Claude subscription lives at Pullfrog account scope, never in Actions secrets. Apply the review prompt with `pullfrog config set prompts.review --file shared_ci/templates/pullfrog/pullfrog-review.txt --repo <owner/repo>`, and [the settings](shared_ci/templates/pullfrog/pullfrog-settings.json) in the Pullfrog console, which has the only switches for bot PRs and base branches. `uv run --locked python shared_ci/maintenance/pullfrog.py --check <checkout>…` reports drift in existing copies.

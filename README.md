<p align="center">
  <img src="assets/svg/edbfi-ci-logo.svg" alt="edbfi-ci logo" width="160" height="160">
</p>

<h1 align="center">edbfi-ci</h1>

<p align="center"><strong>Shared CI templates, policy hooks, and review automation for edbfi repositories.</strong></p>

<p align="center">
  <a href="https://github.com/edbfi/edbfi-ci/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--or--later-blue?style=flat" alt="License: AGPL-3.0-or-later"></a>
  <a href="https://github.com/python/cpython" title="CPython source"><img src="https://img.shields.io/badge/Python-3776AB?style=flat&amp;logo=python&amp;logoColor=white" alt="Python"></a>
  <a href="https://github.com/actions/runner" title="GitHub Actions runner source"><img src="https://img.shields.io/badge/GitHub_Actions-2088FF?style=flat&amp;logo=githubactions&amp;logoColor=white" alt="GitHub Actions"></a>
  <a href="https://github.com/j178/prek"><img src="https://img.shields.io/badge/prek-4169E1?style=flat" alt="prek"></a>
  <a href="https://github.com/edbfi/edbfi-ci/actions/workflows/ci.yml?query=branch%3Amain"><img src="https://img.shields.io/github/actions/workflow/status/edbfi/edbfi-ci/ci.yml?branch=main&amp;event=push&amp;label=CI&amp;style=flat" alt="CI"></a>
</p>

Shared CI for the edbfi repos: workflow, Dependabot and prek templates, two shared prek hooks and the Pullfrog review workflow. Each repo carries its own copy of the templates, and its Dependabot PRs, majors included, merge on their own once CI passes. Changing a template here doesn't update the copies.

## Principles

1. **No human in the loop** where automation can do it safely.
2. **No holds:** no Dependabot `ignore:` entries or pinned-back versions; a broken upstream release keeps its PR red until a later release fixes it. An unavoidable exception is named at the pin, with its upstream issue.
3. **Upstream mechanisms over custom code:** Dependabot, GitHub and prek first; custom code only for what none of them does, in one copy, here.

## Scope

Shared CI covers public, active edbfi repositories with `ci.yml` and `pr-policy.yml`. Private notes and archived repositories are out of scope.

The [Hotio family](hotio/README.md) keeps Hotio’s CI. This repository maintains the generator for `edbfi/base-image` and `edbfi/website`.

## Layout

- [`shared_ci/templates/`](shared_ci/templates) groups templates by purpose. [SETUP.md](SETUP.md) covers a new repo.
- [`shared_ci/hooks/`](shared_ci/hooks) and [`.pre-commit-hooks.yaml`](.pre-commit-hooks.yaml) provide `privileged-jobs` and `check-peers`. Cut a `vX.Y.Z` tag only when these change. Consumers pin the tag's frozen SHA and Dependabot moves it.
- [`shared_ci/maintenance/`](shared_ci/maintenance) holds Pullfrog sync and daily Bun maintenance. Dependabot can't open Bun runtime-bump or audit-fix PRs (dependabot-core#4830, no Bun security updates).
- [`guides/`](guides) holds conventions for all edbfi repos, such as the [README guide](guides/readme.md).
- [`hotio/`](hotio/README.md) contains the Docker guide, mirror generator, site overlay and drift checks.
- [`checks/`](checks) guards this repo's typing configuration and lints templates.

## Local checks

Both hooks require prek 0.5.0 or newer. `privileged-jobs` uses `uv` on PATH to run managed Python 3.15 independently of the consumer’s environment. `check-peers` requires Bun.

```sh
uv sync --locked
prek run --all-files --hook-stage manual
```

## License

Except where otherwise noted, original edbfi-ci code and artwork is free software: you can redistribute it and/or modify it under the terms of the [GNU Affero General Public License](LICENSE) as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version (`AGPL-3.0-or-later`).

Third-party code and artwork retain their original licences and credits, including the MIT-licensed PhrozenByte workflow script. The generated mirrors keep Hotio’s GPL-3.0 licence.

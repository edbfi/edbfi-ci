<p align="center">
  <img src="assets/base-image.svg" alt="base-image logo" width="160" height="160">
</p>
<h1 align="center">base-image</h1>
<p align="center"><strong>Shared Hotio-derived container build workflows and VPN base images.</strong></p>
<p align="center">
  <a href="https://github.com/edbfi/base-image/blob/workflows/LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-blue?style=flat" alt="License: GPL-3.0"></a>
  <a href="https://github.com/actions/runner" title="GitHub Actions runner source"><img src="https://img.shields.io/badge/GitHub_Actions-2088FF?style=flat&amp;logo=githubactions&amp;logoColor=white" alt="GitHub Actions"></a>
  <a href="https://github.com/moby/moby" title="Docker Engine foundation source (Moby)"><img src="https://img.shields.io/badge/Docker-2496ED?style=flat&amp;logo=docker&amp;logoColor=white" alt="Docker"></a>
  <a href="https://github.com/just-containers/s6-overlay"><img src="https://img.shields.io/badge/s6--overlay-222222?style=flat" alt="s6-overlay"></a>
  <a href="https://github.com/edbfi/base-image/actions/workflows/call-build.yml?query=branch%3Aalpinevpn"><img src="https://img.shields.io/github/actions/workflow/status/edbfi/base-image/call-build.yml?branch=alpinevpn&amp;event=push&amp;label=CI%20alpinevpn&amp;style=flat" alt="CI alpinevpn"></a>
  <a href="https://github.com/edbfi/base-image/actions/workflows/call-build.yml?query=branch%3Anoblevpn"><img src="https://img.shields.io/github/actions/workflow/status/edbfi/base-image/call-build.yml?branch=noblevpn&amp;event=push&amp;label=CI%20noblevpn&amp;style=flat" alt="CI noblevpn"></a>
</p>

A generated mirror of [hotio/base](https://github.com/hotio/base). Do not edit it by hand or through pull requests.

[edbfi-ci](https://github.com/edbfi/edbfi-ci/tree/main/hotio) rebuilds each branch as one commit on Hotio’s head. Bot commits can then update `meta.json` and `packages.txt`. Make changes in the [generator](https://github.com/edbfi/edbfi-ci/tree/main/hotio/mirror).

- `workflows` hosts the reusable build and update jobs. They check version pins, preserve the last good metadata on failed lookups and map image names to [documentation pages](https://web.edb.fi/) without the final `-docker`. Maintenance fetches from this mirror. Pullfrog and a monthly keepalive replace Renovate.
- `alpinevpn` and `noblevpn` use those jobs to publish `ghcr.io/edbfi/base-image:<branch>` and update the [base image tags](https://web.edb.fi/containers/base-image/). The banner links to edbfi documentation and support. The runtime user remains `hotio`.

The workflows need the Actions secrets `PERSONAL_TOKEN`, `DISCORD_WEBHOOK` and `IMMORTALITY_TOKEN`.

Hotio’s content is [GPL-3.0](LICENSE). The Pullfrog and keepalive workflows are [AGPL-3.0-or-later](https://github.com/edbfi/edbfi-ci/blob/main/LICENSE).

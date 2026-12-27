<p align="center">
  <img src="docs/img/edbfi.svg" alt="website logo" width="160" height="160">
</p>
<h1 align="center">website</h1>
<p align="center"><strong>Documentation for edbfi Docker images.</strong></p>
<p align="center">
  <a href="https://github.com/edbfi/website/blob/master/LICENSE"><img src="https://img.shields.io/badge/Upstream_license-GPL--3.0-blue?style=flat" alt="Upstream license: GPL-3.0"></a>
  <a href="https://github.com/zensical/zensical"><img src="https://img.shields.io/badge/Zensical-526CFE?style=flat" alt="Zensical"></a>
  <a href="https://github.com/python/cpython" title="CPython implementation source"><img src="https://img.shields.io/badge/Python-3776AB?style=flat&amp;logo=python&amp;logoColor=white" alt="Python"></a>
  <a href="https://github.com/edbfi/website/actions/workflows/deploy-pages.yml?query=branch%3Amaster"><img src="https://img.shields.io/github/actions/workflow/status/edbfi/website/deploy-pages.yml?branch=master&amp;event=push&amp;label=CI&amp;style=flat" alt="CI"></a>
</p>

The source of https://web.edb.fi: a generated mirror of [hotio/website](https://github.com/hotio/website). Do not edit it by hand or through pull requests.

[edbfi-ci](https://github.com/edbfi/edbfi-ci/tree/main/hotio) rebuilds `master` as one commit on Hotio’s head. Edit the [site overlay](https://github.com/edbfi/edbfi-ci/tree/main/hotio/website/overlay) there. Each container page defines a listed image. The generator preserves the tag data and tables that the image workflows update here.

Hotio’s Pages workflow builds the site with Zensical on pushes to `master`. The mirror also carries the shared Pullfrog workflow.

Hotio's content is GPL-3.0 ([LICENSE](LICENSE)). Original overlay code is licensed under [AGPL-3.0-or-later](https://github.com/edbfi/edbfi-ci/blob/main/LICENSE). Upstream-derived content and third-party artwork retain their existing licences and attribution.

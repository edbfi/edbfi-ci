---
hide:
  - toc
title: edbfi/gossnab
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/gossnab-docker){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/gossnab-docker){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Source Code](https://github.com/edbfi/gossnab){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/gossnab.svg" alt="logo"></div>

!!! question "What is this?"

    Gossnab adds newly released models to the catalogs that CLIProxyAPI reads.

!!! note "Branches and Tags"

    Use `:release` for stable releases or `:nightly` for builds from `main`.

<div id="tags-table">
  <table>
    <thead>
      <tr>
        <th>Tags <span class="twemoji" title="Click Tag to Copy"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M11 9h2V7h-2m1 13c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8m0-18A10 10 0 0 0 2 12a10 10 0 0 0 10 10 10 10 0 0 0 10-10A10 10 0 0 0 12 2m-1 15h2v-6h-2z"></path></svg></span></th>
        <th>Description</th>
        <th>Commit</th>
        <th>Last Updated</th>
      </tr>
    </thead>
    <tbody id="tags-table-body">
    </tbody>
  </table>
</div>

## Starting the container

The catalogs have no authentication. These examples bind port 8318 to the host's loopback interface. If CLIProxyAPI runs in Docker, join both containers to the same user-defined network with `--network` or Compose `networks`. For separate Compose projects, declare the shared network as external. Omit the port mapping and use `gossnab` in place of `127.0.0.1` in both catalog URLs.

=== "cli"

    ```shell linenums="1"
    docker run -d --name gossnab \
        --stop-timeout 20 \
        -e PUID=1000 -e PGID=1000 -e TZ=Etc/UTC \
        -p 127.0.0.1:8318:8318 \
        -v gossnab-config:/config \
        ghcr.io/edbfi/gossnab-docker:release
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      gossnab:
        image: ghcr.io/edbfi/gossnab-docker:release
        stop_grace_period: 20s
        environment:
          - PUID=1000
          - PGID=1000
          - TZ=Etc/UTC
        ports:
          - "127.0.0.1:8318:8318"
        volumes:
          - gossnab-config:/config
    volumes:
      gossnab-config:
    ```

Point CLIProxyAPI at the two catalogs in its configuration.

```yaml
models:
  catalog: http://127.0.0.1:8318/models.json
  codex-catalog: http://127.0.0.1:8318/codex_client_models.json
```

Open [the status page](http://127.0.0.1:8318/status) to see what Gossnab added. See [Gossnab configuration](https://github.com/edbfi/gossnab#readme) for optional account-specific catalogs.

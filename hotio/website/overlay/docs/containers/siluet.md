---
hide:
  - toc
title: edbfi/siluet
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/siluet-docker){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/siluet-docker){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Source Code](https://github.com/edbfi/siluet){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/siluet.svg" alt="logo"></div>

!!! question "What is this?"

    Siluet is a local studio for generating images and videos with models from your providers.

!!! note "Branches and Tags"

    Use `:nightly` for builds from `main`. The `:release` and `:latest` tags are reserved for stable releases.

    Preview tags use `:pr-N`, where N is the pull request number. Only open pull requests from owners, members or collaborators targeting `main` from a branch in `edbfi/siluet` qualify. Forks, bots and Dependabot or Renovate branches are excluded. Use a separate data directory for previews.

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

!!! note "Private data"

    Mount a dedicated private directory at `/config`. Set `PUID` and `PGID` to its non-root owner's user and group IDs. Keep `UMASK=077`. Siluet stores its data in `/config/data` (`SILUET_DATA_DIR=/config/data`). Stop Siluet and back up the entire directory before upgrading. A new build may refuse data from an older one. A restored backup can send, and charge for, a job that was still unsent.

## Starting the container

Use host networking on Linux only. Open [http://127.0.0.1:3000](http://127.0.0.1:3000) on the host. Siluet listens on loopback. To change the port, set `SILUET_SERVER_PORT` and use the same port in the URL.

On first start, follow the setup URL in the container logs and enter the claim token. Write down your recovery key: without it or your password, nobody can open your studio. Keep the logs private. Allow four minutes for shutdown so Siluet can finish pending submissions.

=== "cli"

    ```shell linenums="1"
    docker run --rm \
        --name siluet \
        --network host \
        --stop-timeout 240 \
        -e PUID=1000 \
        -e PGID=1000 \
        -e UMASK=077 \
        -e TZ="Etc/UTC" \
        -e SILUET_SERVER_PORT=3000 \
        -v /srv/siluet:/config \
        ghcr.io/edbfi/siluet-docker:nightly
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      siluet:
        container_name: siluet
        image: ghcr.io/edbfi/siluet-docker:nightly
        network_mode: host
        stop_grace_period: 4m
        environment:
          - PUID=1000
          - PGID=1000
          - UMASK=077
          - TZ=Etc/UTC
          - SILUET_SERVER_PORT=3000
        volumes:
          - /srv/siluet:/config
    ```

??? question "Lost your authenticator and its backup codes?"

    This turns off two-step sign-in. It asks for your password or recovery key. Run it while Siluet is running, with the same user and folder as in the command that starts it:

    ```shell
    image=$(docker inspect -f '{{.Image}}' siluet)
    docker stop siluet
    docker run --rm -it --network none \
        --user 1000:1000 \
        -v /srv/siluet:/config \
        --entrypoint bun -w /app \
        "$image" scripts/owner-recover.ts
    ```

    Then start Siluet again.

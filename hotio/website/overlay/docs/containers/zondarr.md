---
hide:
  - toc
title: edbfi/zondarr
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/zondarr-docker){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/zondarr-docker){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Source Code](https://github.com/edbfi/zondarr){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/zondarr.svg" alt="logo"></div>

!!! question "What is this?"

    Zondarr manages invitations and users for Plex and Jellyfin. The image runs its Python backend and Bun frontend together under s6.

!!! note "Branches and Tags"

    Use `:nightly`. It holds the [previous version](https://github.com/edbfi/zondarr/tree/legacy-old/v1) from October 2026. Zondarr is being rewritten, and `:nightly` may later become the rewrite. To stay on the previous version, use `:nightly-024d927`. There is no `:release` or `:latest` image yet.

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
<tr><td><div id="tag3002" onclick="CopyToClipboard('tag3002');return false;" class="tag-decoration">nightly</div></td><td>Nightly builds</td><td><a href="https://github.com/edbfi/zondarr-docker/commits/nightly" target="_blank">View commits</a></td><td><a href="https://github.com/edbfi/zondarr-docker/actions" target="_blank">View builds</a></td></tr>
    </tbody>
  </table>
</div>

!!! note "Persistent configuration"

    Stop the container and back up the whole `/config` volume before you pull a new image. Never lose the key in `/config/data/.secret_key`, or your own `SECRET_KEY` if you set one. Without it, Zondarr can't read its stored server tokens and two-factor secrets. Keep backups private.

## Starting the container

=== "cli"

    ```shell linenums="1"
    docker run --rm \
        --name zondarr \
        -p 127.0.0.1:3000:3000 \
        -e PUID=1000 \
        -e PGID=1000 \
        -e UMASK=002 \
        -e TZ="Etc/UTC" \
        -e ORIGIN="http://localhost:3000" \
        -v /<host_folder_config>:/config \
        ghcr.io/edbfi/zondarr-docker:nightly
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      zondarr:
        container_name: zondarr
        image: ghcr.io/edbfi/zondarr-docker:nightly
        ports:
          - "127.0.0.1:3000:3000"
        environment:
          - PUID=1000
          - PGID=1000
          - UMASK=002
          - TZ=Etc/UTC
          - ORIGIN=http://localhost:3000
        volumes:
          - /<host_folder_config>:/config
    ```

## First-run setup

Look for `/setup?token=…` in the container logs. Open that path on `http://localhost:3000`, create the administrator, then connect Plex or Jellyfin. Keep the logs private until then: anyone with the token can claim Zondarr.

`ORIGIN` must be the exact address in your browser. Otherwise sign-in and setup fail with a 403. Leave out any path, or the page won't load at all. To allow other devices, publish `3000:3000` and use your server's address, such as `http://192.168.1.10:3000`. Behind an HTTPS reverse proxy, use the public address.

--8<-- "includes/wireguard.md"

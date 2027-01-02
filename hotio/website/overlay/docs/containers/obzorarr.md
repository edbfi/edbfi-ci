---
hide:
  - toc
title: edbfi/obzorarr
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/obzorarr-docker){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/obzorarr-docker){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Source Code](https://github.com/edbfi/obzorarr){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/obzorarr.svg" alt="logo"></div>

!!! question "What is this?"

    Obzorarr is a "Plex Wrapped" application that syncs viewing history from your Plex Media Server and generates yearly statistics with an animated slideshow presentation - similar to Spotify Wrapped. It doesn't require Tautulli; it only relies on the Plex API.

!!! note "Branches and Tags"

    Use `:release` (also `:latest`). It has the old version, 0.1.11, and moves to the [rewrite](https://github.com/edbfi/obzorarr#readme) once that is released. To stay on the old version, use `:release-v0.1`.

    Don't use `:nightly`. It is an unreleased build of the old version from October 2026. No image has the rewrite yet.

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
<tr><td><div id="tag3002" onclick="CopyToClipboard('tag3002');return false;" class="tag-decoration">nightly</div></td><td>Nightly builds</td><td><a href="https://github.com/edbfi/obzorarr-docker/commits/nightly" target="_blank">View commits</a></td><td><a href="https://github.com/edbfi/obzorarr-docker/actions" target="_blank">View builds</a></td></tr>
    </tbody>
  </table>
</div>

!!! note "Persistent configuration"

    Keep your `/config` volume when replacing the container. Back it up before upgrading, and keep the copy private: it holds Plex tokens in plain text.

## Starting the container

=== "cli"

    ```shell linenums="1"
    docker run --rm \
        --name obzorarr \
        -p 127.0.0.1:3000:3000 \
        -e PUID=1000 \
        -e PGID=1000 \
        -e UMASK=002 \
        -e TZ="Etc/UTC" \
        -e ORIGIN="http://localhost:3000" \
        -v /<host_folder_config>:/config \
        ghcr.io/edbfi/obzorarr-docker:release
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      obzorarr:
        container_name: obzorarr
        image: ghcr.io/edbfi/obzorarr-docker:release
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

Open [http://localhost:3000](http://localhost:3000), sign in as the owner of the Plex server and follow the setup. If Docker runs on another machine, first run `ssh -L 3000:localhost:3000 user@host` on yours.

**Finish the setup before others can reach the port.** Until then, anyone with a Plex server of their own can sign in and take over Obzorarr.

Anyone who can reach Obzorarr can also see the recaps without signing in. To limit them to server members, change both settings under **Privacy → Sharing Access** in the admin settings. Private links that already exist keep working for anyone who has them.

Then, to allow other devices, publish `3000:3000` and set `ORIGIN` to the address people open, without a path or a slash at the end, such as `http://192.168.1.10:3000`. If it doesn't match, saving fails with "origin mismatch". For reverse proxies, see the [image's README](https://github.com/edbfi/obzorarr-docker#configuration).

--8<-- "includes/wireguard.md"

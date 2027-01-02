---
hide:
  - toc
title: edbfi/qflood
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/qflood){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/qflood){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Upstream Project](https://github.com/jesec/flood){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/qflood.svg" alt="logo"></div>

!!! question "What is this?"

    [Hotio's rflood image](https://hotio.dev/containers/rflood) with qBittorrent in place of rTorrent, keeping [Flood](https://github.com/jesec/flood) as the web interface. It uses libtorrent 2.0. Set `LIBTORRENT=v1` to use libtorrent 1.2.

!!! note "Branches and Tags"

    Use `:release` for stable releases or `:nightly` for Flood's latest [rolling build](https://github.com/jesec/flood/actions/workflows/publish-rolling.yml).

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
<tr><td><div class="tag-decoration-latest">latest</div><div id="tag6001" onclick="CopyToClipboard('tag6001');return false;" class="tag-decoration">release</div></td><td>Releases</td><td><a href="https://github.com/edbfi/qflood/commits/release" target="_blank">View commits</a></td><td><a href="https://github.com/edbfi/qflood/actions" target="_blank">View builds</a></td></tr>
<tr><td><div id="tag6002" onclick="CopyToClipboard('tag6002');return false;" class="tag-decoration">nightly</div></td><td>Nightly builds</td><td><a href="https://github.com/edbfi/qflood/commits/nightly" target="_blank">View commits</a></td><td><a href="https://github.com/edbfi/qflood/actions" target="_blank">View builds</a></td></tr>
    </tbody>
  </table>
</div>

## Starting the container

=== "cli"

    ```shell linenums="1"
    docker run --rm \
        --name qflood \
        -p 8080:8080 \
        -p 3000:3000 \
        -e PUID=1000 \
        -e PGID=1000 \
        -e UMASK=002 \
        -e TZ="Etc/UTC" \
        -e LIBTORRENT="v2" \
        -e FLOOD_AUTH="true" \
        -e FLOOD_ARGS="" \
        -v /<host_folder_config>:/config \
        -v /<host_folder_data>:/data \
        ghcr.io/edbfi/qflood
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      qflood:
        container_name: qflood
        image: ghcr.io/edbfi/qflood
        ports:
          - "8080:8080"
          - "3000:3000"
        environment:
          - PUID=1000
          - PGID=1000
          - UMASK=002
          - TZ=Etc/UTC
          - LIBTORRENT=v2
          - FLOOD_AUTH=true
          - FLOOD_ARGS
        volumes:
          - /<host_folder_config>:/config
          - /<host_folder_data>:/data
    ```

## Connecting Flood to qBittorrent

1. Open qBittorrent on port 8080 and log in as `admin` with the temporary password from the container logs.
2. Under **Tools → Options**, set your own password in **WebUI** and the default save path to `/data` in **Downloads**. Otherwise the password changes at every start and downloads land in `/config`.
3. Open Flood on port 3000 and create an account right away, because the first visitor can claim it. Choose **qBittorrent** as the client, with the URL `http://127.0.0.1:8080` and your qBittorrent login.

Without `FLOOD_AUTH=true`, Flood has no login, and anyone who can reach port 3000 has full control. That mode also needs qBittorrent to skip authentication for localhost.

## Changing the WebUI port

`WEBUI_PORTS` is `8080/tcp,3000/tcp` by default: first qBittorrent, then Flood. Use the same port inside and outside the container. For qBittorrent on port 9090, set `WEBUI_PORTS=9090/tcp,3000/tcp`, publish `9090:9090` and use the new port in Flood's connection too. If you only change the host port, qBittorrent answers `401 Unauthorized`.

--8<-- "includes/wireguard.md"

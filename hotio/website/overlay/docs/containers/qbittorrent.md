---
hide:
  - toc
title: edbfi/qbittorrent
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/qbittorrent){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/qbittorrent){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Upstream Project](https://github.com/qbittorrent/qbittorrent){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/qbittorrent.svg" alt="logo"></div>

!!! question "What is this?"

    [Hotio's qBittorrent image](https://hotio.dev/containers/qbittorrent) with the [VueTorrent](https://github.com/VueTorrent/VueTorrent) web interface included, and libtorrent 2.0 instead of 2.1. Set `LIBTORRENT=v1` to use libtorrent 1.2.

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
<tr><td><div class="tag-decoration-latest">latest</div><div id="tag5001" onclick="CopyToClipboard('tag5001');return false;" class="tag-decoration">release</div></td><td>Releases</td><td><a href="https://github.com/edbfi/qbittorrent/commits/release" target="_blank">View commits</a></td><td><a href="https://github.com/edbfi/qbittorrent/actions" target="_blank">View builds</a></td></tr>
    </tbody>
  </table>
</div>

## Starting the container

=== "cli"

    ```shell linenums="1"
    docker run --rm \
        --name qbittorrent \
        -p 8080:8080 \
        -e PUID=1000 \
        -e PGID=1000 \
        -e UMASK=002 \
        -e TZ="Etc/UTC" \
        -e WEBUI_PORTS="8080/tcp" \
        -e LIBTORRENT="v2" \
        -v /<host_folder_config>:/config \
        -v /<host_folder_data>:/data \
        ghcr.io/edbfi/qbittorrent
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      qbittorrent:
        container_name: qbittorrent
        image: ghcr.io/edbfi/qbittorrent
        ports:
          - "8080:8080"
        environment:
          - PUID=1000
          - PGID=1000
          - UMASK=002
          - TZ=Etc/UTC
          - WEBUI_PORTS=8080/tcp
          - LIBTORRENT=v2
        volumes:
          - /<host_folder_config>:/config
          - /<host_folder_data>:/data
    ```

## First login

Log in as `admin` with the temporary password from the container logs. Then, under **Tools → Options**:

- **Downloads:** set the default save path to `/data`. Otherwise downloads land in `/config`.
- **WebUI:** set your own password, or it changes at every start. For VueTorrent, tick **Use alternative WebUI** and enter `/app/vuetorrent` as the files location.

## Changing the WebUI port

Use the same port inside and outside the container. For port 9090, set `WEBUI_PORTS=9090/tcp` and publish `9090:9090`. If you only change the host port, qBittorrent answers `401 Unauthorized`.

--8<-- "includes/wireguard.md"

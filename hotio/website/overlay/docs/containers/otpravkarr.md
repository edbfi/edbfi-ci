---
hide:
  - toc
title: edbfi/otpravkarr
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/otpravkarr-docker){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/otpravkarr-docker){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Source Code](https://github.com/edbfi/otpravkarr){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/otpravkarr.svg" alt="logo"></div>

!!! question "What is this?"

    Otpravkarr provisions Plex users into Dispatcharr and provides each user with their own IPTV credentials and playlist access.

!!! note "Branches and Tags"

    Use `:nightly-2989633`. It holds the [previous version](https://github.com/edbfi/otpravkarr/tree/legacy-old/v1), built on 12 October 2026. Otpravkarr is being rewritten, and `:nightly` may later become the rewrite. There is no `:release` or `:latest` image yet.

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
<tr><td><div id="tag3002" onclick="CopyToClipboard('tag3002');return false;" class="tag-decoration">nightly</div></td><td>Nightly builds</td><td><a href="https://github.com/edbfi/otpravkarr-docker/commits/nightly" target="_blank">View commits</a></td><td><a href="https://github.com/edbfi/otpravkarr-docker/actions" target="_blank">View builds</a></td></tr>
    </tbody>
  </table>
</div>

!!! note "Persistent configuration"

    Keep your `/config` volume and the same `OTPRAVKARR_SECRET` when replacing the container. Without that secret, the stored Plex and Dispatcharr credentials and your users' IPTV passwords can't be read. Back up both, and keep the secret apart from the other copy.

## Starting the container

First create the secret, once, and keep the file out of version control. This command never overwrites an existing file:

```shell
(umask 077; set -C; echo "OTPRAVKARR_SECRET=$(openssl rand -base64 48)" > otpravkarr.env)
```

=== "cli"

    ```shell linenums="1"
    docker run --rm \
        --name otpravkarr \
        -p 127.0.0.1:3000:3000 \
        -e PUID=1000 \
        -e PGID=1000 \
        -e UMASK=002 \
        -e TZ="Etc/UTC" \
        --env-file otpravkarr.env \
        -e ORIGIN="http://localhost:3000" \
        -v /<host_folder_config>:/config \
        ghcr.io/edbfi/otpravkarr-docker:nightly-2989633
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      otpravkarr:
        container_name: otpravkarr
        image: ghcr.io/edbfi/otpravkarr-docker:nightly-2989633
        env_file:
          - ./otpravkarr.env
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

1. Open [http://localhost:3000](http://localhost:3000). The first visit writes a setup token to the container logs. Keep them private until setup is done.
2. Enter the token within 15 minutes. If it expires, restart the container, open the page again and use the newest token.
3. Create the admin account, then connect Plex and Dispatcharr.

To allow other devices, publish `3000:3000` and set `ORIGIN` to the address people open, without a path, such as `http://192.168.1.10:3000`. With a wrong address, signing in and saving fail. For a reverse proxy, see the [image's README](https://github.com/edbfi/otpravkarr-docker#configuration).

--8<-- "includes/wireguard.md"

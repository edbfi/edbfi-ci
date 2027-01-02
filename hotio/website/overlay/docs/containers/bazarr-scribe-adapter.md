---
hide:
  - toc
title: edbfi/bazarr-scribe-adapter
---

[:octicons-mark-github-16: GitHub](https://github.com/edbfi/bazarr-scribe-adapter-docker){ class="header-links" target="_blank" rel="noopener" }
[:octicons-container-16: ghcr.io](https://github.com/users/edbfi/packages/container/package/bazarr-scribe-adapter-docker){ class="header-links" target="_blank" rel="noopener" }

[:octicons-link-16: Source Code](https://github.com/edbfi/bazarr-scribe-adapter){ class="header-links" target="_blank" rel="noopener" }

<div class="image-logo"><img src="/img/image-logos/bazarr-scribe-adapter.svg" alt="logo"></div>

!!! question "What is this?"

    Bazarr Scribe Adapter connects Bazarr's WhisperAI provider to ElevenLabs Scribe for subtitle transcription.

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

Join the same Docker network as Bazarr. Replace `media` with the name of that network. Save the ElevenLabs API key in a private file readable by the configured user and mount it read-only. Keep `/config` for the ledger, cache and saved responses.

=== "cli"

    ```shell linenums="1"
    docker run -d --name bazarr-scribe-adapter \
        --network media --stop-timeout 2100 \
        -e PUID=1000 -e PGID=1000 -e TZ=Etc/UTC \
        -v /<host_folder_config>:/config \
        -v /path/to/elevenlabs_key:/run/secrets/elevenlabs_key:ro \
        ghcr.io/edbfi/bazarr-scribe-adapter-docker:release
    ```

=== "compose"

    ```yaml linenums="1"
    services:
      bazarr-scribe-adapter:
        image: ghcr.io/edbfi/bazarr-scribe-adapter-docker:release
        stop_grace_period: 35m
        networks: [media]
        environment:
          - PUID=1000
          - PGID=1000
          - TZ=Etc/UTC
        volumes:
          - /<host_folder_config>:/config
          - /path/to/elevenlabs_key:/run/secrets/elevenlabs_key:ro
    networks:
      media:
        external: true
    ```

In Bazarr, add the **Whisper** provider, set **Whisper ASR Docker Endpoint** to `http://bazarr-scribe-adapter:9000` and turn on **Pass video filename to Whisper (for logging)**. Leave **Use Whisper as Fallback for Automated Searches** off.

Nothing is transcribed until you [permit a file](https://github.com/edbfi/bazarr-scribe-adapter/blob/main/docs/setup.md#permits) or set up [automation](https://github.com/edbfi/bazarr-scribe-adapter/blob/main/docs/setup.md#automation) with a budget. That guide's commands are for Compose. With `docker run`, use `docker exec -it` instead of `docker compose exec`. Transcription uses ElevenLabs credits, and the audio leaves your server.

# README guide

For every edbfi repo. A README tells a user what to know or do, not how the code works. Say it once, briefly, and delete the rest.

Examples: [EasyHDR](https://github.com/edbfi/EasyHDR) (app), [mover-status](https://github.com/edbfi/mover-status) (script).

## Order

Leave out what the repo doesn't need, and name sections to suit it. Aim for 60–80 lines for an app, 30–40 for a Docker image.

1. **Header**, centred: logo (160 wide), name, one-line tagline, badges.
2. **What it does** and for whom, in two sentences at most.
3. **Status note**, only if it is unfinished.
4. **Preview:** one GIF or image, without a heading or caption. More go below it in a collapsed `<details>`, except one that shows a setup step, which goes with that step.
5. **Quick start:** the shortest path that works.
6. **How it works:** three sentences or one mermaid diagram, only if it helps a user.
7. **Configuration:** only what most users must set.
8. **License:** one line, plus required third-party notices.

No table of contents, emoji headings or tech stack table. Details some users still need go on one short page, `docs/setup.md`, or for Docker images on their website page. Each section there answers one question and starts with what to do. Keep warnings about safety and credentials.

## Badges

One centred paragraph, `style=flat`, each badge linked. Two lines, split by `<br>`:

- CI, then at most four technologies in brand colours: runtime, language, framework. For Docker images: CI, Docker, then the app.
- License, then the release if there is a current one, both blue. Never set a colour on CI.

## Previews

- Show real behaviour with made-up or anonymised data, from a throwaway local instance. A terminal window works for command-line tools.
- No personal data: names, hosts, addresses, paths, tokens or library contents. Look at the finished file, and at frames across a GIF.
- Keep files in the repo, each under 500 KB, with alt text.

---
status: current
last_reviewed: 2026-12-07
---

# The explainer film: proof-gated, rebuilt daily

The film (Dutch, with a synthetic voice) says only what is proven on the day it is
built. Every sentence belongs to a claim in
[`docs/reference/film-claims.yml`](../reference/film-claims.yml), and every claim has a
check. A claim whose check fails today is left out of the film, and so is the picture
that goes with it. Every number in a sentence comes from a check's output. None is typed
into the file.

## Build it

```sh
WORDSWORTH_TEST_DATABASE_URL=postgresql+psycopg://wordsworth:wordsworth@127.0.0.1/wordsworth_test \
  tools/film/build.sh <outdir>
```

What it does:

1. It runs every check and writes the resolved claims: the shown claims with their
   filled sentences, and the dropped claims with the reason.
2. If the live installation cannot be asked at all (ssh cannot connect, for example
   because the jump host is down, or the probe hangs), it prints `unreachable` and
   stops without changing anything: a claim that could not be checked today is not
   disproved, so the last film stays. A probe that runs and breaks is different: its
   claims drop, so the bug shows.
3. It compares the result with `<outdir>/claims.json` from the last build. If the film
   would say the same thing, it prints `unchanged` and stops. A drop reason worded
   differently does not count as a change.
4. Otherwise it narrates, renders and assembles the film. It prints the path of the
   mp4, and only then writes `claims.json`, so a build that failed is tried again on
   the next run.

What lands in `<outdir>`:

- `wordsworth-uitleg.mp4`: 1080p H.264 and AAC, loudness −16 LUFS.
- `wordsworth-uitleg.srt`.
- `voice-over.md` and `storyboard.md`.
- The intermediates: `html/`, `audio/`, `mp4/`, `voice.wav`, `timing.json`.

To rebuild after changing a scene's look but not its claims, delete
`<outdir>/claims.json`.

Run the checks on their own with
`uv run python tools/film/claims.py /tmp/claims.json`. It prints `shown` or `DROPPED`
for every claim, with the reason.

## What the checks need

Each kind of check needs something different. If what it needs is missing, its claims
drop.

- **pytest** checks need the integration tests to *pass*. A skipped test counts as not
  proven. A parametrized test can be named without its `[case]`: it then counts as
  passed only when every case passed. So the test database has to be there (`WORDSWORTH_TEST_DATABASE_URL`), along
  with OpenSearch.
- **facts** checks need the live probe. It is
  [`tools/film/live_facts.py`](../../tools/film/live_facts.py), piped into the API pod
  (`ssh jumpy kubectl … exec -i deploy/wordsworth-api -- python -`). It prints counts
  and yes/no flags only. If the probe runs and fails, every facts claim drops; if ssh
  cannot reach the installation, the build keeps the last film (step 2).
- **cmd** checks run from the repo root:
  - `licence_check.py` compares GitHub's licence, `LICENSE` and the SPDX headers.
  - `pilot_facts.py` reads the numbers from the pilot report.
  - `curl` fetches the public demo and the contact page.
  - `check_key_backups.sh` reads when the two nightly key backups last succeeded.
  - `check_sealed_originals.sh` checks in production that `document_keys` has a row,
    that the newest sealed original starts with the `WWENC` header (5 bytes read), and
    that `/health` answers. It prints counts and yes/no only.
  - `check_api_console.sh api|console` asks the installation from two sides. From
    outside, without a key: `/health` answers, the API refuses (401) and a browser is
    sent to the sign-in page, also on a console page. Inside the api pod, as a
    configured caller: `/search` and `/hybrid` return hits over the pilot dossier (the
    API); or the login form answers and sets its cookie, a browser without it is sent
    to the form, and the document list, a document page with its tokens marked and
    the search page answer (the console). It prints status codes and counts only,
    never a key, a cookie or text.

The build tools come from `uv run --with` with pinned versions: piper-tts, Playwright
and imageio-ffmpeg. Set `FILM_CHROME` to use a Chromium other than the one Playwright
installed.

## The voice

The voice is Piper `nl_NL-alex-medium` (dataset licence CC0), offline. It is not in
git. [`narration.py`](../../tools/film/narration.py) downloads it once into
`${XDG_CACHE_HOME:-~/.cache}/wordsworth-film/voice/` and refuses any file whose sha256
differs from the pinned one. `SPOKEN` in that file maps what the screen shows to what
the voice says, for example `pdf` → "pee dee ef".

## Add or change a claim

1. In `film-claims.yml`, give the claim an `id`, a `scene`, the `sentences`, and at
   least one check: `facts`, `pytest`, `cmd` or `requires`. A number in a sentence is
   `{name}`, and the name must come from the check's output: a probe key, or a
   `key=value` line from the command. If the value is missing, the claim drops; nothing
   is guessed.
2. If the claim needs a picture, add a fragment to its scene in
   [`scenes.py`](../../tools/film/scenes.py), tagged with the claim. Elements with
   `data-at="<id>"` fade in when the claim is spoken (offset by `data-dt` seconds).
   Elements with `data-swap` switch state instead, for example from value to code.
3. A new number from the live system goes into `live_facts.py`. It must be a count,
   never a value.
4. `uv run pytest tests/test_film_claims.py` checks that every claim has a check and a
   known scene.

Never add a claim for something that is still being built. It goes in once a check
proves it.

## How it renders

The animated scenes render in virtual time. Each frame, the page is set to time *t*
(`window.__at`) and a screenshot is taken, so picture and voice stay in sync on any
machine. The demo scene runs on the live public demo, which uses made-up data, in real
time: every screenshot keeps its measured timestamp, and the video gives each frame its
real duration. The real length of each voice clip sets the caption times, the animation
times and the scene lengths.

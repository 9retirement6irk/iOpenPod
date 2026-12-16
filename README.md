# iOpenPod, Connected Sources edition

**Your servers. Your iPod. One Sync.**

[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg?style=plastic)](LICENSE)
[![Platform: Win | Mac | Linux](https://img.shields.io/badge/Platform-Win%20%7C%20Mac%20%7C%20Linux-2ea44f.svg?style=plastic)](#install)
[![Download latest](https://img.shields.io/badge/GitHub-Download%20latest-0a6fdb?style=plastic)](https://github.com/9retirement6irk/iOpenPod/releases/latest)
[![Upstream: iOpenPod](https://img.shields.io/badge/Upstream-TheRealSavi%2FiOpenPod-6e5494?style=plastic)](https://github.com/TheRealSavi/iOpenPod)

This is a fork of [iOpenPod](https://github.com/TheRealSavi/iOpenPod), the free,
open-source iPod manager for **Windows, macOS and Linux**. It keeps everything
iOpenPod does and adds **Connected Sources**: your Plex music and video, Grimmory
and BookOrbit audiobooks, Immich photos, Memos notes, calendars and contacts all go onto your iPod
in one **Sync with Host**, with nothing exported by hand.

![Sync with Host's media list with Plex albums beside the computer's music, and the CONNECTED section for Immich, Notes, Calendars and Contacts](docs/screenshots/fork/sync-plex-music.webp)

* [What this fork adds](#what-this-fork-adds)
* [One Sync for everything](#one-sync-for-everything)
* [Plex: music, playlists, movies and TV](#plex-music-playlists-movies-and-tv)
* [Grimmory: audiobooks and listening progress](#grimmory-audiobooks-and-listening-progress)
* [BookOrbit: audiobooks and listening progress](#bookorbit-audiobooks-and-listening-progress)
* [PinePods: podcasts and listening progress](#pinepods-podcasts-and-listening-progress)
* [Immich: photos](#immich-photos)
* [Notes, calendars and contacts](#notes-calendars-and-contacts)
* [Downloads and the media cache](#downloads-and-the-media-cache)
* [Syncing from more than one computer](#syncing-from-more-than-one-computer)
* [Privacy and safety](#privacy-and-safety)
* [Install](#install)
* [Everything else iOpenPod does](#everything-else-iopenpod-does)
* [Develop](#develop)
* [License and credits](#license-and-credits)

## What this fork adds

| Source | What reaches your iPod | Set up on |
| ------ | ---------------------- | --------- |
| [Plex](https://www.plex.tv/) | Music, playlists, movies, TV shows and music videos; plays and star ratings go back to Plex | Connected → Plex |
| [Grimmory](https://github.com/grimmory-tools/grimmory) | Audiobooks, with listening progress kept in step both ways | Connected → Grimmory |
| [BookOrbit](https://github.com/bookorbit/bookorbit) | Audiobooks, with listening progress kept in step both ways | Connected → BookOrbit |
| [PinePods](https://github.com/madeofpendletonwool/PinePods) | Your podcasts and YouTube channels, served by PinePods, with listening progress kept in step both ways | Connected → PinePods |
| [Immich](https://immich.app/) | Photos from Favorites, albums, people or single photos | Connected → Immich |
| [Memos](https://usememos.com/) | Notes from the tags you choose, in Extras → Notes | Connected → Notes |
| Calendars | `.ics` files and subscription links, in Extras → Calendars | Connected → Calendars |
| Contacts | vCard (`.vcf`) files, in Extras → Contacts | Connected → Contacts |

Each source is optional. Set up the ones you use; the rest stay out of the way.

## One Sync for everything

Set each source up once on its page under **Connected** in the sidebar. From then
on, **Sync with Host** is the only button you need: it lists your Plex and
Grimmory media beside your computer's music, and its **CONNECTED** section chooses
photos, notes, calendars and contacts. Everything goes through the usual Sync
Review, so nothing changes on the iPod until you say so.

* **Music, video and audiobooks** from Plex and Grimmory appear on Sync's Albums,
  Tracks, Movies, TV Shows, Music Videos and Audiobooks pages. Tick what you want;
  each item downloads only when Sync copies it.
* **Playlists:** tick a Playlist in the sidebar to put it and all its songs on the
  iPod, or tick **All Playlists** to take every one. Playlists you've synced
  before stay ticked; unticking one never removes songs already on the iPod.
  Before Review, a **Playlists** step lists each chosen Playlist with what will
  change on the iPod, and lets you skip one or match it to a different iPod
  Playlist.
* **Photos:** tick Immich Favorites, albums or people. **Update photos** downloads
  them and rescans, keeping every other tick you've made, and their photos are
  ticked for you.
* **Notes:** tick Memos tags, and open a tag to leave out single memos.
* **Calendars and contacts:** tick each calendar, or each contact file or person.

Notes, calendars and contacts are written to the iPod at the end of the Sync,
replacing only what iOpenPod put there before. Notes you wrote yourself stay put.

| Photos from Immich | Notes from Memos |
| ------------------ | ---------------- |
| ![Sync's Immich checklist with Favorites, albums and people, and the Update photos button](docs/screenshots/fork/sync-connected-immich.webp) | ![Sync's Notes checklist with Memos tags and the memos under each one](docs/screenshots/fork/sync-connected-notes.webp) |

![Sync's Contacts checklist with two uploaded vCard files and the people in each](docs/screenshots/fork/sync-connected-contacts.webp)

## Plex: music, playlists, movies and TV

Sign in with your Plex account and choose a server. Then, for each Plex library,
choose what it's for:

* **Music libraries:** *Music* or *Don't use*. Leave out an audiobook library if
  Grimmory provides your audiobooks.
* **Movie libraries:** *Movies*, *Music videos* or *Don't use*.
* **TV libraries:** *TV shows* or *Don't use*.

**Music videos from Plex's music video folders.** Plex can also keep music
videos with your artists and songs instead of in a library: beside the music, or
in the server's **Global music videos path** (Plex **Settings → Extras**). Tick
**Include music videos from Plex's music video folders** on the Plex page and
they're listed on Sync's Music Videos page too, for the music libraries in use.
Music, lyric and live music videos come along; interviews, concerts and other
extras don't.

Music libraries start in use; video libraries start unused because videos are
large. Songs keep their album's genre and year, and Plex playlists come along with
the songs you've chosen. TV episodes keep their show, season and episode number,
and movies and music videos get their posters. Videos are converted for the iPod
with your existing video settings, so long films take a while. They only appear
for iPods that play video.

**Plays and stars go back to Plex.** **Scrobble now** and every Sync send the
iPod's plays to Plex, where they show up in Play History as your iPod. Scrobble
now also gives Plex songs the iPod's star ratings. Turn this off in **Settings →
Sync → Scrobbling**. To bring Plex-only stars onto the iPod, use **Sync star
ratings now…** on the Plex page, which shows the changes for you to review first.

If your music share is mounted on your computer, add it under **Shared folders**
and iOpenPod copies files from it instead of downloading them through Plex.

| Plex page | TV shows in Sync |
| --------- | ---------------- |
| ![Plex page with a chosen use for each library: Music, Movies, TV shows or Don't use](docs/screenshots/fork/connected-plex.webp) | ![Sync's TV Shows page with Plex shows ready to tick](docs/screenshots/fork/sync-plex-tv.webp) |

## Grimmory: audiobooks and listening progress

Sign in with your Grimmory username and password, or with **Sign In with SSO**,
the way Grimmory's mobile apps do. For single sign-on, add
`iopenpod://oauth2-callback` once in Grimmory (**Settings → Authentication →
Mobile Redirect URIs**) and as an allowed redirect in your identity provider.

All your Grimmory audiobooks then appear on Sync's Audiobooks page, downloaded
only when Sync copies them. Downloaded books remember which Grimmory book they
came from, and **listening progress stays in step**: before each Sync, where you
stopped on the iPod goes to Grimmory. **Sync Progress Now** also works the other
way, so where you stopped in Grimmory becomes the iPod's bookmark. Whichever side
you listened on most recently wins.

Tested with Grimmory 3.5.

| Grimmory page | Audiobooks in Sync |
| ------------- | ------------------ |
| ![Grimmory page signed in, with SSO and listening progress options](docs/screenshots/fork/connected-grimmory.webp) | ![Sync's Audiobooks page with Grimmory books, one ticked](docs/screenshots/fork/sync-grimmory-audiobooks.webp) |

## BookOrbit: audiobooks and listening progress

In BookOrbit, create an API key (**Settings → API Keys**) with **write** access,
then enter your BookOrbit address and the key on **Connected → BookOrbit**. The key
is kept in your system keychain. A read-only key works for downloading, but
listening progress can't be sent with it.

All your BookOrbit audiobooks then appear on Sync's Audiobooks page, downloaded
only when Sync copies them. A book made of several files, or of MP3s, is converted
into **one M4B with chapters** (BookOrbit's own chapter list, or one per file), so
the iPod shows one book with one bookmark; books that are already a single M4B are
copied as they are. Converting needs FFmpeg and takes a few minutes per book. Turn
**Combine each audiobook into one M4B with chapters** off on the BookOrbit page to get one iPod
track per file instead. Listening progress works as it does for Grimmory: before each
Sync, where you stopped on the iPod goes to BookOrbit, and **Sync Progress Now**
also brings where you stopped in BookOrbit's web player or apps onto the iPod.
Whichever side you listened on most recently wins.

Built against BookOrbit's playback-state API as of November 2026 (its 3.x
releases); older servers without it aren't supported.

## PinePods: podcasts and listening progress

In PinePods, create an API key (**Settings → API Keys**), then enter your PinePods
address and the key on **Connected → PinePods**. The key is kept in your system
keychain.

**Add PinePods Podcasts to This iPod** subscribes the iPod to every PinePods
podcast and YouTube channel it doesn't have yet. From then on they're ordinary iPod
podcasts, with the episode count and clearing rules from the **Podcasts** page, and
PinePods serves the episodes during Sync: files it already has, and the rest fetched
through it from the publisher (with any login PinePods keeps for that feed). A
YouTube video PinePods hasn't fetched yet is fetched first; that needs downloads to
the PinePods server turned on, and a long video may arrive at a later Sync. Your API
key is never stored on the iPod.

Podcasts added by version 2.1.4-3 come from their publishers' feeds and stay that
way. To have PinePods serve one, remove it on the **Podcasts** page and add PinePods
podcasts again (its episodes download again).

Listening progress is matched episode by episode. Before each Sync, where you
stopped and what you finished on the iPod goes to PinePods. **Sync Progress Now**
also brings where you stopped in PinePods onto the iPod, and counts episodes you
finished there as heard, so Sync can clear them and won't download them again.
PinePods keeps whichever listen happened last.

## Immich: photos

Connect with your server address and an API key (Immich → **Account Settings → API
Keys**, with `album.read`, `asset.read`, `asset.view`, `person.read`, and
`asset.download` for full-size photos). Choose Favorites, albums and people in
Sync, or open one on the Immich page and tick single photos, with previews.

Photos are saved as JPEG at iPod size, or full size if you prefer. Videos are
skipped.

## Notes, calendars and contacts

These go into the iPod's **Extras** menu.

* **Notes from Memos** (Memos 26.10 and earlier). Connect with an access token
  (Memos → **Settings → My Account → Access Tokens**) and pick tags; `#work`
  includes nested tags like `#work/meetings`. Each memo becomes a note titled by
  its first line, right at the top of Notes. Long memos are split into parts,
  because the iPod shows 4 KB per note and up to 1,000 notes.
* **Calendars.** Add `.ics` files, or subscription links (`https://` or
  `webcal://`, such as Google Calendar's secret iCal address), which are
  downloaded fresh at each Sync. You can leave out events that ended long ago.
  The iPod's **Calendar** page also has **Subscribe to Link…**, which adds a link
  and puts its calendar on the iPod straight away.
* **Contacts.** Add `.vcf` files exported from your phone, Google Contacts, iCloud
  or Outlook. Each contact becomes its own card the iPod can read (up to 5,000),
  so one bad card can't hide the rest. Photos inside contacts are left out
  because the iPod can't show them.

## Downloads and the media cache

Plex, Grimmory and BookOrbit downloads are kept in `~/Music/iOpenPod Connected`, up to a size
limit you choose in **Settings → Sync** (20 GB to start). When the cache is full,
the downloads synced least recently are removed first. Turn **Keep downloads
between Syncs** off and each Sync removes its downloads when it finishes.

Syncing from more than one computer works: a Plex song or Grimmory book already on
the iPod is recognized on any computer, even one that hasn't downloaded it, so it
shows as ticked and isn't copied again.

Songs already on your iPod from before, for example FLAC files you added by
hand, are recognized as the same Plex songs when their title, artist, album,
track number and length agree, so they show as ticked and aren't copied again.
When a match isn't certain (two similar songs), the song is left alone.
When Sync uses only Plex and other connected sources, these songs aren't read
off the iPod to fingerprint them, so scanning a large iPod takes seconds rather
than hours. Add a local music folder to a Sync and fingerprinting comes back on.

![Settings → Sync with the Plex scrobbling switch and the media cache settings](docs/screenshots/fork/settings-sync.webp)

## Syncing from more than one computer

Turn on **Settings → Sync → Settings that travel with the iPod** and choose a PIN.
Your Connected Sources (with their sign-ins, calendar links and listening-progress
records) and your Last.fm and ListenBrainz accounts are then kept on the iPod,
encrypted with that PIN. On another computer, connect the iPod, choose **Enter
PIN…**, and that computer uses them too; from then on, changes on either computer
reach the other through the iPod.

Each computer keeps its own folder for Connected downloads, Plex path mappings,
cache size, and uploaded calendar and contact files. Podcast feed logins aren't
carried yet. A longer PIN is better: anyone holding the iPod can try PINs.

## Privacy and safety

* Sign-ins, API keys, access tokens and calendar links are kept in your system
  keychain (Windows Credential Manager, macOS Keychain or the Secret Service on
  Linux), never in iOpenPod's settings files. They're on the iPod only if you turn
  on settings that travel with it, and then only encrypted with your PIN.
* iOpenPod talks only to the servers you set up. Nothing goes anywhere else.
* Sync Review shows every change before it happens, and Extras are written with
  the same verified, recoverable writes as the rest of iOpenPod.

## Install

Download the latest build for your system from
[this fork's releases](https://github.com/9retirement6irk/iOpenPod/releases/latest):

| Platform | Download | Installation |
| -------- | -------- | ------------ |
| Windows x64 | Windows x86\_64 ZIP | Extract `iOpenPod.exe` and run it. |
| macOS, Apple Silicon | macOS arm64 DMG | Open the image and drag `iOpenPod.app` to Applications. |
| macOS, Intel | macOS x86\_64 DMG | Open the image and drag `iOpenPod.app` to Applications. |
| Linux x64 | Linux x86\_64 tar.gz | Extract the whole folder and run its top-level `iOpenPod` launcher. |

The macOS builds aren't notarized; approve the first launch in **System Settings →
Privacy & Security** (see upstream's
[Mac setup guide](https://iopenpod.com/install-help/#native-macos)). On Linux the
build needs glibc 2.39 or later.

**Media tools.** FFmpeg and FFprobe are needed for converting media, and
Chromaprint's `fpcalc` is optional for acoustic matching. **Settings → Media
Tools → Set Up Media Tools** can install them for you.

**Versions.** A release such as **v2.1.3-1** contains upstream iOpenPod 2.1.3
plus this fork's revision 1.

**Updates.** Builds of this fork check *this fork's* releases, never upstream's,
so an update can never replace them with a version without Connected Sources.
When a newer release is out, **Settings → About → Check for updates** links to its
download page. This fork isn't on the Microsoft Store or PyPI; those are
upstream's.

## Everything else iOpenPod does

Everything from upstream iOpenPod is here, and the fork keeps up with its
releases:

* Browse albums, artists, genres and tracks; edit metadata, artwork and ratings.
* Playlists, playlist folders and Smart Playlists.
* Automatic audio and video conversion for your iPod model.
* Photos, podcasts, Backup Snapshots, playback and Synesthesia visuals.
* Click wheel games without a virtual machine, and Phase Playlists from your music.
* Scrobbling to Last.fm and ListenBrainz, alongside Plex.

It works with **iPod classic, iPod mini, iPod nano and earlier full-size iPods**
that your computer can read and write. iPod shuffle, iPod touch and iPhone aren't
supported. See the [upstream README](https://github.com/TheRealSavi/iOpenPod#readme)
and [iopenpod.com](https://iopenpod.com) for guides on these features.

## Develop

Clone the repository and use the locked UV environment:

```shell
uv sync --locked
uv run python -m scripts.prepare_typing
uv run iopenpod
```

Before pushing, run the checks:

```shell
uv lock --check
uv run ruff format --check .
uv run ruff check .
uv run rumdl check .
uv run mypy
uv run pytest
```

Start with [AGENTS.md](AGENTS.md), [CONTEXT.md](CONTEXT.md) and
[GLOSSARY.md](GLOSSARY.md).
Agents and contributors working on the fork should also read
[docs/agents/fork-workflow.md](docs/agents/fork-workflow.md) and keep
[docs/agents/fork-status.md](docs/agents/fork-status.md) up to date. The fork's design is recorded in
[ADR-0900](docs/adr/0900-add-connected-sources-and-ipod-extras.md); fork decision
records are numbered from 0900 so upstream merges never collide.

The screenshots above are the real app rendered with fictional sample data and
servers. Recreate them with:

```shell
uv run python -m scripts.capture_fork_screenshots
```

**Releasing.** Releases are named after the upstream iOpenPod version they're
built on, plus this fork's revision: **v2.1.3-1** is upstream 2.1.3 with this
fork's first release on top, **v2.1.3-2** the next, and after merging upstream
2.1.4 the count starts again at **v2.1.4-1**. In `pyproject.toml` (and
`uv.lock`) that's written the Python way, `version = "2.1.3.post1"`. Raise it,
push to `main`, then run **Actions → Build and release** on `main` with
**Publish** ticked. The workflow creates the `v2.1.3-1` tag and the release
itself. Windows and macOS builds carry it as `2.1.3.1`.

## License and credits

Licensed under **GPL-3.0-or-later**, like upstream. See [LICENSE](LICENSE),
[COPYING.md](COPYING.md) and [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md).

iOpenPod is created by [John Gibbons](https://github.com/TheRealSavi) and its
contributors; consider [supporting upstream development](https://ko-fi.com/johngibbons).
Thanks to [Dylan Staley](https://github.com/dstaley/hashab) for the HASHAB
WebAssembly implementation, [dotm5](https://github.com/dotm5/Genius-Mix-Research)
for Genius research, and [Olsro](https://github.com/Olsro/ipodclickwheelgamespreservationproject)
for preserving iPod click wheel games.

Plex, Grimmory, BookOrbit, PinePods, Immich and Memos are independent projects; this fork isn't
affiliated with or endorsed by them. Independent software, not affiliated with or
endorsed by Apple Inc. iPod and iTunes are trademarks of Apple Inc.

# ADR-0908: PinePods Serves Podcast Media, YouTube Channels Included

- Status: Accepted
- Date: 2026-12-09
- Scope: this fork
- Builds on: ADR-0091 (podcast sync), ADR-0907 (PinePods subscriptions and progress)
- Supersedes: ADR-0907's "a source of subscriptions and listening progress, not of
  media", for shows added from now on

## Context

ADR-0907 subscribed the iPod to each PinePods podcast's publisher feed, so YouTube
channels, local media and feeds behind a login PinePods holds never reached the iPod.
PinePods can serve all of them:

- `GET /api/data/stream/{id}?api_key&user_id[&type=youtube]` serves what PinePods has
  stored: downloaded episodes, local media, and YouTube audio it fetched with yt-dlp.
  The key is accepted only in the query.
- `GET /api/episodes/{id}/download` (`Api-Key` header) fetches a regular episode from
  its publisher, with any login PinePods keeps for that feed.
- `POST /api/data/download_podcast` queues a download to the PinePods server; for a
  YouTube video that is how its audio is made.
- `podcast_episodes` lists a YouTube channel's videos like a podcast's episodes, with
  `is_youtube`. Video ids are counted apart from episode ids, so the two can collide.

PinePods' own RSS feed (`/api/feed/{user}`) also serves this, but only with the key in
its address, and podcast addresses are stored on the iPod.

## Decision

- **Served shows.** **Add PinePods Podcasts to This iPod** subscribes each show,
  YouTube channels included, at its PinePods address,
  `<server>/api/feed/<user>?podcast_id=<id>`, without the key. Each episode's
  enclosure is `<server>/api/data/stream/<id>?user_id=<user>[&type=youtube]` and its
  GUID `pinepods:episode:<id>` or `pinepods:youtube:<id>`. Neither carries the key.
- **A podcast service seam.** `PodcastAccess.services` holds media servers
  (`podcasts.services.PodcastService`). A feed refresh whose address a service owns
  goes to that service instead of RSS, and an episode download whose address it owns
  is opened by it. Everything else (slots, listened clearing, the Podcasts menu,
  podcast Tracks) is unchanged podcast sync. The PinePods service is registered by
  the main window and reads the key from the vault only when a request needs it.
- **Media.** The stream first; when PinePods hasn't stored a regular episode, its
  download endpoint. When it hasn't stored a YouTube video, iOpenPod asks PinePods to
  fetch it and checks every five seconds for up to twenty minutes, then leaves it for
  a later Sync. Requests carrying the key never follow redirects.
- **Existing publisher-feed subscriptions** from ADR-0907 stay as they are. Moving
  them would change every episode's identity and download them again; the user can
  remove one and add PinePods podcasts again to have it served.
- **Progress.** Served episodes match their PinePods episode by id. Marks and results
  are keyed by `pine_key`: the episode id, negated for a YouTube video.

## Consequences

- Sync needs PinePods reachable, connected with the same user, for served shows; a
  refresh otherwise fails with a message naming the server, and no episodes are
  removed for it.
- YouTube videos need downloads to the PinePods server turned on, and arrive at the
  iPod after PinePods has fetched them, which can take more than one Sync for long
  videos.
- `/api/episodes/{id}/download` buffers the episode in PinePods' memory before sending
  it; very long episodes depend on the server having room for that.
- Tested against fake servers written from PinePods' Rust API, not a running
  PinePods.

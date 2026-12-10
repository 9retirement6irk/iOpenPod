# ADR-0907: PinePods Podcast Subscriptions and Listening Progress

- Status: Accepted; media decision superseded by ADR-0908
- Date: 2026-12-08
- Scope: this fork
- Builds on: ADR-0037, ADR-0091 (podcast catalog and sync), ADR-0900

## Context

[PinePods](https://github.com/madeofpendletonwool/PinePods) is a self-hosted podcast
manager. Its REST API (`/api/data/...`, `Api-Key` header) lists a user's podcasts with
their RSS feeds and each episode's media URL, listening position and completed flag.
`POST /api/data/progress` is its endpoint for offline players: every update carries
the time its position was observed (`at`, relative to the request's `sent_at`), and
PinePods keeps whichever observation is newest, returning the stored state.

iOpenPod already manages iPod podcasts: subscriptions and listening history on the
iPod, episode slots, clearing of heard episodes, and correct podcast Tracks
(ADR-0037, ADR-0091).

## Decision

PinePods is a source of subscriptions and listening progress, not of media.

- **Sign-in.** A PinePods API key kept in the OS vault. `get_user` names the key's
  user.
- **Subscriptions.** **Add PinePods Podcasts to This iPod** lists PinePods' podcasts
  and subscribes the iPod to each feed it lacks, through the Podcast Controller's new
  `subscribe_feeds`: all feeds fetched, then one podcast-state write. Feeds are
  compared without their scheme, since feeds move between http and https. YouTube
  channels and feeds with credentials are skipped and reported. Episodes then reach
  the iPod through ordinary podcast sync, from the publisher's feed.
- **Matching.** An iPod episode matches a PinePods episode of the same feed by media
  URL (scheme ignored), then by title and day of publication (a day either side).
- **Progress.** A mark per episode records the iPod's bookmark, play count and last
  played time, and PinePods' position and completed flag, when they last agreed.
  - The iPod played the episode since its mark: its bookmark (or "finished", when
    the play count went up) is sent with its last-played time as `at`. PinePods
    keeps the newer; when its own was newer, that position comes back to the iPod.
  - Only PinePods changed: its position becomes the iPod bookmark, or the episode is
    marked played, as Library changes the user saves with Review Changes.
  - Finished in PinePods and not on the iPod: marked heard in iOpenPod's listening
    history unless the user set it, so podcast sync doesn't download it.
  - Before each Sync only the iPod's side is sent. Episodes PinePods changed get no
    mark then, so **Sync Progress Now** still brings them over.

## Consequences

- Episodes download from the publisher, not from PinePods, so PinePods-only shows
  (YouTube channels, local or custom feeds that need a login) don't reach the iPod
  through this.
- The iPod's last-played time stands in for when its position was observed. PinePods
  limits how old an observation can claim to be (90 days).
- Unsubscribing in PinePods doesn't remove the iPod subscription.
- Tested against a fake server written from PinePods' Rust API, not a running
  PinePods.

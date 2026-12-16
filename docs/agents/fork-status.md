# Fork Status

This is the shared hand-off between agents and people working on the fork. Read it
before you start. Update it in the same pull request as your work.
`fork-workflow.md` explains how to work on the fork.

## Current release

- **v2.1.4-6** (upstream 2.1.4, fork revision 6).
- The next release is `2.1.4.post7` / `v2.1.4-7`, unless upstream is merged first.
  After an upstream merge, the revision starts again at 1.
- The next fork ADR number is **0910**.

## What the fork has

| Area | Decision | Notes |
| --- | --- | --- |
| Connected sources and iPod Extras | ADR-0900 | Plex, Immich, Memos, calendars, contacts |
| Playlists in Select Media and Review | ADR-0901, ADR-0903 | |
| Connected-only Sync without fingerprints | ADR-0902 | |
| Lyrics in the iPod database | ADR-0904 | Optional |
| Calendar links | ADR-0905 | Links are secrets: stored in the keychain |
| BookOrbit audiobooks and progress | ADR-0906 | |
| PinePods subscriptions and progress | ADR-0907 | |
| PinePods serves podcast media and YouTube | ADR-0908 | No API key in any served URL |
| Connected settings travel with the iPod | ADR-0909 | PIN-encrypted; local-only settings stay local |

## Recent work

- **#10 PinePods media (v2.1.4-4):** podcast feeds and episode media are served
  through PinePods, including YouTube channels. Podcast services plug in through
  `PodcastAccess.services` (`app/podcasts/services.py`).
- **#11 Portable settings (v2.1.4-4):**
  - Connected and scrobbling settings and secrets are stored on the iPod in
    `iPod_Control/iOpenPod/connected-settings-v1.json`. The contents are encrypted
    with AES-256-GCM, using a key derived from the user's PIN with scrypt.
  - When both computers changed a setting, the iPod's version wins.
  - Podcast feed logins are not carried.
- **#11 Rating back-sync:**
  - The "paired Host file changed" warning on remote (Plex) items is fixed.
  - Remote sources now compare only modification time
    (`back_sync.host_file_unchanged`), because a listed size can differ from the
    downloaded file.
- **#12 System links (v2.1.4-5):**
  - On Fedora Atomic, launching, the installation lock and media reads now work
    with `HOME=/home/<user>`.
  - Only root-owned links directly under `/` are trusted
    (`storage._filesystem.canonical_host_path`).

- **#13 Agent guides (v2.1.4-6):** added `fork-workflow.md` and this hand-off
  page, and removed a real user name from test fixtures.

## Open or offered, not agreed

Don't start these without the maintainer's agreement:

- Build Apple Silicon on another runner type when `macos-15` has no capacity.
- Carry podcast feed logins in the portable settings.
- Keep a record on the iPod of plays already sent to scrobbling services.
- Further Bazzite and Fedora Atomic testing. The issues found so far are fixed
  in #12.

## Known behavior, not bugs

- `source.timezone_fallback` on iPod nano (4th generation): the Preferences file
  has no time zone field, so dates use the database's fixed offset.
- `publish-pypi` and `update-feed` are skipped in fork releases.

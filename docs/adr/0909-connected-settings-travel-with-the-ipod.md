# ADR-0909: Connected Settings and Accounts Travel With the iPod, Sealed With a PIN

- Status: Accepted
- Date: 2026-12-10
- Scope: this fork
- Builds on: ADR-0900 (Connected Sources), ADR-0907 and ADR-0906 (progress records)

## Context

Connected Source choices live in a settings file on each computer, and their API
keys, tokens and calendar links in that computer's OS vault; so do the Last.fm and
ListenBrainz accounts. An iPod synced from two computers had to be set up twice, and
the progress records (which episode or book last agreed with PinePods, Grimmory or
BookOrbit) didn't match between them.

The user asked that secrets put on the iPod be encrypted with a PIN they set.

## Decision

- **One sealed document on the iPod**, `iPod_Control/iOpenPod/connected-settings-v1.json`,
  turned on in Settings → Sync. A readable header (format, version, document id,
  revision, save time, key-derivation parameters) and one AES-256-GCM payload under
  a key derived from the PIN with scrypt (N = 2^17, r = 8, p = 1: 128 MiB). The
  header is the GCM associated data. PINs are at least six characters.
- **What travels:** Connected Source choices and progress records, every Connected
  secret (Plex, Immich, Memos, Grimmory, BookOrbit, PinePods, calendar links), and the
  Last.fm and ListenBrainz accounts. Each is a *part* that exports a JSON value and
  can restore one.
- **What stays:** where Connected files are kept, Plex path mappings, the download
  cache settings, and uploaded calendar and contact files, since they name this
  computer's folders and files.
- **Each computer keeps the key, not the PIN**, in its OS vault under the document
  id, with the revision and per-part digests it last agreed with. A part changed
  only here is written to the iPod; changed only on the iPod is applied here;
  changed on both, the iPod's copy is applied and the user is told. Parts this
  version doesn't know are kept on the iPod untouched.
- **Entering the PIN on another computer replaces** its travelling settings with the
  iPod's (after a confirmation), then adds any parts the iPod lacked.
- **Checks** run when an iPod becomes active and a moment after Connected or
  scrobbling settings change, only when they actually changed since the last check
  and never while the iPod is busy. Reading doesn't hold the iPod; writing holds
  it for one atomic, revision-checked replacement through the Device Coordinator.
- **Turning it off** deletes the document; every computer keeps what it has.
- A document sealed again under another PIN elsewhere is noticed when this
  computer's key no longer opens it: the key is forgotten and the PIN asked for.

## Consequences

- No new dependency: PyCryptodome (already used) for AES-GCM, `hashlib.scrypt`
  for the key.
- Anyone with the iPod can try PINs offline; scrypt makes each guess cost about
  half a second and 128 MiB, so a short numeric PIN still falls to a determined
  attacker. The settings page recommends a longer PIN.
- Podcast feed logins stay in each computer's vault; they aren't parts yet.
- Changes made on two computers to the same part between connections aren't
  merged field by field: the iPod's copy wins.

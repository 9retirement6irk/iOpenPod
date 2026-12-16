# Fork Workflow

This repository is a fork of [iOpenPod](https://github.com/TheRealSavi/iOpenPod).
It adds Connected sources (Plex, Immich, Memos, Grimmory, BookOrbit, PinePods,
calendars and contacts) and iPod Extras. Read this page alongside `AGENTS.md`
before changing the fork. The fork's current state and open work are recorded in
`docs/agents/fork-status.md`.

## Remotes and branches

- `origin` is the fork and `upstream` is the original project. Releases come from
  `main` on the fork.
- Do each piece of work on its own branch, named after the change (for example
  `pinepods-media` or `system-path-links`), and open a pull request against
  `main`.
- When work builds on a branch that is still open, base the new branch on that
  one, then merge them in order: the dependent branch into its base first, then
  the base into `main`.
- Merge pull requests and publish releases only when the maintainer asks.
- If `gh pr create` fails (for example because GraphQL is blocked), create the
  pull request with the REST API:

  ```shell
  gh api repos/<owner>/<repo>/pulls -f title="..." -f head=<branch> -f base=main -F body=@body.md
  ```

## Decisions

- Fork ADRs are numbered from `0900`, so they never collide with upstream ones.
  Take the next free number in `docs/adr/`.
- ADR-0900 describes the fork's overall design. Each Connected source has its own
  ADR after it.
- Record a fork decision as an ADR when `docs/adr/README.md` says to. Mention user
  visible changes in `README.md`, and new concepts in `CONTEXT.md` and
  `GLOSSARY.md`.

## Checks

Run the checks in `AGENTS.md`, with these fork notes:

- The repository already has Markdown lint findings, so run `rumdl` on the files
  you changed: `uv run rumdl check <files>`.
- GUI tests need an offscreen Qt platform when there is no display:
  `QT_QPA_PLATFORM=offscreen uv run pytest ...`.
- A full run without a display, skipping the slow visual suites:

  ```shell
  QT_QPA_PLATFORM=offscreen uv run pytest -q -n 3 tests \
    --ignore=tests/iOpenPod/app/synesthesia \
    --ignore=tests/iOpenPod/GUI/synesthesia \
    --ignore=tests/iPodDB/test_chunk_browser.py
  ```

- Some tests fail in a minimal Linux sandbox for reasons unrelated to any change:
  missing media tools, a different FFmpeg, Windows-only packaging or capture
  fixtures. Compare against a run on `main` before treating a failure as yours.
  In such a sandbox these are known to fail:
  - `test_caption_preservation` (4)
  - `test_media_inspection` real MP3
  - `test_subtitle_preparation` nonzero start
  - `test_hashab_captures` (2)
  - `test_build_msix` (2)
  - `test_backup_page` card
  - `test_tag_normalizer` badge
- `test_inline_album_expansion` (deep scroll) and `test_sync_collection_detail`
  (scroll) can fail under heavy parallel load. Rerun them alone before
  investigating.
- If the container runs as root, filesystem-safety tests behave differently from a
  normal user account. Root owns every link it creates, so a rule that trusts
  root-owned links must be checked as an unprivileged user too, or narrowed further.

## Translations

The fork ships German and Spanish. After changing user-visible text:

```shell
uv run python scripts/update_translations.py de es
```

Then fill in the new `unfinished` entries in
`src/iOpenPod/GUI/presentation/i18n/translations/iopenpod_{de,es}.ts`.
When you script this, match one message at a time: use `<source>([^<]*)</source>`,
because a lazy `.*?` can run on into the next message. Rebuild each `.qm`:

```shell
uv run pyside6-lrelease -silent iopenpod_de.ts -qm iopenpod_de.qm
```

## Releasing

Releases are named after the upstream version plus the fork's revision:
`v2.1.4-5` is upstream 2.1.4 with the fork's fifth release on top. Bump the
version in all four places:

| File | Form |
| --- | --- |
| `pyproject.toml` | `version = "2.1.4.post5"` |
| `uv.lock` (the `iopenpod` package entry) | `version = "2.1.4.post5"` |
| `src/iOpenPod/app/core/version.py` | `"2.1.4.post5"` |
| `packaging/windows/store/submission-fields.json` | `"packageVersion": "2.1.4.5"` |

Check with `uv lock --check`, merge to `main`, then start the release:

```shell
gh workflow run release.yml -R <owner>/<repo> --ref main -f publish=true
```

- The workflow builds Linux, Windows, Intel macOS and Apple Silicon macOS, then
  creates the tag and the GitHub release.
- `publish-pypi` and `update-feed` are skipped on the fork, which is expected.
  PyPI belongs to the original project, and the feed needs signed updates.
- The Apple Silicon job (`macos-15`) is often cancelled because GitHub has no
  runner free. Rerun only that job with `gh run rerun <run-id> --failed`, waiting
  a few minutes between tries. Don't move it to another runner type without the
  maintainer's agreement, because that changes how the download is built.
- When the release is published it has six assets:
  - Linux `.tar.gz`
  - Windows `.zip`
  - a `.dmg` for each Mac architecture
  - a Sparkle update `.zip` for each Mac architecture

## Secrets and personal data

- Connected secrets are stored only in the operating system's keychain. These
  include Plex tokens, Immich and PinePods API keys, Memos, Grimmory and
  BookOrbit tokens, and calendar links. Never write them to plain configuration,
  logs, URLs or test fixtures.
- Secrets go onto the iPod only inside the PIN-encrypted portable settings
  document (ADR-0909).
- Never commit personal data. This includes real names, email addresses, user
  names in paths, device or host names, private server addresses, account IDs and
  library contents.
- Fixtures and screenshots use fictional data: names like Alex Rivera, user
  `sample-user`, paths like `/Users/alex/...`, and addresses like
  `http://192.168.1.10:32400`. Recreate screenshots with
  `uv run python -m scripts.capture_fork_screenshots`, which uses only sample data.
- Make commits with an identity that keeps a real email private, such as a GitHub
  `noreply` address.
- Don't send a maintainer's personal details to an outside service without their
  explicit approval.

## Platform notes

- Fedora Atomic systems (Bazzite, Silverblue) reach homes through
  `/home -> var/home`, and `HOME` is often `/home/<user>`. macOS reaches `/var`
  and `/tmp` through `/private`. Storage refuses paths that go through links. It
  makes an exception only for root-owned links directly under `/`, in a root-owned
  directory that no other user or group can write to
  (`storage._filesystem.canonical_host_path`). Any new code that walks a path
  component by component must use that function first.
- On iPod nano (4th generation) the Preferences file has no usable time zone, so
  the `source.timezone_fallback` warning is expected there.

## Keeping agents in sync

Several agents and people work on this fork, so `docs/agents/fork-status.md` is
the shared hand-off:

- Read it before starting.
- In the same pull request as your work, update it: the current release, merged
  work, anything left open or offered but not yet agreed, and anything the next
  agent needs to know.
- Keep entries short and factual. Don't paste logs, secrets or personal details.
- Private scratch plans still go in `.scratch/` (see `issue-tracker.md`). Put only
  what other agents need in `fork-status.md`.

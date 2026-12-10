"""PinePods: API key, podcast list, episode matching, and listening progress.

``PineServer`` answers the way PinePods' Rust API does (rust-api/src/handlers in
madeofpendletonwool/PinePods): the ``Api-Key`` header, ``get_user`` naming the key's
user, capitalized episode fields, and ``POST /api/data/progress`` keeping whichever
position was observed last (``at`` relative to ``sent_at``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

import pytest
from tests.iOpenPod.app.connected.support import FakeTransport, reply

from iOpenPod.app.connected.config import PodcastMark
from iOpenPod.app.connected.http import ConnectedError, HttpResponse
from iOpenPod.app.connected.pinepods import (
    PinePodsClient,
    marks_after,
    match_episodes,
    plan_progress,
    pull_for_result,
)
from iOpenPod.app.podcasts.models import (
    PodcastEpisode,
    PodcastSnapshot,
    PodcastSubscription,
    SubscriptionSource,
)
from iPodDB.library import Track, TrackMetadata

if TYPE_CHECKING:
    from collections.abc import Mapping

BASE = "http://pine:8040"
KEY = "pine-key"
NOW = 1_800_000_000  # the test's "now", Unix seconds


@dataclass
class PineServer:
    """PinePods' podcast and progress endpoints, enough for iOpenPod's client."""

    # episode id -> stored (position s, completed, observed at, Unix s)
    stored: dict[int, tuple[int, bool, int]] = field(
        default_factory=lambda: {
            101: (0, False, 0),
            102: (600, False, NOW - 3_600),
            103: (0, True, NOW - 7_200),
            104: (0, False, 0),
        }
    )
    # YouTube video id -> stored, like ``stored``; ids are counted apart from episodes'.
    videos: dict[int, tuple[int, bool, int]] = field(
        default_factory=lambda: {101: (300, False, NOW - 600)}
    )
    sent: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    pages: list[int] = field(default_factory=list[int])
    downloads: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])

    def transport(self) -> FakeTransport:
        return FakeTransport(
            {
                f"GET {BASE}/api/data/get_user": self._user,
                f"GET {BASE}/api/data/user_details_id/7": self._details,
                f"GET {BASE}/api/data/return_pods/7": self._pods,
                f"GET {BASE}/api/data/podcast_episodes": self._episodes,
                f"POST {BASE}/api/data/progress": self._progress,
                f"POST {BASE}/api/data/download_podcast": self._download,
            }
        )

    @staticmethod
    def _authorized(headers: Mapping[str, str]) -> None:
        if headers.get("Api-Key") != KEY:
            raise ConnectedError("HTTP 401", 401)

    def _user(
        self, _m: str, _u: str, headers: Mapping[str, str], _b: bytes | None
    ) -> HttpResponse:
        self._authorized(headers)
        return reply({"status": "success", "retrieved_id": 7})

    def _details(
        self, _m: str, _u: str, headers: Mapping[str, str], _b: bytes | None
    ) -> HttpResponse:
        self._authorized(headers)
        return reply({"UserID": 7, "Fullname": "Will", "Username": "will"})

    def _pods(
        self, _m: str, _u: str, headers: Mapping[str, str], _b: bytes | None
    ) -> HttpResponse:
        self._authorized(headers)
        return reply(
            {
                "pods": [
                    {
                        "podcastid": 1,
                        "podcastname": "Show",
                        "feedurl": "https://example.com/feed.xml",
                        "author": "Host",
                        "episodecount": 4,
                        "explicit": False,
                        "is_favorite": False,
                        "is_video": False,
                        "play_count": 0,
                        "unplayed_count": 0,
                    },
                    {
                        "podcastid": 2,
                        "podcastname": "A Channel",
                        "feedurl": "https://www.youtube.com/channel/UC123",
                        "artworkurl": "https://yt3.example.com/channel.jpg",
                        "description": "<p>Videos &amp; more</p>",
                        "is_youtube": True,
                        "explicit": False,
                        "is_favorite": False,
                        "is_video": True,
                        "play_count": 0,
                        "unplayed_count": 0,
                    },
                ]
            }
        )

    def _episodes(
        self, _m: str, url: str, headers: Mapping[str, str], _b: bytes | None
    ) -> HttpResponse:
        self._authorized(headers)
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert query["user_id"] == "7" and query["podcast_id"] in ("1", "2")
        offset, limit = int(query["offset"]), int(query["limit"])
        self.pages.append(offset)
        if query["podcast_id"] == "2":
            position, completed, _at = self.videos[101]
            video = {
                **self.episode(
                    101,
                    "Video One",
                    "https://www.youtube.com/watch?v=abc",
                    "2026-02-01T12:00:00",
                ),
                "podcastname": "A Channel",
                "Episodedescription": "Watch <b>this</b>",
                "Episodeartwork": "https://i.ytimg.com/vi/abc/hq.jpg",
                "Listenduration": position or None,
                "Completed": completed,
                "is_youtube": True,
                "is_video": True,
            }
            return reply({"episodes": [video][offset : offset + limit], "total": 1})
        rows = [
            self.episode(
                101,
                "Episode One",
                "http://cdn.example.com/1.mp3?x=1",
                "2026-01-01T10:00:00",
            ),
            self.episode(
                102,
                "Episode Two",
                "https://cdn.example.com/2.mp3",
                "2026-01-08T10:00:00",
            ),
            self.episode(
                103,
                "Episode Three",
                "https://cdn.example.com/3.mp3",
                "2026-01-15T10:00:00",
            ),
            # Re-hosted: a different media URL, found by title and day.
            self.episode(
                104,
                "Episode Four",
                "https://new-host.example.com/4.mp3",
                "2026-01-22T23:30:00",
            ),
        ]
        return reply({"episodes": rows[offset : offset + limit], "total": len(rows)})

    def episode(
        self, episode: int, title: str, url: str, published: str
    ) -> dict[str, object]:
        position, completed, _at = self.stored[episode]
        return {
            "podcastname": "Show",
            "Episodetitle": title,
            "Episodepubdate": published,
            "Episodedescription": "",
            "Episodeartwork": "",
            "Episodeurl": url,
            "Episodeduration": 1_800,
            "Listenduration": position or None,
            "Episodeid": episode,
            "Completed": completed,
            "saved": False,
            "queued": False,
            "downloaded": False,
            "is_youtube": False,
            "is_video": False,
            "match_rank": None,
        }

    def _progress(
        self, _m: str, _u: str, headers: Mapping[str, str], body: bytes | None
    ) -> HttpResponse:
        self._authorized(headers)
        request = json.loads(body or b"{}")
        self.sent.append(request)
        assert request["client"] == "ipod"
        results = []
        for update in request["updates"]:
            episode = update["episode_id"]
            youtube = bool(update["is_youtube"])
            stored = self.videos if youtube else self.stored
            if episode not in stored:
                results.append(
                    {
                        "episode_id": episode,
                        "is_youtube": youtube,
                        "found": False,
                        "applied": False,
                        "position": 0,
                        "completed": False,
                        "updated_at": None,
                    }
                )
                continue
            age = max(0, (request["sent_at"] - update["at"]) // 1000)
            observed = NOW - min(age, 90 * 86_400)
            position, completed, at = stored[episode]
            applied = observed >= at
            if applied:
                completed = update["finished"] or (
                    completed and update["position"] == 0
                )
                position = 0 if update["finished"] else int(update["position"])
                at = observed
                stored[episode] = (position, completed, at)
            results.append(
                {
                    "episode_id": episode,
                    "is_youtube": youtube,
                    "found": True,
                    "applied": applied,
                    "position": position,
                    "completed": completed,
                    "updated_at": at,
                }
            )
        return reply({"results": results})

    def _download(
        self, _m: str, _u: str, headers: Mapping[str, str], body: bytes | None
    ) -> HttpResponse:
        self._authorized(headers)
        self.downloads.append(json.loads(body or b"{}"))
        return reply({"detail": "queued", "task_id": "t1"})


def client(server: PineServer) -> PinePodsClient:
    return PinePodsClient(f"{BASE}/api/data/", KEY, server.transport())


def snapshot(*on_device: int) -> PodcastSnapshot:
    """Episodes 1 to 4 of the show; the given ones are on the iPod as Tracks 1 to 4."""

    episodes = tuple(
        PodcastEpisode(
            f"e{number}",
            title=f"Episode {['One', 'Two', 'Three', 'Four'][number - 1]}",
            enclosure_url={
                1: "https://cdn.example.com/1.mp3?x=1",
                2: "https://cdn.example.com/2.mp3",
                3: "https://cdn.example.com/3.mp3",
                4: "https://old-host.example.com/4.mp3",
            }[number],
            published_at={1: 1767261600, 2: 1767866400, 3: 1768471200, 4: 1769126400}[
                number
            ],
            on_device=number in on_device,
            track_id=number if number in on_device else None,
        )
        for number in (1, 2, 3, 4)
    )
    return PodcastSnapshot(
        (
            PodcastSubscription(
                "show",
                "http://example.com:80/feed.xml",
                "Show",
                SubscriptionSource.USER,
                episodes=episodes,
            ),
        )
    )


def track(
    number: int,
    *,
    bookmark: int = 0,
    plays: int = 0,
    last_played: int = 0,
    played: bool = False,
) -> Track:
    return Track(
        number,
        f"Episode {number}",
        "Host",
        "Show",
        1_800_000,
        play_count=plays,
        metadata=TrackMetadata(
            bookmark_time_ms=bookmark,
            last_played=last_played,
            played=played,
            remember_position=True,
        ),
    )


# --- the client --------------------------------------------------------------------------


def test_the_key_names_its_user_and_podcasts() -> None:
    server = PineServer()
    transport = server.transport()
    pine = PinePodsClient(BASE, KEY, transport)
    assert pine.username() == "will"
    assert transport.calls[0][2]["Api-Key"] == KEY
    shows = pine.podcasts()
    assert [(s.podcast_id, s.title, s.youtube) for s in shows] == [
        (1, "Show", False),
        (2, "A Channel", True),
    ]
    with pytest.raises(ConnectedError, match="didn't accept the API key"):
        PinePodsClient(BASE, "wrong", server.transport()).user_id()


def test_episodes_are_read_page_by_page() -> None:
    import iOpenPod.app.connected.pinepods as module

    server = PineServer()
    original = module._PAGE
    module._PAGE = 3
    try:
        episodes = client(server).episodes(1)
    finally:
        module._PAGE = original
    assert server.pages == [0, 3]
    assert [e.episode_id for e in episodes] == [101, 102, 103, 104]
    two = episodes[1]
    assert (two.position_s, two.completed, two.duration_s) == (600, False, 1_800)
    assert two.published == 1767866400


def test_episodes_match_by_media_url_then_title_and_day() -> None:
    server = PineServer()
    pine = {"example.com/feed.xml": client(server).episodes(1)}
    pairs = match_episodes(snapshot(), pine)
    # Episode 1: http/https differ; episode 4: re-hosted, same title, a day apart.
    assert [(local.episode_id, remote.episode_id) for _s, local, remote in pairs] == [
        ("e1", 101),
        ("e2", 102),
        ("e3", 103),
        ("e4", 104),
    ]
    assert (
        match_episodes(snapshot(), {"elsewhere.com/feed": pine["example.com/feed.xml"]})
        == []
    )


# --- progress ----------------------------------------------------------------------------


def test_ipod_listening_is_sent_and_pinepods_keeps_the_newest() -> None:
    server = PineServer()
    pine = client(server)
    episodes = {"example.com/feed.xml": pine.episodes(1)}
    tracks = (
        track(1, bookmark=95_000, last_played=NOW - 60),  # heard on the iPod just now
        track(2, bookmark=30_000, last_played=NOW - 86_400),  # PinePods' 10:00 is newer
        track(4, plays=1, last_played=NOW - 120, played=True),  # finished on the iPod
    )
    plan = plan_progress(snapshot(1, 2, 4), tracks, episodes, {})
    assert {p.episode_id: (p.position_s, p.finished) for p in plan.pushes} == {
        101: (95, False),
        102: (30, False),
        104: (0, True),
    }
    assert [m.title for m in plan.listened] == ["Episode Three"]  # finished in PinePods
    results = pine.send_progress(plan.pushes, now_ms=NOW * 1000)
    assert server.sent[0]["sent_at"] == NOW * 1000
    assert server.stored[101][:2] == (95, False)
    assert server.stored[104][:2] == (0, True)
    # PinePods kept its newer position for episode 2: the iPod follows it.
    assert not results[102].applied
    by_id = {t.track_id: t for t in tracks}
    pull = pull_for_result(plan.pushes[1], results[102], by_id[2])
    assert pull is not None and pull.edits == (("metadata.bookmark_time_ms", 600_000),)

    marks = {m.episode_id: m for m in marks_after(plan, results, (pull,))}
    assert marks[101] == PodcastMark(101, 95_000, 0, NOW - 60, 95, False)
    assert marks[102].position_s == 600 and marks[102].ipod_position_ms == 600_000
    assert marks[104].completed

    # Nothing changed on either side since: nothing to do.
    again = plan_progress(
        snapshot(1, 2, 4),
        (*tracks[:1], track(2, bookmark=600_000, last_played=NOW - 86_400), tracks[2]),
        {"example.com/feed.xml": pine.episodes(1)},
        marks,
    )
    assert (again.pushes, again.pulls) == ((), ())


def test_pinepods_listening_moves_the_ipod() -> None:
    server = PineServer()
    pine = client(server)
    tracks = (track(2, bookmark=0), track(3, bookmark=400_000))
    plan = plan_progress(
        snapshot(2, 3), tracks, {"example.com/feed.xml": pine.episodes(1)}, {}
    )
    assert plan.pushes == ()
    assert {p.track_id: p.edits for p in plan.pulls} == {
        2: (("metadata.bookmark_time_ms", 600_000),),
        3: (("metadata.played", True), ("metadata.bookmark_time_ms", 0)),
    }
    # Before Sync only the iPod's side is sent: nothing here.
    quiet = plan_progress(
        snapshot(2, 3),
        tracks,
        {"example.com/feed.xml": pine.episodes(1)},
        {},
        pull=False,
    )
    assert (quiet.pulls, quiet.listened) == ((), ())


def test_an_episode_the_user_marked_stays_as_marked() -> None:
    server = PineServer()
    base = snapshot()
    (subscription,) = base.subscriptions
    from dataclasses import replace

    marked = replace(
        base,
        subscriptions=(
            replace(
                subscription,
                episodes=tuple(
                    replace(e, listened_override=False) if e.episode_id == "e3" else e
                    for e in subscription.episodes
                ),
            ),
        ),
    )
    plan = plan_progress(
        marked, (), {"example.com/feed.xml": client(server).episodes(1)}, {}
    )
    assert plan.listened == ()


# --- the Connected controller ------------------------------------------------------------


def pine_controller(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, server: PineServer
) -> Any:
    from dataclasses import replace

    from tests.iOpenPod.app.connected.test_sync_extras import controller

    transport = server.transport()
    monkeypatch.setattr(
        "iOpenPod.app.connected_controller.PinePodsClient",
        lambda url, key: PinePodsClient(url, key, transport),
    )
    monkeypatch.setattr(
        "iOpenPod.app.connected_controller.load_host_media_folders", lambda _s: ()
    )
    made, _coordinator = controller(tmp_path)
    made.update_config(replace(made.config, folder_root=str(tmp_path / "Connected")))
    return made


def test_connecting_keeps_the_key_in_the_vault_only(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.iOpenPod.app.test_library_write_controller import wait_for
    from tests.iOpenPod.GUI.application_shell_test_support import APPLICATION

    from iOpenPod.app.connected.secrets import SecretKey

    made = pine_controller(tmp_path, monkeypatch, PineServer())
    results: list[tuple[str, object]] = []
    made.result.connect(lambda op, value: results.append((op, value)))
    try:
        made.pinepods_connect(f" {BASE} ", f" {KEY} ")
        wait_for(lambda: not made.busy)
        APPLICATION.processEvents()
        assert results[-1] == ("pinepods-connect", ("will", 2))
        assert (made.config.pinepods.url, made.config.pinepods.username) == (
            BASE,
            "will",
        )
        assert made.secret(SecretKey.PINEPODS) == {"api_key": KEY}
        assert KEY not in (tmp_path / "connected.json").read_text()
        made.forget(SecretKey.PINEPODS)
        assert made.config.pinepods.username == ""
    finally:
        made.shutdown()


def test_before_sync_the_ipods_podcast_progress_is_sent(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from tests.iOpenPod.app.test_library_write_controller import wait_for
    from tests.iOpenPod.GUI.application_shell_test_support import APPLICATION

    from iOpenPod.app.connected.config import PinePodsConfig
    from iOpenPod.app.connected.secrets import SecretKey
    from iOpenPod.app.connected_controller import SyncPreparation

    server = PineServer()
    made = pine_controller(tmp_path, monkeypatch, server)
    results: list[tuple[str, object]] = []
    made.result.connect(lambda op, value: results.append((op, value)))
    try:
        made.save_secret(SecretKey.PINEPODS, {"api_key": KEY})
        made.update_config(replace(made.config, pinepods=PinePodsConfig(BASE, "will")))
        tracks = (
            track(1, bookmark=95_000, last_played=NOW - 60),
            track(3, bookmark=400_000),  # finished in PinePods: not pulled before Sync
        )
        assert made.prepare_for_sync(
            immich=False, tracks=tracks, podcasts=snapshot(1, 3)
        )
        wait_for(lambda: not made.busy)
        APPLICATION.processEvents()
        operation, value = results[-1]
        assert operation == "prepare-sync" and isinstance(value, SyncPreparation)
        assert value.progress_sent == 1
        assert server.stored[101][0] == 95
        assert [m.episode_id for m in made.config.pinepods.marks] == [101]
        # The finish in PinePods is still brought over by Sync Progress Now later.
        later = plan_progress(
            snapshot(1, 3),
            tracks,
            {"example.com/feed.xml": client(server).episodes(1)},
            {m.episode_id: m for m in made.config.pinepods.marks},
        )
        assert [p.track_id for p in later.pulls] == [3]
        assert later.pushes == ()

        # With no subscriptions there's nothing to send, and Sync starts at once.
        assert not made.prepare_for_sync(
            immich=False, tracks=tracks, podcasts=PodcastSnapshot()
        )
        made.set_pinepods_sync_progress(False)
        assert not made.prepare_for_sync(
            immich=False, tracks=tracks, podcasts=snapshot(1, 3)
        )
    finally:
        made.shutdown()

"""PinePods serves its shows' episodes, YouTube channels included, to podcast sync.

The media side answers like PinePods' handlers: ``/api/data/stream/{id}`` serves what
the server has stored (the key only in ``api_key``) and 404s otherwise;
``/api/episodes/{id}/download`` fetches an episode from its publisher (``Api-Key``
header); and ``download_podcast`` queues a YouTube video, which appears in the stream
once PinePods has fetched it.
"""

from __future__ import annotations

from dataclasses import replace as changed
from email.message import Message
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.response import addinfourl

import pytest
from tests.iOpenPod.app.connected.test_pinepods import (
    BASE,
    KEY,
    NOW,
    PineServer,
    pine_controller,
    track,
)

from iOpenPod.app.connected.pinepods import (
    PinePodsClient,
    feed_key,
    marks_after,
    parse_served_feed,
    parse_served_media,
    plan_progress,
    served_feed_url,
    served_media_url,
)
from iOpenPod.app.connected.pinepods_podcasts import (
    YOUTUBE_WAIT_SECONDS,
    PinePodsPodcasts,
)
from iOpenPod.app.podcasts.credentials import PodcastAccess
from iOpenPod.app.podcasts.errors import PodcastFeedError
from iOpenPod.app.podcasts.feed_client import FeedparserPodcastClient
from iOpenPod.app.podcasts.media import download_episode
from iOpenPod.app.podcasts.models import PodcastSnapshot, PodcastSubscription
from iOpenPod.app.podcasts.sync import PodcastEpisodeAddition

if TYPE_CHECKING:
    from http.client import HTTPResponse
    from urllib.request import Request

SHOW = served_feed_url(BASE, 7, 1)
CHANNEL = served_feed_url(BASE, 7, 2)


def on_ipod(
    show: PodcastSubscription, episode_id: str, track_id: int
) -> PodcastSubscription:
    return changed(
        show,
        episodes=tuple(
            changed(e, on_device=True, track_id=track_id)
            if e.episode_id == episode_id
            else e
            for e in show.episodes
        ),
    )


class Media:
    """PinePods' media endpoints over an injected opener."""

    def __init__(self, server: PineServer) -> None:
        self.server = server
        self.stored: dict[tuple[str, int], bytes] = {("episode", 102): b"stored two"}
        self.publisher: dict[int, bytes] = {101: b"publisher one"}
        # Polls before PinePods has fetched a requested YouTube video.
        self.fetching = 2
        self.requests: list[tuple[str, dict[str, str]]] = []

    def open(self, request: Request, _timeout: int) -> HTTPResponse:
        url = request.full_url
        headers = {k.casefold(): v for k, v in request.header_items()}
        self.requests.append((url, headers))
        parts = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if "/api/data/stream/" in parts.path:
            if query.get("api_key") != KEY or "api-key" in headers:
                raise self.error(url, 401)
            assert query["user_id"] == "7"
            kind = "youtube" if query.get("type") == "youtube" else "episode"
            episode = int(parts.path.rsplit("/", 1)[1])
            if kind == "youtube" and self.server.downloads:
                self.fetching -= 1
                if self.fetching <= 0:
                    self.stored[(kind, episode)] = b"video audio"
            data = self.stored.get((kind, episode))
        elif parts.path.endswith("/download"):
            if headers.get("api-key") != KEY or "api_key" in query:
                raise self.error(url, 401)
            data = self.publisher.get(int(parts.path.split("/")[-2]))
        else:
            data = None
        if data is None:
            raise self.error(url, 404)
        message = Message()
        message["Content-Length"] = str(len(data))
        return addinfourl(BytesIO(data), message, url, 200)  # type: ignore[return-value]

    @staticmethod
    def error(url: str, status: int) -> HTTPError:
        return HTTPError(url, status, "no", Message(), BytesIO(b""))


def service(
    server: PineServer, media: Media | None = None, *, connected: bool = True
) -> tuple[PinePodsPodcasts, list[float]]:
    slept: list[float] = []
    clock = [0.0]

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock[0] += seconds

    transport = server.transport()
    return (
        PinePodsPodcasts(
            lambda: PinePodsClient(BASE, KEY, transport) if connected else None,
            sleep=sleep,
            clock=lambda: clock[0],
            opener=(media or Media(server)).open,
        ),
        slept,
    )


def test_served_addresses_carry_no_key() -> None:
    assert f"{BASE}/api/feed/7?podcast_id=1" == SHOW
    feed = parse_served_feed(SHOW)
    assert feed is not None and (feed.base, feed.user_id, feed.podcast_id) == (
        BASE,
        7,
        1,
    )
    video = served_media_url(BASE + "/pods", 7, 5, youtube=True)
    assert video == f"{BASE}/pods/api/data/stream/5?user_id=7&type=youtube"
    media = parse_served_media(video)
    assert media is not None and (media.base, media.episode_id, media.key) == (
        BASE + "/pods",
        5,
        -5,
    )
    # Publisher feeds, or addresses carrying more than iOpenPod puts there, aren't.
    assert parse_served_feed("https://example.com/feed.xml") is None
    assert parse_served_feed(SHOW + "&api_key=x") is None
    assert parse_served_media(video + "&api_key=x") is None


def test_a_served_show_and_a_youtube_channel_list_their_episodes() -> None:
    pine, _slept = service(PineServer())
    show = pine.fetch(SHOW)
    assert (show.title, show.author, show.feed_url) == ("Show", "Host", SHOW)
    assert len(show.episodes) == 4
    newest = show.episodes[0]
    assert newest.title == "Episode Four"
    assert newest.guid == "pinepods:episode:104"
    assert newest.enclosure_url == served_media_url(BASE, 7, 104, youtube=False)

    channel = pine.fetch(CHANNEL)
    assert (channel.title, channel.category) == ("A Channel", "YouTube")
    assert channel.description == "Videos & more"
    assert channel.artwork_url == "https://yt3.example.com/channel.jpg"
    (video,) = channel.episodes
    assert (video.title, video.guid, video.description) == (
        "Video One",
        "pinepods:youtube:101",
        "Watch this",
    )
    assert video.enclosure_url.endswith("/api/data/stream/101?user_id=7&type=youtube")
    assert video.website_url == "https://www.youtube.com/watch?v=abc"
    assert video.artwork_url == "https://i.ytimg.com/vi/abc/hq.jpg"
    # Nothing that reaches the iPod carries the key.
    assert KEY not in repr(show) and KEY not in repr(channel)

    # Podcast refreshes go to the service, whatever asked for them.
    access = PodcastAccess()
    access.services = (pine,)
    assert FeedparserPodcastClient(access=access).fetch(CHANNEL).episodes == (
        channel.episodes
    )


def test_a_show_needs_its_pinepods_connected() -> None:
    server = PineServer()
    disconnected, _ = service(server, connected=False)
    with pytest.raises(PodcastFeedError, match="PinePods at pine:8040"):
        disconnected.fetch(SHOW)
    pine, _ = service(server)
    with pytest.raises(PodcastFeedError, match="another PinePods user"):
        pine.fetch(served_feed_url(BASE, 8, 1))
    with pytest.raises(PodcastFeedError, match="no longer has this podcast"):
        pine.fetch(served_feed_url(BASE, 7, 9))
    with pytest.raises(PodcastFeedError, match="PinePods at other:1"):
        pine.fetch(served_feed_url("http://other:1", 7, 1))


def read(pine: PinePodsPodcasts, url: str) -> bytes:
    with pine.open_media(url, timeout=5, checkpoint=lambda: None) as response:
        return response.read()


def test_pinepods_serves_stored_files_and_fetches_the_rest() -> None:
    server = PineServer()
    media = Media(server)
    pine, _slept = service(server, media)
    # Stored on the server: the stream, the key only in its query.
    assert read(pine, served_media_url(BASE, 7, 102, youtube=False)) == b"stored two"
    # Not stored: PinePods fetches it from the publisher, the key in the header.
    assert read(pine, served_media_url(BASE, 7, 101, youtube=False)) == b"publisher one"
    assert [urlsplit(url).path for url, _ in media.requests] == [
        "/api/data/stream/102",
        "/api/data/stream/101",
        "/api/episodes/101/download",
    ]
    with pytest.raises(PodcastFeedError, match="no longer has this episode"):
        read(pine, served_media_url(BASE, 7, 103, youtube=False))


def test_a_youtube_video_is_fetched_by_pinepods_first() -> None:
    server = PineServer()
    media = Media(server)
    pine, slept = service(server, media)
    url = served_media_url(BASE, 7, 101, youtube=True)
    assert read(pine, url) == b"video audio"
    assert server.downloads == [{"episode_id": 101, "user_id": 7, "is_youtube": True}]
    assert sum(slept) == 10  # two looks, five seconds apart

    # A video PinePods can't get in time is left for a later Sync.
    server2 = PineServer()
    media2 = Media(server2)
    media2.fetching = 10**9
    pine2, slept2 = service(server2, media2)
    with pytest.raises(PodcastFeedError, match="later Sync"):
        read(pine2, url)
    assert sum(slept2) >= YOUTUBE_WAIT_SECONDS


def test_a_served_episode_downloads_through_podcast_sync() -> None:
    server = PineServer()
    pine, _ = service(server, Media(server))
    access = PodcastAccess()
    access.services = (pine,)
    show = FeedparserPodcastClient(access=access).fetch(SHOW)
    two = next(e for e in show.episodes if e.guid == "pinepods:episode:102")
    with download_episode(
        PodcastEpisodeAddition(show, two), checkpoint=lambda: None, access=access
    ) as path:
        assert Path(path).read_bytes() == b"stored two"


def test_progress_matches_served_episodes_by_id_and_keeps_videos_apart() -> None:
    server = PineServer()
    pine, _ = service(server)
    show, channel = pine.fetch(SHOW), pine.fetch(CHANNEL)
    one = next(e for e in show.episodes if e.guid == "pinepods:episode:101")
    video = channel.episodes[0]
    snapshot = PodcastSnapshot(
        (
            on_ipod(show, one.episode_id, track_id=1),
            on_ipod(channel, video.episode_id, track_id=2),
        )
    )
    client = PinePodsClient(BASE, KEY, server.transport())
    remote = {
        feed_key(SHOW): client.episodes(1),
        feed_key(CHANNEL): client.episodes(2),
    }
    tracks = (
        track(1, bookmark=95_000, last_played=NOW - 60),
        track(2, bookmark=0),
    )
    plan = plan_progress(snapshot, tracks, remote, {})
    # Episode 101 was played on the iPod; video 101 moved in PinePods.
    (push,) = plan.pushes
    assert (push.episode_id, push.youtube, push.position_s) == (101, False, 95)
    (pull,) = plan.pulls
    assert (pull.episode_id, pull.youtube, pull.position_s) == (101, True, 300)
    results = client.send_progress(plan.pushes, now_ms=NOW * 1000)
    assert set(results) == {101}
    assert server.stored[101][0] == 95 and server.videos[101][0] == 300
    marks = marks_after(plan, results, [pull])
    assert {mark.episode_id for mark in marks} == {101, -101}


def test_the_controller_offers_served_addresses_and_reads_their_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from tests.iOpenPod.app.test_library_write_controller import wait_for
    from tests.iOpenPod.GUI.application_shell_test_support import APPLICATION

    from iOpenPod.app.connected.secrets import SecretKey

    server = PineServer()
    made = pine_controller(tmp_path, monkeypatch, server)
    results: list[tuple[str, object]] = []
    made.result.connect(lambda op, value: results.append((op, value)))
    try:
        assert made.pinepods_source() is None
        made.save_secret(SecretKey.PINEPODS, {"api_key": KEY})
        made.update_config(
            replace(
                made.config,
                pinepods=replace(made.config.pinepods, url=BASE, username="will"),
            )
        )
        source = made.pinepods_source()
        assert source is not None and source.base == BASE

        made.pinepods_podcasts()
        wait_for(lambda: not made.busy)
        APPLICATION.processEvents()
        operation, shows = results[-1]
        assert operation == "pinepods-podcasts"
        assert shows.served_feeds == (SHOW, CHANNEL)  # type: ignore[attr-defined]

        pine, _ = service(server)
        channel = pine.fetch(CHANNEL)
        video = channel.episodes[0]
        snapshot = PodcastSnapshot((on_ipod(channel, video.episode_id, track_id=2),))
        made.pinepods_progress_plan(snapshot, (track(2),))
        wait_for(lambda: not made.busy)
        APPLICATION.processEvents()
        operation, plan = results[-1]
        assert operation == "pinepods-progress-plan"
        (pull,) = plan.pulls  # type: ignore[attr-defined]
        assert (pull.episode_id, pull.youtube) == (101, True)
    finally:
        made.shutdown()
        APPLICATION.processEvents()

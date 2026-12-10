"""PinePods podcasts and listening progress through PinePods' REST API.

iOpenPod connects with a PinePods API key (Settings → API Keys in PinePods), sent as
``Api-Key`` and kept in the OS vault. The key belongs to one PinePods user;
``GET /api/data/get_user`` says which.

PinePods is a source of subscriptions, media and listening progress. Its podcasts,
YouTube channels included, become iOpenPod Podcast Subscriptions whose address is on
the PinePods server (``served_feed_url``, with no key in it). iOpenPod lists their
episodes through the API and PinePods serves the media (``pinepods_podcasts``), and
everything else is iOpenPod's own podcast sync (ADR-0091): podcast Tracks, episode
slots and listened clearing. Shows subscribed from their publishers' feeds by
earlier versions keep working, and their progress is matched by feed.

Progress is exchanged per episode. An iPod episode is matched to a PinePods episode
by the subscription's feed and the episode's media URL, then by title and day of
publication. ``POST /api/data/progress`` is PinePods' offline-player endpoint: each
update says when its position was observed, PinePods keeps the newest, and the
reply returns what is stored, so one request both sends the iPod's position and
learns when PinePods' own is newer.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast
from urllib.parse import parse_qs, urlencode, urlsplit

from iOpenPod.app.podcasts.identity import normalize_feed_url, normalize_media_url

from .config import PodcastMark
from .http import (
    MAX_JSON_BYTES,
    CancelledError,
    ConnectedError,
    Transport,
    UrllibTransport,
    json_body,
    normalize_base_url,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from threading import Event

    from iOpenPod.app.podcasts.models import PodcastEpisode, PodcastSnapshot
    from iPodDB.library import Track

type FieldValue = int | bool

_PAGE = 500
_MAX_PAGES = 200
_MAX_UPDATES = 500  # PinePods' limit for one progress request
_DAY = 86_400


def _object(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _objects(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [_object(v) for v in cast("list[object]", value) if isinstance(v, dict)]


def _str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return 0


def _get(row: Mapping[str, object], name: str) -> object:
    """PinePods spells some fields with a capital letter: accept either."""

    if name in row:
        return row[name]
    return row.get(name[:1].upper() + name[1:], row.get(name.lower()))


def _timestamp(value: object) -> int:
    text = _str(value).strip()
    if not text:
        return 0
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return int(parsed.timestamp())


def is_youtube_feed(feed_url: str) -> bool:
    host = feed_url.casefold()
    return "youtube.com/" in host or "youtu.be/" in host


def pine_key(episode_id: int, youtube: bool) -> int:
    """Episode and YouTube video ids are counted separately: keep them apart."""

    return -episode_id if youtube else episode_id


@dataclass(frozen=True, slots=True)
class PinePodcast:
    podcast_id: int
    title: str
    feed_url: str
    author: str = ""
    episode_count: int = 0
    artwork_url: str = ""
    description: str = ""
    website_url: str = ""
    is_youtube: bool = False

    @property
    def youtube(self) -> bool:
        return self.is_youtube or is_youtube_feed(self.feed_url)


@dataclass(frozen=True, slots=True)
class PineEpisode:
    episode_id: int
    title: str
    url: str
    published: int  # Unix seconds; 0 when unknown
    duration_s: int
    position_s: int
    completed: bool
    youtube: bool = False
    description: str = ""
    artwork_url: str = ""

    @property
    def key(self) -> int:
        return pine_key(self.episode_id, self.youtube)


@dataclass(frozen=True, slots=True)
class PineResult:
    """What PinePods stored for one episode after a progress update."""

    episode_id: int
    found: bool
    applied: bool
    position_s: int
    completed: bool
    youtube: bool = False

    @property
    def key(self) -> int:
        return pine_key(self.episode_id, self.youtube)


# --- addresses of PinePods-served shows ---------------------------------------------------
#
# A served show's subscription address is PinePods' own feed address for that podcast,
# and an episode's address its stream address, both without the key: the iPod keeps
# these, so they must not carry it. iOpenPod adds the key when it opens them.

_FEED_PATH = re.compile(r"^(?P<prefix>.*)/api/feed/(?P<user>[0-9]+)$")
_STREAM_PATH = re.compile(r"^(?P<prefix>.*)/api/data/stream/(?P<episode>[0-9]+)$")


@dataclass(frozen=True, slots=True)
class ServedFeed:
    base: str
    user_id: int
    podcast_id: int


@dataclass(frozen=True, slots=True)
class ServedMedia:
    base: str
    user_id: int
    episode_id: int
    youtube: bool

    @property
    def key(self) -> int:
        return pine_key(self.episode_id, self.youtube)


def served_feed_url(base: str, user_id: int, podcast_id: int) -> str:
    return f"{base}/api/feed/{user_id}?podcast_id={podcast_id}"


def served_media_url(base: str, user_id: int, episode_id: int, youtube: bool) -> str:
    query = {"user_id": user_id, **({"type": "youtube"} if youtube else {})}
    return f"{base}/api/data/stream/{episode_id}?{urlencode(query)}"


def _query(
    url: str,
) -> tuple[str, re.Match[str] | None, re.Match[str] | None, dict[str, list[str]]]:
    normalized = normalize_feed_url(url)
    if not normalized:
        return "", None, None, {}
    parts = urlsplit(normalized)
    origin = f"{parts.scheme}://{parts.netloc}"
    return (
        origin,
        _FEED_PATH.match(parts.path),
        _STREAM_PATH.match(parts.path),
        parse_qs(parts.query, keep_blank_values=True),
    )


def _one_int(query: Mapping[str, list[str]], name: str) -> int:
    values = query.get(name, [])
    return int(values[0]) if len(values) == 1 and values[0].isdigit() else 0


def parse_served_feed(url: str) -> ServedFeed | None:
    origin, feed, _stream, query = _query(url)
    if feed is None or set(query) != {"podcast_id"}:
        return None
    podcast = _one_int(query, "podcast_id")
    user = int(feed["user"])
    if podcast <= 0 or user <= 0:
        return None
    return ServedFeed(origin + feed["prefix"].rstrip("/"), user, podcast)


def parse_served_media(url: str) -> ServedMedia | None:
    origin, _feed, stream, query = _query(url)
    if stream is None or not set(query) <= {"user_id", "type"}:
        return None
    user = _one_int(query, "user_id")
    kind = query.get("type", [""])
    if user <= 0 or len(kind) != 1 or kind[0] not in ("", "youtube"):
        return None
    return ServedMedia(
        origin + stream["prefix"].rstrip("/"),
        user,
        int(stream["episode"]),
        kind[0] == "youtube",
    )


def same_server(base: str, other: str) -> bool:
    return feed_key(base).rstrip("/") == feed_key(other).rstrip("/")


class PinePodsClient:
    def __init__(
        self, url: str, api_key: str, transport: Transport | None = None
    ) -> None:
        base = normalize_base_url(url)
        for suffix in ("/api/data", "/api"):
            if base.casefold().endswith(suffix):
                base = base[: -len(suffix)]
                break
        self.base = base
        self.api_key = api_key.strip()
        self._transport = transport or UrllibTransport()
        self._user_id: int | None = None

    def _call(
        self,
        method: str,
        path: str,
        body: object | None = None,
        *,
        query: Mapping[str, object] | None = None,
    ) -> object:
        if not self.api_key:
            raise ConnectedError("Enter a PinePods API key first.", 401)
        headers = {"Api-Key": self.api_key, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        url = f"{self.base}{path}"
        if query:
            url += "?" + urlencode({k: v for k, v in query.items() if v is not None})
        try:
            response = self._transport.send(
                method, url, headers, data, limit=MAX_JSON_BYTES, timeout=60
            )
        except CancelledError:
            raise
        except ConnectedError as error:
            if error.status in (401, 403):
                raise ConnectedError(
                    "PinePods didn't accept the API key. Check it in PinePods → Settings → API Keys.",
                    error.status,
                ) from None
            raise
        return json_body(response) if response.body.strip() else None

    def user_id(self) -> int:
        """The PinePods user the key belongs to; also checks the address and key."""

        if self._user_id is None:
            data = _object(self._call("GET", "/api/data/get_user"))
            user = _int(data.get("retrieved_id"))
            if user <= 0:
                raise ConnectedError(
                    "PinePods didn't say which user the API key is for."
                )
            self._user_id = user
        return self._user_id

    def username(self) -> str:
        user = self.user_id()
        try:
            data = _object(self._call("GET", f"/api/data/user_details_id/{user}"))
        except ConnectedError:
            return f"user {user}"
        return (
            _str(data.get("Username"))
            or _str(data.get("username"))
            or _str(data.get("Fullname"))
            or f"user {user}"
        )

    def podcasts(self) -> tuple[PinePodcast, ...]:
        data = _object(self._call("GET", f"/api/data/return_pods/{self.user_id()}"))
        rows = _objects(data.get("pods"))
        return tuple(
            PinePodcast(
                _int(row.get("podcastid")),
                _str(row.get("podcastname")) or "Podcast",
                _str(row.get("feedurl")),
                _str(row.get("author")),
                _int(row.get("episodecount")),
                _str(row.get("artworkurl")),
                _str(row.get("description")),
                _str(row.get("websiteurl")),
                bool(row.get("is_youtube")),
            )
            for row in rows
            if _int(row.get("podcastid")) > 0 and _str(row.get("feedurl"))
        )

    def episodes(
        self, podcast_id: int, cancelled: Event | None = None
    ) -> tuple[PineEpisode, ...]:
        found: dict[int, PineEpisode] = {}
        for page in range(_MAX_PAGES):
            if cancelled is not None and cancelled.is_set():
                raise CancelledError
            data = _object(
                self._call(
                    "GET",
                    "/api/data/podcast_episodes",
                    query={
                        "user_id": self.user_id(),
                        "podcast_id": podcast_id,
                        "limit": _PAGE,
                        "offset": page * _PAGE,
                    },
                )
            )
            rows = _objects(data.get("episodes"))
            for row in rows:
                episode = _int(_get(row, "episodeid"))
                if episode <= 0:
                    continue
                found[pine_key(episode, bool(row.get("is_youtube")))] = PineEpisode(
                    episode,
                    _str(_get(row, "episodetitle")),
                    _str(_get(row, "episodeurl")),
                    _timestamp(_get(row, "episodepubdate")),
                    _int(_get(row, "episodeduration")),
                    _int(_get(row, "listenduration")),
                    bool(_get(row, "completed")),
                    bool(row.get("is_youtube")),
                    _str(_get(row, "episodedescription")),
                    _str(_get(row, "episodeartwork")),
                )
            total = _int(data.get("total"))
            if not rows or len(rows) < _PAGE or (total and len(found) >= total):
                break
        return tuple(found.values())

    def send_progress(
        self, updates: Iterable[ProgressPush], *, now_ms: int | None = None
    ) -> dict[int, PineResult]:
        """Send iPod positions; PinePods keeps whichever was observed last."""

        pending = list(updates)
        results: dict[int, PineResult] = {}
        for start in range(0, len(pending), _MAX_UPDATES):
            sent = now_ms if now_ms is not None else int(time.time() * 1000)
            data = _object(
                self._call(
                    "POST",
                    "/api/data/progress",
                    {
                        "sent_at": sent,
                        "client": "ipod",
                        "updates": [
                            {
                                "episode_id": push.episode_id,
                                "is_youtube": push.youtube,
                                "position": push.position_s,
                                "at": push.observed_ms,
                                "listened": push.listened_s,
                                "duration": push.duration_s or None,
                                "finished": push.finished,
                                "downloaded": True,
                            }
                            for push in pending[start : start + _MAX_UPDATES]
                        ],
                    },
                )
            )
            for row in _objects(data.get("results")):
                result = PineResult(
                    _int(row.get("episode_id")),
                    bool(row.get("found")),
                    bool(row.get("applied")),
                    _int(row.get("position")),
                    bool(row.get("completed")),
                    bool(row.get("is_youtube")),
                )
                results[result.key] = result
        return results

    def request_download(self, episode_id: int, youtube: bool) -> None:
        """Ask PinePods to fetch an episode to its own storage, in the background."""

        self._call(
            "POST",
            "/api/data/download_podcast",
            {
                "episode_id": episode_id,
                "user_id": self.user_id(),
                "is_youtube": youtube,
            },
        )


# --- planning ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProgressPush:
    title: str
    episode_id: int
    track_id: int
    position_s: int
    observed_ms: int
    finished: bool
    listened_s: int
    duration_s: int
    youtube: bool = False

    @property
    def key(self) -> int:
        return pine_key(self.episode_id, self.youtube)


@dataclass(frozen=True, slots=True)
class ProgressPull:
    title: str
    episode_id: int
    track_id: int
    position_s: int
    completed: bool
    edits: tuple[tuple[str, FieldValue], ...]
    youtube: bool = False

    @property
    def key(self) -> int:
        return pine_key(self.episode_id, self.youtube)


@dataclass(frozen=True, slots=True)
class ListenedMark:
    """An episode finished in PinePods that iOpenPod hasn't counted as listened."""

    title: str
    subscription_id: str
    episode_id: str


@dataclass(frozen=True, slots=True)
class PodcastProgressPlan:
    pushes: tuple[ProgressPush, ...] = ()
    pulls: tuple[ProgressPull, ...] = ()
    listened: tuple[ListenedMark, ...] = ()
    unchanged: int = 0
    unmatched: int = 0
    marks: tuple[PodcastMark, ...] = ()  # for episodes already in step
    # The matched iPod state, by ``pine_key``, to make marks after pushes or pulls.
    tracks: dict[int, tuple[int, int, int]] = field(
        default_factory=dict[int, tuple[int, int, int]]
    )


def _day(timestamp: int) -> int:
    return timestamp // _DAY if timestamp > 0 else -1


def _media_key(value: str) -> str:
    """A media URL compared without its scheme: feeds move between http and https."""

    normalized = normalize_media_url(value)
    return normalized.split("://", 1)[-1] if normalized else ""


def feed_key(value: str) -> str:
    normalized = normalize_feed_url(value)
    return normalized.split("://", 1)[-1] if normalized else ""


def _title_key(value: str) -> str:
    return " ".join(value.casefold().split())


def match_episodes(
    snapshot: PodcastSnapshot,
    pine: Mapping[str, tuple[PineEpisode, ...]],
) -> list[tuple[str, PodcastEpisode, PineEpisode]]:
    """Pair iOpenPod episodes with PinePods episodes of the same feed.

    ``pine`` is keyed by the subscription's ``feed_key``. Episodes PinePods serves
    carry its episode id; others match by media URL, then title and day of
    publication (a day either side, for time zones). Each PinePods episode is used
    once.
    """

    pairs: list[tuple[str, PodcastEpisode, PineEpisode]] = []
    for subscription in snapshot.subscriptions:
        episodes = pine.get(feed_key(subscription.feed_url))
        if not episodes:
            continue
        by_url: dict[str, PineEpisode] = {}
        by_title: dict[str, list[PineEpisode]] = {}
        by_key = {episode.key: episode for episode in episodes}
        for episode in episodes:
            key = _media_key(episode.url)
            if key:
                by_url.setdefault(key, episode)
            by_title.setdefault(_title_key(episode.title), []).append(episode)
        used: set[int] = set()
        for local in subscription.episodes:
            chosen: PineEpisode | None = None
            served = parse_served_media(local.enclosure_url)
            if served is not None:
                chosen = by_key.get(served.key)
                if chosen is None or chosen.key in used:
                    continue
            key = _media_key(local.enclosure_url)
            if chosen is None and key:
                chosen = by_url.get(key)
            if chosen is None or chosen.key in used:
                chosen = next(
                    (
                        candidate
                        for candidate in by_title.get(_title_key(local.title), ())
                        if candidate.key not in used
                        and (
                            not local.published_at
                            or not candidate.published
                            or abs(_day(candidate.published) - _day(local.published_at))
                            <= 1
                        )
                    ),
                    None,
                )
            if chosen is None:
                continue
            used.add(chosen.key)
            pairs.append((subscription.subscription_id, local, chosen))
    return pairs


def plan_progress(
    snapshot: PodcastSnapshot,
    tracks: Iterable[Track],
    pine: Mapping[str, tuple[PineEpisode, ...]],
    marks: Mapping[int, PodcastMark],
    *,
    pull: bool = True,
) -> PodcastProgressPlan:
    """Decide which side moves for each matched episode.

    The iPod moves PinePods when it played the episode since the last exchange
    (PinePods still keeps whichever position was observed last). PinePods moves the
    iPod when only PinePods changed since then. ``pull=False`` plans only what the
    iPod sends, as before each Sync.
    """

    by_id = {track.track_id: track for track in tracks}
    pushes: list[ProgressPush] = []
    pulls: list[ProgressPull] = []
    listened: list[ListenedMark] = []
    agreed: list[PodcastMark] = []
    states: dict[int, tuple[int, int, int]] = {}
    unchanged = 0
    pairs = match_episodes(snapshot, pine)
    for subscription_id, local, remote in pairs:
        track = by_id.get(local.track_id) if local.track_id is not None else None
        mark = marks.get(remote.key)
        if track is None:
            # Not on the iPod: only a finish in PinePods matters, so automatic
            # podcast sync skips what was already heard elsewhere.
            if (
                pull
                and remote.completed
                and not local.listened
                and local.listened_override is None
            ):
                listened.append(
                    ListenedMark(
                        local.title or remote.title, subscription_id, local.episode_id
                    )
                )
            else:
                unchanged += 1
            continue
        position = track.metadata.bookmark_time_ms
        plays = track.play_count
        last_played = track.metadata.last_played
        states[remote.key] = (position, plays, last_played)
        played_since = (
            last_played > mark.ipod_last_played or plays > mark.ipod_plays
            if mark is not None
            else last_played > 0 or plays > 0
        )
        pine_changed = (
            remote.position_s != mark.position_s or remote.completed != mark.completed
            if mark is not None
            else remote.position_s > 0 or remote.completed
        )
        title = local.title or remote.title
        if played_since:
            finished = plays > (mark.ipod_plays if mark is not None else 0)
            heard_from = mark.ipod_position_ms if mark is not None else 0
            pushes.append(
                ProgressPush(
                    title,
                    remote.episode_id,
                    track.track_id,
                    0 if finished else position // 1000,
                    (last_played or int(time.time())) * 1000,
                    finished,
                    max(0, (position - heard_from) // 1000),
                    remote.duration_s or track.length_ms // 1000,
                    remote.youtube,
                )
            )
            continue
        if pull and pine_changed:
            edits = _pull_edits(track, remote.position_s, remote.completed)
            if edits:
                pulls.append(
                    ProgressPull(
                        title,
                        remote.episode_id,
                        track.track_id,
                        remote.position_s,
                        remote.completed,
                        edits,
                        remote.youtube,
                    )
                )
                continue
        unchanged += 1
        if pine_changed and not pull:
            continue  # PinePods moved: left for Sync Progress Now, not agreed
        if mark is None or pine_changed:
            agreed.append(
                PodcastMark(
                    remote.key,
                    position,
                    plays,
                    last_played,
                    remote.position_s,
                    remote.completed,
                )
            )
    episode_count = sum(len(s.episodes) for s in snapshot.subscriptions)
    return PodcastProgressPlan(
        tuple(pushes),
        tuple(pulls),
        tuple(listened),
        unchanged,
        episode_count - len(pairs),
        tuple(agreed),
        states,
    )


def _pull_edits(
    track: Track, position_s: int, completed: bool
) -> tuple[tuple[str, FieldValue], ...]:
    if completed:
        edits: list[tuple[str, FieldValue]] = []
        if not track.metadata.played:
            edits.append(("metadata.played", True))
        if track.metadata.bookmark_time_ms:
            edits.append(("metadata.bookmark_time_ms", 0))
        return tuple(edits)
    target = max(0, position_s) * 1000
    if track.length_ms:
        target = min(target, track.length_ms)
    if abs(target - track.metadata.bookmark_time_ms) < 1000:
        return ()
    return (("metadata.bookmark_time_ms", target),)


def pull_for_result(
    push: ProgressPush, result: PineResult, track: Track | None
) -> ProgressPull | None:
    """When PinePods kept a newer position than the iPod sent, bring it over."""

    if track is None or not result.found or result.applied:
        return None
    edits = _pull_edits(track, result.position_s, result.completed)
    if not edits:
        return None
    return ProgressPull(
        push.title,
        push.episode_id,
        push.track_id,
        result.position_s,
        result.completed,
        edits,
        push.youtube,
    )


def marks_after(
    plan: PodcastProgressPlan,
    results: Mapping[int, PineResult],
    pulled: Iterable[ProgressPull],
) -> tuple[PodcastMark, ...]:
    """The episodes now in step: agreed ones, pushes PinePods kept, applied pulls."""

    kept = {mark.episode_id: mark for mark in plan.marks}
    for push in plan.pushes:
        result = results.get(push.key)
        if result is None or not result.found or not result.applied:
            continue
        position, plays, last_played = plan.tracks.get(push.key, (0, 0, 0))
        kept[push.key] = PodcastMark(
            push.key,
            position,
            plays,
            last_played,
            result.position_s,
            result.completed,
        )
    for pull in pulled:
        _position, plays, last_played = plan.tracks.get(pull.key, (0, 0, 0))
        kept[pull.key] = PodcastMark(
            pull.key,
            0 if pull.completed else pull.position_s * 1000,
            plays,
            last_played,
            pull.position_s,
            pull.completed,
        )
    return tuple(kept[k] for k in sorted(kept))


__all__ = [
    "ListenedMark",
    "PineEpisode",
    "PinePodcast",
    "PinePodsClient",
    "PineResult",
    "PodcastMark",
    "PodcastProgressPlan",
    "ProgressPull",
    "ProgressPush",
    "feed_key",
    "is_youtube_feed",
    "marks_after",
    "match_episodes",
    "plan_progress",
    "pull_for_result",
]

"""PinePods serves its shows' episodes, YouTube channels included, to iPod podcast sync.

A served show's subscription address is ``served_feed_url`` and each episode's
``served_media_url``: addresses on the PinePods server without the key, which stay on
the iPod. ``PinePodsPodcasts`` is the podcast service (``podcasts.services``) that
lists their episodes through the API and opens the media with the key from the
vault:

* PinePods' stream address serves what it has stored: episodes it downloaded, local
  media, and the YouTube videos it fetched with yt-dlp.
* Other podcast episodes come from ``/api/episodes/{id}/download``: PinePods fetches
  them from the publisher, with any login it keeps for that feed.
* A YouTube video PinePods hasn't fetched yet is requested from it, and iOpenPod waits
  while PinePods gets it from YouTube.
"""

from __future__ import annotations

import html
import re
import time
from typing import TYPE_CHECKING, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from whenever import Instant

from iOpenPod.app.podcasts.errors import PodcastFeedError
from iOpenPod.app.podcasts.identity import (
    episode_identity,
    normalize_feed_url,
    subscription_identity,
)
from iOpenPod.app.podcasts.models import (
    PodcastEpisode,
    PodcastSubscription,
    SubscriptionSource,
)

from .http import CancelledError, ConnectedError
from .pinepods import (
    PineEpisode,
    PinePodcast,
    PinePodsClient,
    ServedMedia,
    parse_served_feed,
    parse_served_media,
    same_server,
    served_media_url,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from http.client import HTTPMessage, HTTPResponse
    from typing import IO

_USER_AGENT = "iOpenPod/2 PinePods"
# How long to wait for PinePods to fetch a YouTube video, and how often to look.
YOUTUBE_WAIT_SECONDS = 20 * 60
YOUTUBE_POLL_SECONDS = 5


class _NoRedirects(HTTPRedirectHandler):
    """The key is in the request: never carry it to another address."""

    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        raise PodcastFeedError(
            "PinePods sent the episode somewhere else; it wasn't followed."
        )


def _open(request: Request, timeout: int) -> HTTPResponse:
    return cast(
        "HTTPResponse", build_opener(_NoRedirects()).open(request, timeout=timeout)
    )


def _plain(value: str) -> str:
    text = re.sub(r"<(br|/p|/div|/li)\b[^>]*>", "\n", value, flags=re.IGNORECASE)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return "\n".join(" ".join(line.split()) for line in text.splitlines()).strip()


def _web_url(value: str) -> str:
    return value if normalize_feed_url(value) else ""


def served_episode(
    base: str, user_id: int, show: PinePodcast, episode: PineEpisode
) -> PodcastEpisode:
    url = served_media_url(base, user_id, episode.episode_id, episode.youtube)
    kind = "youtube" if episode.youtube else "episode"
    guid = f"pinepods:{kind}:{episode.episode_id}"
    return PodcastEpisode(
        episode_identity(
            enclosure_url=url,
            guid=guid,
            title=episode.title,
            published_at=episode.published,
        ),
        guid=guid,
        title=episode.title,
        description=_plain(episode.description),
        enclosure_url=url,
        published_at=episode.published,
        duration_seconds=max(0, episode.duration_s),
        author=show.author,
        artwork_url=_web_url(episode.artwork_url),
        website_url=_web_url(episode.url) if episode.youtube else "",
    )


class PinePodsPodcasts:
    """The podcast service for shows PinePods serves (see the module notes)."""

    def __init__(
        self,
        client: Callable[[], PinePodsClient | None],
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        opener: Callable[[Request, int], HTTPResponse] = _open,
    ) -> None:
        self._client = client
        self._sleep = sleep
        self._clock = clock
        self._opener = opener

    def owns_feed(self, feed_url: str) -> bool:
        return parse_served_feed(feed_url) is not None

    def owns_media(self, media_url: str) -> bool:
        return parse_served_media(media_url) is not None

    def _connected(self, base: str, user_id: int) -> PinePodsClient:
        client = self._client()
        host = urlsplit(base).netloc
        if client is None or not same_server(client.base, base):
            raise PodcastFeedError(
                f"This podcast comes from PinePods at {host}. Connect to that server on the PinePods page."
            )
        try:
            if client.user_id() != user_id:
                raise PodcastFeedError(
                    f"This podcast belongs to another PinePods user at {host}. Connect with that user's API key on the PinePods page."
                )
        except ConnectedError as error:
            raise PodcastFeedError(f"PinePods: {error}") from None
        return client

    def fetch(self, feed_url: str) -> PodcastSubscription:
        served = parse_served_feed(feed_url)
        if served is None:
            raise PodcastFeedError("This isn't a PinePods podcast address.")
        client = self._connected(served.base, served.user_id)
        try:
            show = next(
                (p for p in client.podcasts() if p.podcast_id == served.podcast_id),
                None,
            )
            if show is None:
                raise PodcastFeedError(
                    "PinePods no longer has this podcast. Remove it on the Podcasts page, or add it in PinePods again."
                )
            episodes = client.episodes(show.podcast_id)
        except (ConnectedError, CancelledError) as error:
            raise PodcastFeedError(f"PinePods: {error}") from None
        items = {
            item.episode_id: item
            for item in (
                served_episode(served.base, served.user_id, show, episode)
                for episode in episodes
            )
        }
        if not items:
            raise PodcastFeedError(
                "PinePods has no episodes of this podcast yet."
                if not show.youtube
                else "PinePods has no videos of this channel yet."
            )
        normalized = normalize_feed_url(feed_url)
        return PodcastSubscription(
            subscription_identity(normalized, show.title, show.author),
            normalized,
            show.title,
            SubscriptionSource.USER,
            author=show.author,
            description=_plain(show.description),
            artwork_url=_web_url(show.artwork_url),
            website_url=_web_url(show.website_url),
            category="YouTube" if show.youtube else "",
            last_refreshed=Instant.now().timestamp(),
            episodes=tuple(
                sorted(items.values(), key=lambda e: (-e.published_at, e.episode_id))
            ),
        )

    # --- media --------------------------------------------------------------------------

    def _stream(self, client: PinePodsClient, media: ServedMedia) -> Request:
        query: dict[str, object] = {"api_key": client.api_key, "user_id": media.user_id}
        if media.youtube:
            query["type"] = "youtube"
        return self._request(
            f"{media.base}/api/data/stream/{media.episode_id}?{urlencode(query)}"
        )

    @staticmethod
    def _request(url: str, headers: dict[str, str] | None = None) -> Request:
        return Request(
            url,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "audio/*, video/*, application/octet-stream",
                "Accept-Encoding": "identity",
                **(headers or {}),
            },
        )

    def _try(self, request: Request, timeout: int) -> HTTPResponse | None:
        """The response, or None when PinePods hasn't got the file."""

        try:
            return self._opener(request, timeout)
        except HTTPError as error:
            status = error.code
            error.close()
            if status == 404:
                return None
            if status in (401, 403):
                raise PodcastFeedError(
                    "PinePods didn't let iOpenPod have this episode. Check the API key on the PinePods page."
                ) from None
            raise PodcastFeedError(
                f"PinePods couldn't supply this episode (HTTP {status}). Try again later."
            ) from None
        except (URLError, TimeoutError, OSError):
            raise PodcastFeedError(
                "Couldn't reach PinePods. Check your connection and try again."
            ) from None

    def open_media(
        self, media_url: str, *, timeout: int, checkpoint: Callable[[], None]
    ) -> HTTPResponse:
        media = parse_served_media(media_url)
        if media is None:
            raise PodcastFeedError("This isn't a PinePods episode address.")
        client = self._connected(media.base, media.user_id)
        checkpoint()
        response = self._try(self._stream(client, media), timeout)
        if response is not None:
            return response
        if not media.youtube:
            # Not stored on the server: PinePods fetches it from the publisher.
            response = self._try(
                self._request(
                    f"{media.base}/api/episodes/{media.episode_id}/download",
                    {"Api-Key": client.api_key},
                ),
                timeout,
            )
            if response is None:
                raise PodcastFeedError("PinePods no longer has this episode.")
            return response
        try:
            client.request_download(media.episode_id, youtube=True)
        except ConnectedError as error:
            if error.status == 403:
                raise PodcastFeedError(
                    "PinePods hasn't got this video, and downloads to the PinePods server are turned off."
                ) from None
            raise PodcastFeedError(f"PinePods: {error}") from None
        deadline = self._clock() + YOUTUBE_WAIT_SECONDS
        while self._clock() < deadline:
            for _ in range(YOUTUBE_POLL_SECONDS):
                checkpoint()
                self._sleep(1)
            response = self._try(self._stream(client, media), timeout)
            if response is not None:
                return response
        raise PodcastFeedError(
            "PinePods is still getting this video from YouTube. It will come at a later Sync."
        )


__all__ = ["PinePodsPodcasts", "served_episode"]

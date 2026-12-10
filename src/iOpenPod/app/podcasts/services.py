"""Podcast servers that supply a show's episodes and media themselves.

A media server such as PinePods can stand in for a publisher's RSS feed: its
subscriptions use an address on that server, with no key in it, and the
server's client lists the episodes and opens the media with the key kept on
this computer. Everything after that (slots, listened clearing, the Podcasts
menu) is ordinary podcast sync.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable
    from http.client import HTTPResponse

    from iOpenPod.app.podcasts.models import PodcastSubscription


class PodcastService(Protocol):
    def owns_feed(self, feed_url: str) -> bool:
        """Whether this subscription address belongs to the server."""
        ...

    def owns_media(self, media_url: str) -> bool:
        """Whether this episode address belongs to the server."""
        ...

    def fetch(self, feed_url: str) -> PodcastSubscription:
        """The show and its episodes; raises ``PodcastFeedError``."""
        ...

    def open_media(
        self, media_url: str, *, timeout: int, checkpoint: Callable[[], None]
    ) -> HTTPResponse:
        """Open the episode's media; may wait while the server prepares it."""
        ...


__all__ = ["PodcastService"]

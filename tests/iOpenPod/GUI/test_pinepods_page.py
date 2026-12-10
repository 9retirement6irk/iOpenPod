"""The PinePods page: connect, add podcasts to the iPod, and exchange progress."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QMessageBox, QPushButton
from tests.iOpenPod.app.connected.test_pinepods import (
    BASE,
    KEY,
    NOW,
    PineServer,
    pine_controller,
    snapshot,
    track,
)
from tests.iOpenPod.app.test_library_write_controller import wait_for
from tests.iOpenPod.GUI.application_shell_test_support import APPLICATION

from iOpenPod.GUI.pages.connected_pages import PinePodsPage

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from iOpenPod.app.podcasts.controller import PodcastController


class _Podcasts(QObject):
    changed = Signal()
    feedsSubscribed = Signal(int, object)

    def __init__(self) -> None:
        super().__init__()
        self.can_edit = True
        self.snapshot = snapshot(1, 2)
        self.subscribed: list[tuple[str, ...]] = []
        self.listened: list[tuple[tuple[str, str], ...]] = []

    def subscribe_feeds(self, feeds: Any) -> None:
        self.subscribed.append(tuple(feeds))

    def mark_listened_selection(self, identities: Any, listened: bool) -> None:
        assert listened
        self.listened.append(tuple(identities))


def labels(page: PinePodsPage) -> list[str]:
    return [label.text() for label in page.findChildren(QLabel)]


def test_connect_add_podcasts_and_exchange_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = PineServer()
    controller = pine_controller(tmp_path, monkeypatch, server)
    podcasts = _Podcasts()
    workspace = MagicMock()
    workspace.tracks = (
        track(1, bookmark=95_000, last_played=NOW - 60),
        track(2, bookmark=0),
    )
    page = PinePodsPage(controller, workspace, cast("PodcastController", podcasts))
    monkeypatch.setattr(
        "iOpenPod.GUI.pages.connected_pages.QMessageBox.exec",
        lambda _box: QMessageBox.StandardButton.Ok,
    )
    try:
        add = page.findChild(QPushButton, "pinepodsSubscribe")
        exchange = page.findChild(QPushButton, "pinepodsSyncProgress")
        assert add is not None and exchange is not None
        assert not add.isEnabled() and not exchange.isEnabled()

        address = page.findChild(QLineEdit, "pinepodsAddress")
        key = page.findChild(QLineEdit, "pinepodsKey")
        assert address is not None and key is not None
        address.setText(BASE)
        key.setText(KEY)
        button = page.findChild(QPushButton, "pinepodsConnect")
        assert button is not None
        button.click()
        assert key.text() == ""
        wait_for(lambda: not controller.busy)
        APPLICATION.processEvents()
        assert "Connected as will" in labels(page)
        assert add.isEnabled() and exchange.isEnabled()

        # The show already on the iPod from its publisher's feed stays as it is;
        # the YouTube channel is added at its PinePods address, without the key.
        add.click()
        wait_for(lambda: not controller.busy)
        APPLICATION.processEvents()
        assert podcasts.subscribed == [(f"{BASE}/api/feed/7?podcast_id=2",)]
        podcasts.feedsSubscribed.emit(1, ())
        assert any("Added 1 podcasts" in text for text in labels(page))
        assert any(
            "1 were already on this iPod from their publishers' feeds" in text
            for text in labels(page)
        )

        exchange.click()
        for _ in range(3):
            wait_for(lambda: not controller.busy)
            APPLICATION.processEvents()
        # iPod episode 1 went to PinePods; PinePods' 10:00 for episode 2 came back;
        # episode 3, finished in PinePods and not on the iPod, counts as heard.
        assert server.stored[101][0] == 95
        (call,) = workspace.apply_track_edits.call_args_list
        (update,) = call.args[0]
        assert update.track_id == 2
        assert [(e.field, e.value) for e in update.edits] == [
            ("metadata.bookmark_time_ms", 600_000)
        ]
        assert podcasts.listened == [(("show", "e3"),)]
        assert {m.episode_id for m in controller.config.pinepods.marks} == {101, 102}
        assert any("Sent 1 positions to PinePods" in t for t in labels(page))
    finally:
        page.close()
        controller.shutdown()
        APPLICATION.processEvents()

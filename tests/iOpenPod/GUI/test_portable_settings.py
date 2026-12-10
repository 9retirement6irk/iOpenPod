"""Settings → Sync offers carrying Connected settings on the iPod."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QInputDialog, QMessageBox
from tests.iOpenPod.GUI.application_shell_test_support import APPLICATION

from iOpenPod.app.connected.portable import PortableState, PortableStatus
from iOpenPod.GUI.widgets.portable_settings import PortableSettings
from iOpenPod.GUI.widgets.themed_buttons import ActionButton

if TYPE_CHECKING:
    import pytest


class Controller(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.status = PortableStatus(PortableState.UNAVAILABLE)
        self.busy = False
        self.calls: list[tuple[str, str]] = []

    def enable(self, pin: str) -> bool:
        self.calls.append(("enable", pin))
        return True

    def unlock(self, pin: str) -> bool:
        self.calls.append(("unlock", pin))
        return True

    def disable(self) -> bool:
        self.calls.append(("disable", ""))
        return True


def buttons(widget: PortableSettings) -> dict[str, ActionButton]:
    return {
        name: widget.findChild(ActionButton, name)  # type: ignore[misc]
        for name in ("portableTurnOn", "portableUnlock", "portableTurnOff")
    }


def shown(widget: PortableSettings) -> set[str]:
    return {name for name, b in buttons(widget).items() if not b.isHidden()}


def test_each_state_offers_its_action_and_pins_are_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller = Controller()
    widget = PortableSettings(controller)  # type: ignore[arg-type]
    try:
        assert shown(widget) == set()
        controller.status = PortableStatus(PortableState.OFF)
        controller.changed.emit()
        assert shown(widget) == {"portableTurnOn"}

        answers = iter([("123456", True), ("123457", True)])
        monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: next(answers))
        warnings: list[Any] = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **_k: warnings.append(a[2])
        )
        buttons(widget)["portableTurnOn"].click()
        assert controller.calls == [] and "don't match" in warnings[-1]

        answers = iter([("12345", True)])
        buttons(widget)["portableTurnOn"].click()
        assert controller.calls == [] and "at least 6" in warnings[-1]

        answers = iter([("246810", True), ("246810", True)])
        buttons(widget)["portableTurnOn"].click()
        assert controller.calls == [("enable", "246810")]

        controller.status = PortableStatus(PortableState.LOCKED, "id", 1_700_000_000)
        controller.changed.emit()
        assert shown(widget) == {"portableUnlock", "portableTurnOff"}
        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *_a, **_k: QMessageBox.StandardButton.Yes,
        )
        answers = iter([("246810", True)])
        buttons(widget)["portableUnlock"].click()
        assert controller.calls[-1] == ("unlock", "246810")

        controller.status = PortableStatus(PortableState.ON, "id", 1_700_000_000)
        controller.busy = True
        controller.changed.emit()
        assert shown(widget) == {"portableTurnOff"}
        assert not buttons(widget)["portableTurnOff"].isEnabled()
        controller.busy = False
        controller.changed.emit()
        buttons(widget)["portableTurnOff"].click()
        assert controller.calls[-1] == ("disable", "")
    finally:
        widget.deleteLater()
        APPLICATION.processEvents()

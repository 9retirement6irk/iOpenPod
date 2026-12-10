"""Settings → Sync: Connected settings and accounts that travel with the iPod."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QDateTime, QEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from iOpenPod.app.connected.portable import MIN_PIN_LENGTH, PortableState
from iOpenPod.GUI.presentation.theme.tokens import LAYOUT
from iOpenPod.GUI.widgets.setting_group import SettingGroup, SettingRow
from iOpenPod.GUI.widgets.themed_buttons import ActionButton

if TYPE_CHECKING:
    from iOpenPod.app.connected.portable_controller import PortableSettingsController


class PortableSettings(QWidget):
    def __init__(
        self, controller: PortableSettingsController, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._title = QLabel(self)
        self._title.setObjectName("sectionTitle")
        buttons = QWidget(self)
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        self._turn_on = ActionButton(parent=buttons)
        self._turn_on.setObjectName("portableTurnOn")
        self._unlock = ActionButton(parent=buttons)
        self._unlock.setObjectName("portableUnlock")
        self._turn_off = ActionButton(parent=buttons)
        self._turn_off.setObjectName("portableTurnOff")
        for button in (self._turn_on, self._unlock, self._turn_off):
            row.addWidget(button)
        self._row = SettingRow("", "", buttons, self)
        group = SettingGroup(self)
        group.setMaximumWidth(960)
        group.add_row(self._row)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(LAYOUT.space_xs)
        layout.addWidget(self._title)
        layout.addWidget(group)
        self._turn_on.clicked.connect(self._enable)
        self._unlock.clicked.connect(self._enter_pin)
        self._turn_off.clicked.connect(self._disable)
        controller.changed.connect(self._refresh)
        self.retranslate_ui()

    def _pin(self, prompt: str) -> str | None:
        pin, ok = QInputDialog.getText(
            self,
            self.tr("Connected settings on this iPod"),
            prompt,
            QLineEdit.EchoMode.Password,
        )
        return pin.strip() if ok else None

    def _enable(self) -> None:
        pin = self._pin(
            self.tr(
                "Choose a PIN of at least {count} characters. You'll enter it on each computer you sync this iPod with. A longer one is harder to guess if the iPod is lost."
            ).format(count=MIN_PIN_LENGTH)
        )
        if pin is None:
            return
        if len(pin) < MIN_PIN_LENGTH:
            QMessageBox.warning(
                self,
                self.tr("Connected settings on this iPod"),
                self.tr("Use a PIN of at least {count} characters.").format(
                    count=MIN_PIN_LENGTH
                ),
            )
            return
        again = self._pin(self.tr("Enter the PIN again."))
        if again is None:
            return
        if again != pin:
            QMessageBox.warning(
                self,
                self.tr("Connected settings on this iPod"),
                self.tr("The two PINs don't match."),
            )
            return
        self._controller.enable(pin)

    def _enter_pin(self) -> None:
        answer = QMessageBox.question(
            self,
            self.tr("Use this iPod's Connected settings?"),
            self.tr(
                "The iPod's Connected Sources, their sign-ins and progress records, and its Last.fm and ListenBrainz accounts replace this computer's. Where Connected files are kept, Plex path mappings, the download cache and uploaded calendar and contact files stay as they are."
            ),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        pin = self._pin(self.tr("Enter the PIN for this iPod's Connected settings."))
        if pin:
            self._controller.unlock(pin)

    def _disable(self) -> None:
        answer = QMessageBox.question(
            self,
            self.tr("Remove Connected settings from this iPod?"),
            self.tr(
                "The sealed copy on the iPod is deleted. Every computer keeps the settings it has now, and they stop following each other."
            ),
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._controller.disable()

    def _refresh(self) -> None:
        status = self._controller.status
        state = status.state
        busy = self._controller.busy
        saved = (
            QDateTime.fromSecsSinceEpoch(status.saved_at).toString("yyyy-MM-dd hh:mm")
            if status.saved_at
            else ""
        )
        detail = {
            PortableState.UNAVAILABLE: self.tr(
                "Connect an iPod to carry your Connected Sources (Plex, Immich, Memos, Grimmory, BookOrbit, PinePods and calendar links, with their sign-ins and progress records) and your Last.fm and ListenBrainz accounts on it, sealed with a PIN, so another computer can use them."
            ),
            PortableState.OFF: self.tr(
                "Off. Turn it on to carry your Connected Sources (with their sign-ins and progress records) and your Last.fm and ListenBrainz accounts on this iPod, encrypted with a PIN you choose. Another computer then needs only the PIN."
            ),
            PortableState.LOCKED: self.tr(
                "This iPod carries Connected settings from another computer (saved {date}). Enter their PIN to use them here."
            ).format(date=saved),
            PortableState.ON: self.tr(
                "On. This computer and the iPod keep each other up to date; changes made on another computer arrive when you connect the iPod here. Last saved {date}."
            ).format(date=saved),
            PortableState.UNREADABLE: status.message,
        }[state]
        self._row.set_copy(self.tr("Carry Connected settings on this iPod"), detail)
        self._turn_on.setVisible(state is PortableState.OFF)
        self._unlock.setVisible(state is PortableState.LOCKED)
        self._turn_off.setVisible(
            state in (PortableState.ON, PortableState.LOCKED, PortableState.UNREADABLE)
        )
        for button in (self._turn_on, self._unlock, self._turn_off):
            button.setEnabled(not busy)

    def retranslate_ui(self) -> None:
        self._title.setText(self.tr("Settings that travel with the iPod"))
        self._turn_on.setText(self.tr("Turn On…"))
        self._unlock.setText(self.tr("Enter PIN…"))
        self._turn_off.setText(self.tr("Turn Off…"))
        self._refresh()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)


__all__ = ["PortableSettings"]

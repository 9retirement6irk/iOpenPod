"""Keep Connected settings and accounts in step with the iPod's sealed copy (ADR-0909).

The rules live in ``portable``; this controller supplies them with the Active iPod's
document, this computer's settings (its parts), and the OS vault, on a worker thread
for device access and key derivation, and on the GUI thread for applying settings.

A check runs when an iPod becomes active and when this computer's settings change
(debounced, and only if they really changed since the last check), never while the
iPod is busy with something else.
"""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import (
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
    SignalInstance,
)

from iOpenPod.app.connected.portable import (
    KDF_N,
    KeyStore,
    PortableError,
    PortablePart,
    PortablePlan,
    PortableState,
    PortableStatus,
    SystemKeyStore,
    digests,
    parse,
    plan_enable,
    plan_reconcile,
    plan_unlock,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from iOpenPod.app.device_controller import DeviceController
    from iOpenPod.app.models.device import ActiveIPod
    from iOpenPod.app.services.device_coordinator import DeviceCoordinator
    from storage import FileFingerprint

_LOGGER = logging.getLogger(__name__)
_LABELS = {"connected": "Connected Sources", "scrobbling": "scrobbling accounts"}


class _Signals(QObject):
    done = Signal(object, object, bool)  # value, error text, a PortableError?


class _Work(QRunnable):
    def __init__(self, action: Callable[[], object]) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.signals = _Signals()
        self._action = action

    def run(self) -> None:
        try:
            value = self._action()
        except PortableError as error:
            self.signals.done.emit(None, str(error), True)
        except Exception as error:
            _LOGGER.warning("Connected settings on the iPod: %s", error, exc_info=True)
            self.signals.done.emit(None, str(error) or type(error).__name__, False)
        else:
            self.signals.done.emit(value, "", False)


class PortableSettingsController(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(
        self,
        devices: DeviceController,
        coordinator: DeviceCoordinator,
        parts: Mapping[str, PortablePart],
        parent: QObject | None = None,
        *,
        keys: KeyStore | None = None,
        kdf_n: int = KDF_N,
        debounce_ms: int = 1500,
    ) -> None:
        super().__init__(parent)
        self._devices = devices
        self._coordinator = coordinator
        self._parts = dict(parts)
        self._keys = keys or SystemKeyStore()
        self._kdf_n = kdf_n
        self._status = PortableStatus(PortableState.UNAVAILABLE)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._work: _Work | None = None
        self._then: Callable[[object], None] | None = None
        self._checked: tuple[str, dict[str, str]] | None = None
        self._pending = False
        self._exclusive = False
        self._quiet = False
        self._closed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self._check_if_changed)
        devices.activeIPodChanged.connect(self._active_changed)
        devices.busyChanged.connect(self._busy_changed)

    # --- state ---------------------------------------------------------------------------

    @property
    def status(self) -> PortableStatus:
        return self._status

    @property
    def busy(self) -> bool:
        return self._work is not None

    def watch(self, signal: SignalInstance) -> None:
        """Check again after ``signal`` (a part's ``changed``) settles."""

        signal.connect(self.local_changed)

    def local_changed(self) -> None:
        if self._status.state is PortableState.ON:
            self._timer.start()

    def _exports(self) -> dict[str, object]:
        return {name: part.portable_export() for name, part in self._parts.items()}

    def _set_status(self, value: PortableStatus) -> None:
        self._status = value
        self.changed.emit()

    def _active_changed(self, active: object) -> None:
        self._checked = None
        if active is None:
            self._set_status(PortableStatus(PortableState.UNAVAILABLE))
            return
        self.check()

    def _busy_changed(self, busy: bool) -> None:
        if not busy and self._pending:
            self._pending = False
            QTimer.singleShot(0, self.check)

    def _check_if_changed(self) -> None:
        if self._checked is not None and self._status.state is PortableState.ON:
            document_id, seen = self._checked
            if (
                document_id == self._status.document_id
                and digests(self._exports()) == seen
            ):
                return
        self.check()

    # --- running work --------------------------------------------------------------------

    def _start(
        self,
        action: Callable[[ActiveIPod], object],
        then: Callable[[object], None],
        *,
        quiet: bool = False,
        exclusive: bool = True,
    ) -> bool:
        active = self._devices.active_ipod
        if self._closed or active is None:
            return False
        if self._work is not None or self._devices.busy:
            self._pending = True
            if not quiet:
                self.message.emit(
                    self.tr("The iPod is busy. Try again when it's idle.")
                )
            return False
        if exclusive and not self._devices.begin_exclusive_operation():
            self._pending = True
            return False
        self._exclusive = exclusive
        self._quiet = quiet
        work = _Work(lambda: action(active))
        work.signals.done.connect(self._done, Qt.ConnectionType.QueuedConnection)
        self._work = work
        self._then = then
        self.changed.emit()
        self._pool.start(work)
        return True

    def _done(self, value: object, error: object, expected: bool) -> None:
        then = self._then
        self._work = None
        self._then = None
        if self._exclusive:
            self._exclusive = False
            self._devices.finish_exclusive_operation()
        if self._closed:
            return
        if isinstance(error, str) and error and self._quiet:
            # Automatic checks retry on the next change or connection; a passing
            # problem (the iPod reloading) isn't worth interrupting the user.
            _LOGGER.info("Checking Connected settings on the iPod: %s", error)
        elif isinstance(error, str) and error:
            self.message.emit(
                error
                if expected
                else self.tr(
                    "Couldn't reach the Connected settings on the iPod: {error}"
                ).replace("{error}", error)
            )
        elif then is not None:
            then(value)
        self.changed.emit()

    def shutdown(self) -> None:
        self._closed = True
        self._timer.stop()
        self._pool.waitForDone()

    def _apply(self, plan: PortablePlan) -> None:
        """Apply the iPod's parts here, then remember the agreed state."""

        failed: list[str] = []
        for name, value in plan.restore.items():
            part = self._parts.get(name)
            if part is None:
                continue
            try:
                part.portable_restore(value)
            except Exception as error:
                _LOGGER.warning("Applying %s from the iPod failed: %s", name, error)
                failed.append(name)
        if failed:
            self.message.emit(
                self.tr(
                    "Some Connected settings from the iPod couldn't be used here: {parts}"
                ).replace("{parts}", ", ".join(_LABELS.get(n, n) for n in failed))
            )
        elif plan.record is not None:
            try:
                self._keys.save(plan.status.document_id, plan.record)
            except PortableError as error:
                self.message.emit(str(error))
        if plan.notes:
            self.message.emit(
                self.tr(
                    "{parts} changed on this computer and on another one since they last matched; the iPod's copy is used."
                ).replace(
                    "{parts}",
                    ", ".join(_LABELS.get(n, n) for n in plan.notes).capitalize(),
                )
            )
        self._checked = (plan.status.document_id, digests(self._exports()))
        self._set_status(plan.status)

    # --- actions -------------------------------------------------------------------------

    def check(self) -> None:
        """Compare with the Active iPod, and bring the two into step."""

        exports = self._exports()
        keys = self._keys

        def read(active: ActiveIPod) -> tuple[PortablePlan, object]:
            data, revision = self._coordinator.read_portable_settings(active)
            return plan_reconcile(data, exports, keys), revision

        def planned(value: object) -> None:
            plan, revision = cast("tuple[PortablePlan, FileFingerprint | None]", value)
            if plan.status.state is not PortableState.ON:
                self._set_status(plan.status)
                if plan.status.message:
                    self.message.emit(plan.status.message)
                return
            if plan.document is None:
                self._apply(plan)
                return
            document = plan.document

            def write(active: ActiveIPod) -> PortablePlan:
                self._coordinator.write_portable_settings(active, document, revision)
                return plan

            # Reading needs nothing else to wait; writing holds the iPod briefly.
            QTimer.singleShot(
                0,
                lambda: self._start(
                    write, lambda v: self._apply(cast("PortablePlan", v)), quiet=True
                ),
            )

        self._start(read, planned, quiet=True, exclusive=False)

    def enable(self, pin: str) -> bool:
        """Seal this computer's Connected settings onto the iPod under ``pin``."""

        exports = self._exports()
        n = self._kdf_n

        def work(active: ActiveIPod) -> PortablePlan:
            data, _revision = self._coordinator.read_portable_settings(active)
            if data is not None:
                raise PortableError(
                    "This iPod already carries Connected settings. Enter their PIN to use them here."
                )
            plan = plan_enable(pin, exports, n=n)
            assert plan.document is not None
            self._coordinator.write_portable_settings(active, plan.document, None)
            return plan

        def then(value: object) -> None:
            assert isinstance(value, PortablePlan)
            self._apply(value)
            self.message.emit(
                self.tr(
                    "Connected settings are on this iPod. On another computer, connect the iPod and enter the PIN."
                )
            )

        return self._start(work, then)

    def unlock(self, pin: str) -> bool:
        """Use the iPod's Connected settings here; they replace this computer's."""

        def work(active: ActiveIPod) -> PortablePlan:
            data, _revision = self._coordinator.read_portable_settings(active)
            if data is None:
                raise PortableError("This iPod doesn't carry Connected settings.")
            return plan_unlock(data, pin)

        def then(value: object) -> None:
            assert isinstance(value, PortablePlan)
            self._apply(value)
            self.message.emit(
                self.tr("This computer now uses the iPod's Connected settings.")
            )
            # Parts the iPod doesn't carry yet go onto it.
            self._checked = None
            QTimer.singleShot(0, self.check)

        return self._start(work, then)

    def disable(self) -> bool:
        """Remove the sealed settings from the iPod; every computer keeps its own."""

        keys = self._keys

        def work(active: ActiveIPod) -> str:
            data, revision = self._coordinator.read_portable_settings(active)
            if data is None:
                return ""
            document_id = ""
            with contextlib.suppress(PortableError):
                document_id = parse(data).document_id
            self._coordinator.write_portable_settings(active, None, revision)
            return document_id

        def then(value: object) -> None:
            if isinstance(value, str) and value:
                keys.remove(value)
            self._checked = None
            self._set_status(PortableStatus(PortableState.OFF))
            self.message.emit(
                self.tr(
                    "Connected settings were removed from this iPod. This computer keeps its own."
                )
            )

        return self._start(work, then)


__all__ = ["PortableSettingsController"]

"""Connected settings and accounts that travel with the iPod, sealed with a PIN."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from PySide6.QtCore import QObject, Signal

from iOpenPod.app.connected.config import (
    CalendarFile,
    CalendarsConfig,
    PathMapping,
    PinePodsConfig,
    PlexConfig,
    PodcastMark,
)
from iOpenPod.app.connected.portable import (
    KeyRecord,
    PortableError,
    PortableState,
    WrongPinError,
    parse,
    plan_enable,
    plan_reconcile,
    plan_unlock,
    status,
)
from iOpenPod.app.connected.portable_controller import PortableSettingsController
from iOpenPod.app.connected.secrets import SecretKey

if TYPE_CHECKING:
    from pathlib import Path

N = 2**10  # a cheap key derivation for tests; the app uses 2**17
PIN = "246810"


class Keys:
    def __init__(self) -> None:
        self.records: dict[str, KeyRecord] = {}

    def load(self, document_id: str) -> KeyRecord | None:
        return self.records.get(document_id)

    def save(self, document_id: str, record: KeyRecord) -> None:
        self.records[document_id] = record

    def remove(self, document_id: str) -> None:
        self.records.pop(document_id, None)


def enabled(exports: dict[str, object]) -> tuple[bytes, Keys]:
    plan = plan_enable(PIN, exports, n=N, now=1_000)
    assert plan.document is not None and plan.record is not None
    keys = Keys()
    keys.save(plan.status.document_id, plan.record)
    return plan.document, keys


LOCAL: dict[str, object] = {
    "connected": {"token": "secret-token-123"},
    "scrobbling": {"lastfm": "a"},
}


def test_the_ipod_copy_is_sealed_and_needs_the_pin() -> None:
    document, keys = enabled(LOCAL)
    assert b"secret-token-123" not in document and b"lastfm" not in document
    envelope = parse(document)
    assert envelope.n == N and envelope.saved_at == 1_000
    assert status(document, keys).state is PortableState.ON
    assert status(document, Keys()).state is PortableState.LOCKED
    assert status(None, keys).state is PortableState.OFF
    assert status(b"{}", keys).state is PortableState.UNREADABLE

    with pytest.raises(WrongPinError):
        plan_unlock(document, "135799")
    plan = plan_unlock(document, f" {PIN} ")
    assert plan.restore == LOCAL and plan.record is not None
    assert plan.record.key == keys.load(envelope.document_id).key  # type: ignore[union-attr]

    # The readable header can't be altered either.
    raw = json.loads(document)
    raw["saved_at"] = 2_000
    with pytest.raises(WrongPinError):
        plan_unlock(json.dumps(raw).encode(), PIN)
    with pytest.raises(PortableError, match="at least 6"):
        plan_enable("12345", LOCAL, n=N)


def test_whichever_side_changed_wins_and_unknown_parts_are_kept() -> None:
    document, keys = enabled({**LOCAL, "future": [1, 2]})
    # Nothing changed.
    assert plan_reconcile(document, LOCAL, keys).document is None

    # Changed on this computer: the iPod's copy is rewritten, keeping "future".
    mine = {**LOCAL, "scrobbling": {"lastfm": "b"}}
    plan = plan_reconcile(document, mine, keys)
    assert plan.document is not None and not plan.restore
    assert plan.record is not None
    keys.save(plan.status.document_id, plan.record)
    assert plan_unlock(plan.document, PIN).restore == {**mine, "future": [1, 2]}
    document = plan.document

    # Another computer changes "connected"; this one is unchanged: apply it here.
    there = {**mine, "connected": {"token": "new"}}
    elsewhere = Keys()
    unlocked = plan_unlock(document, PIN)
    assert unlocked.record is not None
    elsewhere.save(unlocked.status.document_id, unlocked.record)
    written = plan_reconcile(document, there, elsewhere)
    assert written.document is not None and written.record is not None
    elsewhere.save(written.status.document_id, written.record)
    plan = plan_reconcile(written.document, mine, keys)
    assert plan.document is None and plan.restore == {"connected": {"token": "new"}}
    assert not plan.notes
    assert plan.record is not None
    keys.save(plan.status.document_id, plan.record)

    # Both changed the same part since: the iPod's copy wins, and says so.
    written2 = plan_reconcile(
        written.document, {**there, "connected": {"token": "newer"}}, elsewhere
    )
    assert written2.document is not None
    mine_changed = {**mine, "connected": {"token": "local edit"}}
    plan = plan_reconcile(written2.document, mine_changed, keys)
    assert plan.restore == {"connected": {"token": "newer"}}
    assert plan.notes == ("connected",)


def test_a_pin_changed_elsewhere_asks_for_it_again() -> None:
    document, keys = enabled(LOCAL)
    other = plan_enable("999999", LOCAL, n=N)
    assert other.document is not None
    raw = json.loads(other.document)
    raw["id"] = parse(document).document_id  # same iPod document, new key
    resealed = plan_reconcile(json.dumps(raw).encode(), LOCAL, keys)
    assert resealed.status.state is PortableState.LOCKED
    assert "changed on another computer" in resealed.status.message
    assert keys.load(parse(document).document_id) is None


# --- the Connected Sources part --------------------------------------------------------


def test_connected_settings_travel_but_this_computers_own_stay(tmp_path: Path) -> None:
    from tests.iOpenPod.app.connected.test_sync_extras import controller

    first, _ = controller(tmp_path / "one")
    second, _ = controller(tmp_path / "two")
    try:
        first.update_config(
            replace(
                first.config,
                folder_root="/Users/will/Music/iOpenPod Connected",
                plex=PlexConfig(
                    "srv",
                    "Home",
                    "will",
                    mappings=(PathMapping("/data", "/Volumes/NAS"),),
                ),
                pinepods=PinePodsConfig(
                    "https://pods.example", "will", marks=(PodcastMark(5, 1000),)
                ),
                cache_limit_gb=50,
                calendars=CalendarsConfig((CalendarFile("Work", "work.ics"),)),
            )
        )
        first.save_secret(SecretKey.PLEX, {"server_token": "plex-token"})
        first.save_secret(SecretKey.PINEPODS, {"api_key": "pine-key"})
        second.update_config(
            replace(
                second.config,
                folder_root="D:/Connected",
                plex=PlexConfig(mappings=(PathMapping("/data", "Z:/"),)),
            )
        )
        second.save_secret(SecretKey.IMMICH, {"api_key": "only-here"})

        exported = first.portable_export()
        text = json.dumps(exported)
        assert "/Volumes/NAS" not in text and "work.ics" not in text
        assert "/Users/will" not in text

        second.portable_restore(json.loads(text))
        config = second.config
        assert (config.plex.server_id, config.plex.username) == ("srv", "will")
        assert config.pinepods.marks == (PodcastMark(5, 1000),)
        # This computer's own settings stay.
        assert config.folder_root == "D:/Connected"
        assert config.plex.mappings == (PathMapping("/data", "Z:/"),)
        assert config.cache_limit_gb == 20 and config.calendars.files == ()
        # Secrets mirror the iPod's copy.
        assert second.secret(SecretKey.PLEX) == {"server_token": "plex-token"}
        assert second.secret(SecretKey.PINEPODS) == {"api_key": "pine-key"}
        assert second.secret(SecretKey.IMMICH) == {}
        # Exports agree once restored, so the two stay in step.
        assert second.portable_export() == first.portable_export()
    finally:
        first.shutdown()
        second.shutdown()


# --- the controller, with two computers sharing one iPod ---------------------------------


class Devices(QObject):
    activeIPodChanged = Signal(object)
    busyChanged = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.active_ipod: object | None = None
        self.busy = False

    def begin_exclusive_operation(self) -> bool:
        self.busy = True
        return True

    def finish_exclusive_operation(self) -> None:
        self.busy = False
        self.busyChanged.emit(False)


class IPod:
    def __init__(self) -> None:
        self.data: bytes | None = None
        self.revision = 0

    def read_portable_settings(self, _active: object) -> tuple[bytes | None, Any]:
        return self.data, (self.revision if self.data is not None else None)

    def write_portable_settings(
        self, _active: object, data: bytes | None, revision: Any
    ) -> Any:
        assert revision == (self.revision if self.data is not None else None)
        self.data = data
        self.revision += 1
        return self.revision


class Part(QObject):
    changed = Signal()

    def __init__(self, value: object) -> None:
        super().__init__()
        self.value = value

    def portable_export(self) -> object:
        return self.value

    def portable_restore(self, value: object) -> None:
        self.value = value
        self.changed.emit()


def computer(
    ipod: IPod, value: object
) -> tuple[PortableSettingsController, Devices, Part]:
    devices, part = Devices(), Part(value)
    made = PortableSettingsController(
        devices,  # type: ignore[arg-type]
        ipod,  # type: ignore[arg-type]
        {"connected": part},
        keys=Keys(),
        kdf_n=N,
        debounce_ms=0,
    )
    made.watch(part.changed)
    return made, devices, part


def settle(made: PortableSettingsController) -> None:
    from tests.iOpenPod.app.test_library_write_controller import wait_for
    from tests.iOpenPod.GUI.application_shell_test_support import APPLICATION

    for _ in range(3):
        APPLICATION.processEvents()
        wait_for(lambda: not made.busy)
        APPLICATION.processEvents()


def test_two_computers_keep_each_other_up_to_date_through_the_ipod() -> None:
    ipod = IPod()
    one, one_devices, one_part = computer(ipod, {"plex": "token-1"})
    two, two_devices, two_part = computer(ipod, {"plex": "other"})
    messages: list[str] = []
    two.message.connect(messages.append)
    try:
        one_devices.active_ipod = object()
        one_devices.activeIPodChanged.emit(one_devices.active_ipod)
        settle(one)
        assert one.status.state is PortableState.OFF
        assert one.enable(PIN)
        settle(one)
        assert one.status.state is PortableState.ON  # type: ignore[comparison-overlap]
        assert ipod.data is not None
        assert b"token-1" not in ipod.data

        # The second computer sees sealed settings it can't open yet.
        two_devices.active_ipod = object()
        two_devices.activeIPodChanged.emit(two_devices.active_ipod)
        settle(two)
        assert two.status.state is PortableState.LOCKED
        assert two.unlock(PIN)
        settle(two)
        assert two.status.state is PortableState.ON
        assert two_part.value == {"plex": "token-1"}

        # A change on the second computer goes to the iPod...
        two_part.value = {"plex": "token-2"}
        two.local_changed()
        settle(two)
        # ...and reaches the first computer the next time the iPod is there.
        one_devices.activeIPodChanged.emit(object())
        settle(one)
        assert one_part.value == {"plex": "token-2"}

        assert one.disable()
        settle(one)
        assert ipod.data is None and one.status.state is PortableState.OFF
        assert one_part.value == {"plex": "token-2"}  # each computer keeps its own
    finally:
        one.shutdown()
        two.shutdown()


def test_scrobbling_accounts_travel(tmp_path: Path) -> None:
    from tests.iOpenPod.app.test_scrobbling import MemoryCredentials
    from tests.iOpenPod.GUI.application_shell_test_support import build_context

    from iOpenPod.app.scrobbling.controller import ScrobbleController
    from iOpenPod.app.scrobbling.models import Credentials, Service
    from iOpenPod.app.scrobbling.queue import ScrobbleQueue
    from iOpenPod.app.scrobbling.service import ScrobbleService
    from iOpenPod.app.scrobbling.settings import account_setting
    from storage import AtomicHostFile

    def scrobbler(name: str) -> tuple[ScrobbleController, MemoryCredentials, Any]:
        context = build_context()
        credentials = MemoryCredentials()
        credentials.values.clear()
        service = ScrobbleService(
            context.device_coordinator,
            ScrobbleQueue(AtomicHostFile(tmp_path / f"{name}.json")),
            credentials,
        )
        return (
            ScrobbleController(
                service, credentials, context.settings, context.device_controller
            ),
            credentials,
            context.settings,
        )

    first, first_credentials, first_settings = scrobbler("one")
    second, second_credentials, second_settings = scrobbler("two")
    try:
        first_credentials.save(
            Service.LASTFM, Credentials("will", "session", "key", "secret")
        )
        first_settings.set_global(account_setting(Service.LASTFM), "will")
        second_credentials.save(Service.LISTENBRAINZ, Credentials("other", "token"))
        second_settings.set_global(account_setting(Service.LISTENBRAINZ), "other")

        second.portable_restore(json.loads(json.dumps(first.portable_export())))
        assert second_credentials.load(Service.LASTFM) == Credentials(
            "will", "session", "key", "secret"
        )
        assert second_settings.get(account_setting(Service.LASTFM)) == "will"
        # Not on the iPod's copy, so not connected here either.
        assert second_credentials.load(Service.LISTENBRAINZ) is None
        assert not second_settings.get(account_setting(Service.LISTENBRAINZ))
        assert second.portable_export() == first.portable_export()
    finally:
        first.shutdown()
        second.shutdown()


def test_the_document_is_written_read_and_removed_on_a_real_ipod_volume(
    tmp_path: Path,
) -> None:
    from tests.iOpenPod.app.services.test_library_resources import build_device

    from iOpenPod.app.connected.portable import PORTABLE_PATH

    device = build_device(tmp_path)
    try:
        active = device.active
        coordinator = device.coordinator
        assert coordinator.read_portable_settings(active) == (None, None)
        revision = coordinator.write_portable_settings(active, b"one", None)
        data, read = coordinator.read_portable_settings(active)
        assert (data, read) == (b"one", revision)
        on_disk = tmp_path / "ipod" / str(PORTABLE_PATH)
        assert on_disk.read_bytes() == b"one"
        # A stale revision is refused, so two writers can't overwrite each other.
        with pytest.raises(Exception):  # noqa: B017
            coordinator.write_portable_settings(active, b"two", None)
        coordinator.write_portable_settings(active, b"two", revision)
        _data, latest = coordinator.read_portable_settings(active)
        coordinator.write_portable_settings(active, None, latest)
        assert not on_disk.exists()
        assert coordinator.read_portable_settings(active) == (None, None)
    finally:
        device.coordinator.close()

"""Connected settings and accounts that travel with the iPod, sealed with a PIN.

Turning this on writes one document to the iPod. Its header is readable; everything
else (Connected Source choices, their API keys and tokens, calendar links, progress
records, and scrobbling accounts) is one JSON payload encrypted with AES-256-GCM
under a key derived from the user's PIN with scrypt. The header is the GCM
associated data, so it can't be altered either.

A computer that has been given the PIN keeps the derived key, not the PIN, in its OS
credential vault, keyed by the document's id, together with the revision and
per-part digests it last agreed with. That lets it tell later which side changed:

* only this computer changed a part: the iPod's copy is rewritten;
* only the iPod's copy changed (another computer wrote it): it is applied here;
* both changed: the iPod's copy is applied, and the user is told.

Settings that belong to one computer (where Connected files are kept, Plex path
mappings, the download cache, and uploaded calendar and contact files) never leave
it. Nothing here touches the iPod or the vault directly: callers supply the bytes and
the key store, so the rules can be tested on their own.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, cast

from Crypto.Cipher import AES

from storage import DevicePath

if TYPE_CHECKING:
    from collections.abc import Mapping

PORTABLE_PATH = DevicePath("iPod_Control/iOpenPod/connected-settings-v1.json")
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024
MIN_PIN_LENGTH = 6
_FORMAT = "iopenpod-portable-settings"
_VERSION = 1
# scrypt cost: 128 MiB and roughly half a second per guess on a current computer.
KDF_N = 2**17
KDF_R = 8
KDF_P = 1
_MIN_N, _MAX_N = 2**10, 2**18  # at most 256 MiB with r = 8


class PortableError(Exception):
    """The document can't be used; the message is for the user."""


class WrongPinError(PortableError):
    pass


class PortablePart(Protocol):
    """One kind of setting that travels: its current state here, and applying one."""

    def portable_export(self) -> object:
        """JSON-compatible; equal state must export equal values."""
        ...

    def portable_restore(self, value: object) -> None: ...


@dataclass(frozen=True, slots=True)
class KeyRecord:
    """What this computer remembers about one iPod's sealed settings."""

    key: bytes = field(repr=False)
    revision: str
    parts: Mapping[str, str]  # part name -> digest when last in step


class KeyStore(Protocol):
    def load(self, document_id: str) -> KeyRecord | None: ...
    def save(self, document_id: str, record: KeyRecord) -> None: ...
    def remove(self, document_id: str) -> None: ...


class PortableState(StrEnum):
    UNAVAILABLE = "unavailable"  # no writable iPod
    OFF = "off"  # nothing on the iPod
    LOCKED = "locked"  # on the iPod; this computer hasn't been given the PIN
    ON = "on"  # on the iPod and in step with this computer
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class Envelope:
    document_id: str
    revision: str
    saved_at: int
    salt: bytes
    n: int
    r: int
    p: int
    nonce: bytes
    data: bytes

    def header(self) -> dict[str, object]:
        return {
            "format": _FORMAT,
            "version": _VERSION,
            "id": self.document_id,
            "revision": self.revision,
            "saved_at": self.saved_at,
            "kdf": {
                "name": "scrypt",
                "n": self.n,
                "r": self.r,
                "p": self.p,
                "salt": _b64(self.salt),
            },
            "cipher": "AES-256-GCM",
        }

    def encode(self) -> bytes:
        document = {**self.header(), "nonce": _b64(self.nonce), "data": _b64(self.data)}
        return (json.dumps(document, indent=1, sort_keys=True) + "\n").encode()


def _b64(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _unb64(value: object) -> bytes:
    if not isinstance(value, str):
        raise ValueError
    return base64.b64decode(value, validate=True)


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def digests(parts: Mapping[str, object]) -> dict[str, str]:
    return {name: digest(value) for name, value in parts.items()}


def parse(data: bytes) -> Envelope:
    try:
        raw: object = json.loads(data)
        if not isinstance(raw, dict):
            raise ValueError
        document = cast("dict[str, object]", raw)
        if document.get("format") != _FORMAT:
            raise ValueError
        if document.get("version") != _VERSION:
            raise PortableError(
                "This iPod's Connected settings were saved by a newer iOpenPod. Update iOpenPod to use them."
            )
        kdf = document.get("kdf")
        if not isinstance(kdf, dict) or document.get("cipher") != "AES-256-GCM":
            raise ValueError
        kdf = cast("dict[str, object]", kdf)
        n, r, p = kdf.get("n"), kdf.get("r"), kdf.get("p")
        if kdf.get("name") != "scrypt" or not all(type(v) is int for v in (n, r, p)):
            raise ValueError
        n, r, p = cast("int", n), cast("int", r), cast("int", p)
        if not (
            _MIN_N <= n <= _MAX_N and n & (n - 1) == 0 and 1 <= r <= 8 and 1 <= p <= 4
        ):
            raise ValueError
        document_id, revision = document.get("id"), document.get("revision")
        saved_at = document.get("saved_at")
        if not isinstance(document_id, str) or not isinstance(revision, str):
            raise ValueError
        if not document_id or not revision or type(saved_at) is not int:
            raise ValueError
        envelope = Envelope(
            document_id,
            revision,
            saved_at,
            _unb64(kdf.get("salt")),
            n,
            r,
            p,
            _unb64(document.get("nonce")),
            _unb64(document.get("data")),
        )
        if (
            len(envelope.salt) < 16
            or len(envelope.nonce) != 12
            or len(envelope.data) < 16
        ):
            raise ValueError
        return envelope
    except PortableError:
        raise
    except (ValueError, TypeError, UnicodeError):
        raise PortableError(
            "This iPod's Connected settings file is damaged. Turn Connected settings on this iPod off and on again to replace it."
        ) from None


def check_pin(pin: str) -> str:
    pin = pin.strip()
    if len(pin) < MIN_PIN_LENGTH:
        raise PortableError(f"Use a PIN of at least {MIN_PIN_LENGTH} characters.")
    return pin


def derive_key(pin: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        pin.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        maxmem=256 * n * r + 64 * 1024 * 1024,
        dklen=32,
    )


def seal(
    payload: Mapping[str, object],
    key: bytes,
    *,
    document_id: str,
    salt: bytes,
    n: int = KDF_N,
    r: int = KDF_R,
    p: int = KDF_P,
    now: int | None = None,
) -> Envelope:
    """A new revision of the document holding ``payload``."""

    nonce = secrets.token_bytes(12)
    draft = Envelope(
        document_id,
        uuid.uuid4().hex,
        int(time.time()) if now is None else now,
        salt,
        n,
        r,
        p,
        nonce,
        b"",
    )
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(_canonical(draft.header()))
    data, tag = cipher.encrypt_and_digest(_canonical(dict(payload)))
    return Envelope(
        draft.document_id,
        draft.revision,
        draft.saved_at,
        salt,
        n,
        r,
        p,
        nonce,
        data + tag,
    )


def unseal(envelope: Envelope, key: bytes) -> dict[str, object]:
    cipher = AES.new(key, AES.MODE_GCM, nonce=envelope.nonce)
    cipher.update(_canonical(envelope.header()))
    try:
        plain = cipher.decrypt_and_verify(envelope.data[:-16], envelope.data[-16:])
    except ValueError:
        raise WrongPinError(
            "That PIN doesn't open this iPod's Connected settings."
        ) from None
    try:
        payload: object = json.loads(plain)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise PortableError("This iPod's Connected settings are damaged.")
    return cast("dict[str, object]", payload)


# --- what to do ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PortableStatus:
    state: PortableState
    document_id: str = ""
    saved_at: int = 0
    message: str = ""


@dataclass(frozen=True, slots=True)
class PortablePlan:
    """The outcome of comparing this computer with the iPod.

    Write ``document`` to the iPod (when set), then apply ``restore`` here, then
    remember ``record``: if applying fails, the record stays as it was, so the next
    comparison sees the same difference again.
    """

    status: PortableStatus
    document: bytes | None = None
    restore: Mapping[str, object] = field(default_factory=dict)
    record: KeyRecord | None = None
    notes: tuple[str, ...] = ()


def status(data: bytes | None, keys: KeyStore) -> PortableStatus:
    if data is None:
        return PortableStatus(PortableState.OFF)
    try:
        envelope = parse(data)
    except PortableError as error:
        return PortableStatus(PortableState.UNREADABLE, message=str(error))
    record = keys.load(envelope.document_id)
    return PortableStatus(
        PortableState.ON if record is not None else PortableState.LOCKED,
        envelope.document_id,
        envelope.saved_at,
    )


def plan_enable(
    pin: str,
    exports: Mapping[str, object],
    *,
    n: int = KDF_N,
    now: int | None = None,
) -> PortablePlan:
    """Seal this computer's settings for a new document; the PIN is checked first."""

    pin = check_pin(pin)
    salt = secrets.token_bytes(16)
    key = derive_key(pin, salt, n, KDF_R, KDF_P)
    envelope = seal(
        exports,
        key,
        document_id=uuid.uuid4().hex,
        salt=salt,
        n=n,
        now=now,
    )
    return PortablePlan(
        PortableStatus(PortableState.ON, envelope.document_id, envelope.saved_at),
        envelope.encode(),
        record=KeyRecord(key, envelope.revision, digests(exports)),
    )


def plan_unlock(data: bytes, pin: str) -> PortablePlan:
    """Use the iPod's settings on this computer: they replace what is here."""

    envelope = parse(data)
    key = derive_key(pin.strip(), envelope.salt, envelope.n, envelope.r, envelope.p)
    payload = unseal(envelope, key)
    return PortablePlan(
        PortableStatus(PortableState.ON, envelope.document_id, envelope.saved_at),
        restore=payload,
        record=KeyRecord(key, envelope.revision, digests(payload)),
    )


def plan_reconcile(
    data: bytes | None,
    exports: Mapping[str, object],
    keys: KeyStore,
    *,
    now: int | None = None,
) -> PortablePlan:
    """Bring this computer and the iPod's copy into step (see the module notes)."""

    current = status(data, keys)
    if current.state is not PortableState.ON or data is None:
        return PortablePlan(current)
    envelope = parse(data)
    record = keys.load(envelope.document_id)
    assert record is not None
    local = digests(exports)
    unchanged_here = all(local[n] == record.parts.get(n) for n in local)
    if envelope.revision == record.revision and unchanged_here:
        return PortablePlan(current)
    try:
        payload = unseal(envelope, record.key)
    except WrongPinError:
        # Sealed again under another PIN elsewhere: ask for it here.
        keys.remove(envelope.document_id)
        return PortablePlan(
            PortableStatus(
                PortableState.LOCKED,
                envelope.document_id,
                envelope.saved_at,
                "The PIN for this iPod's Connected settings was changed on another computer. Enter it to keep using them here.",
            )
        )
    theirs = digests(payload)
    merged: dict[str, object] = {}
    restore: dict[str, object] = {}
    notes: list[str] = []
    for name in sorted(set(payload) | set(exports)):
        if name in payload and (
            name not in exports or theirs[name] != record.parts.get(name)
        ):
            # The iPod's copy changed elsewhere, or this computer has no such part.
            merged[name] = payload[name]
            if name in exports and local[name] != theirs[name]:
                restore[name] = payload[name]
                if local[name] != record.parts.get(name):
                    notes.append(name)
        else:
            merged[name] = exports[name]
    if digests(merged) == theirs:
        return PortablePlan(
            current,
            restore=restore,
            record=KeyRecord(record.key, envelope.revision, theirs),
            notes=tuple(notes),
        )
    sealed = seal(
        merged,
        record.key,
        document_id=envelope.document_id,
        salt=envelope.salt,
        n=envelope.n,
        r=envelope.r,
        p=envelope.p,
        now=now,
    )
    return PortablePlan(
        PortableStatus(PortableState.ON, sealed.document_id, sealed.saved_at),
        sealed.encode(),
        restore,
        KeyRecord(record.key, sealed.revision, digests(merged)),
        tuple(notes),
    )


# --- the vault -----------------------------------------------------------------------

_VAULT_SERVICE = "iOpenPod 2 Portable Settings"


class SystemKeyStore:
    """Keys for iPods' sealed settings in the native OS credential vault."""

    def __init__(self) -> None:
        self._session: dict[str, KeyRecord | None] = {}

    def load(self, document_id: str) -> KeyRecord | None:
        if document_id in self._session:
            return self._session[document_id]
        from iOpenPod.app.core.credential_vault import native_credential_vault

        record: KeyRecord | None = None
        try:
            raw = native_credential_vault().get_password(_VAULT_SERVICE, document_id)
            if raw is not None:
                value = cast("dict[str, object]", json.loads(raw))
                parts = cast("dict[str, str]", value["parts"])
                record = KeyRecord(
                    _unb64(value["key"]),
                    str(value["revision"]),
                    {str(k): str(v) for k, v in parts.items()},
                )
        except Exception:
            record = None
        self._session[document_id] = record
        return record

    def save(self, document_id: str, record: KeyRecord) -> None:
        from iOpenPod.app.core.credential_vault import native_credential_vault

        try:
            native_credential_vault().set_password(
                _VAULT_SERVICE,
                document_id,
                json.dumps(
                    {
                        "key": _b64(record.key),
                        "revision": record.revision,
                        "parts": dict(record.parts),
                    }
                ),
            )
        except Exception:
            raise PortableError(
                "Couldn't save the key in your system keychain. Unlock it and try again."
            ) from None
        self._session[document_id] = record

    def remove(self, document_id: str) -> None:
        from iOpenPod.app.core.credential_vault import native_credential_vault

        self._session[document_id] = None
        try:
            vault = native_credential_vault()
            if vault.get_password(_VAULT_SERVICE, document_id) is not None:
                vault.delete_password(_VAULT_SERVICE, document_id)
        except Exception:
            pass  # a key left behind opens nothing without the iPod


__all__ = [
    "MIN_PIN_LENGTH",
    "PORTABLE_PATH",
    "KeyRecord",
    "KeyStore",
    "PortableError",
    "PortablePart",
    "PortablePlan",
    "PortableState",
    "PortableStatus",
    "SystemKeyStore",
    "WrongPinError",
    "check_pin",
    "plan_enable",
    "plan_reconcile",
    "plan_unlock",
    "status",
]

"""Administrator-owned system links (/home on Fedora Atomic) are spelled through."""

import os
import stat
from pathlib import Path

import pytest

from storage import _filesystem
from storage.host_directory import pin_host_directory
from storage.host_installation import require_plain_path
from storage.host_usage import HostInstallationLease

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX system links")


def _home_layout(tmp_path: Path) -> tuple[Path, Path]:
    real = tmp_path / "var" / "home"
    (real / "will" / "Applications").mkdir(parents=True)
    link = tmp_path / "home"
    link.symlink_to(Path("var") / "home")
    return link, real


def _trust(monkeypatch: pytest.MonkeyPatch, *trusted: Path) -> None:
    monkeypatch.setattr(
        _filesystem,
        "_system_owned_link",
        lambda path, info: stat.S_ISLNK(info.st_mode) and path in trusted,
    )


def test_system_link_is_spelled_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link, real = _home_layout(tmp_path)
    _trust(monkeypatch, link)
    spelled = link / "will" / "Applications"

    assert require_plain_path(spelled) == real / "will" / "Applications"
    assert require_plain_path(spelled / "missing") == real / "will/Applications/missing"
    with pin_host_directory(spelled):
        pass


def test_user_link_is_still_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link, _real = _home_layout(tmp_path)
    _trust(monkeypatch)

    with pytest.raises(ValueError, match="traverses a link"):
        require_plain_path(link / "will" / "Applications")


def test_both_spellings_share_one_installation_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link, real = _home_layout(tmp_path)
    _trust(monkeypatch, link)
    monkeypatch.setenv("XDG_CACHE_HOME", str(real / "will" / ".cache"))

    lease = HostInstallationLease(link / "will" / "Applications")
    try:
        with pytest.raises(OSError):
            HostInstallationLease(real / "will" / "Applications", exclusive=True)
    finally:
        lease.close()


def test_only_top_level_root_links_are_trusted(tmp_path: Path) -> None:
    link = tmp_path / "home"
    link.symlink_to(tmp_path)
    # Even a root-owned link is untrusted below the filesystem root.
    assert not _filesystem._system_owned_link(link, link.lstat())
    system = Path("/home")
    if system.is_symlink() and system.lstat().st_uid == 0:
        assert _filesystem._system_owned_link(system, system.lstat())


def test_media_under_a_system_link_can_be_observed_and_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from storage.host_directory import LocalHostDirectory
    from storage.host_input import LocalHostFile, open_local_file
    from storage.paths import HostPath

    link, real = _home_layout(tmp_path)
    music = real / "will" / "Music"
    music.mkdir()
    (music / "song.mp3").write_bytes(b"audio")
    _trust(monkeypatch, link)
    spelled = link / "will" / "Music"

    LocalHostDirectory.observe(HostPath(str(spelled)))
    LocalHostFile.observe(HostPath(str(spelled / "song.mp3")))
    with open_local_file(spelled / "song.mp3") as source:
        assert source.read() == b"audio"

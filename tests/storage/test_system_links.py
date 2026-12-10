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


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() != 0, reason="Needs root ownership"
)
def test_only_links_in_locked_down_directories_are_trusted(tmp_path: Path) -> None:
    holder = tmp_path / "holder"
    holder.mkdir()
    link = holder / "home"
    link.symlink_to(tmp_path)
    holder.chmod(0o755)
    assert _filesystem._system_owned_link(link, link.lstat())
    holder.chmod(0o775)
    assert not _filesystem._system_owned_link(link, link.lstat())

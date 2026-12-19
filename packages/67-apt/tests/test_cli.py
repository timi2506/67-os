"""End-to-end CLI tests for apt, apt-get, apt-cache, apt-mark, dpkg, and add-apt-repository."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from apt67.cli import AptApp
from apt67.config import AptConfig
from apt67.pacman import CommandResult, PacmanBackend
from apt67.ui import Console

from test_deb import build_synthetic_deb


class FakePacmanBackend(PacmanBackend):
    """In-memory mock of pacman for deterministic CLI testing."""

    def __init__(self) -> None:
        super().__init__(pacman_bin="pacman")
        self.interactive_calls: list[list[str]] = []
        self.installed = {"bash": "5.2.0-1", "python": "3.12.0-1", "openssl": "3.3.0-1"}
        self.upgradable = [("openssl", "3.3.0-1", "3.4.0-1")]
        self.orphans = ["unused-lib"]

    def is_available(self) -> bool:
        return True

    def run_interactive(self, args: Sequence[str]) -> int:
        self.interactive_calls.append(list(args))
        return 0

    def run_capture(self, args: Sequence[str]) -> CommandResult:
        if args == ["-Q"]:
            out = "\n".join(f"{k} {v}" for k, v in self.installed.items()) + "\n"
            return CommandResult(0, out, "")
        if len(args) == 2 and args[0] == "-Q":
            pkg = args[1]
            if pkg in self.installed:
                return CommandResult(0, f"{pkg} {self.installed[pkg]}\n", "")
            return CommandResult(1, "", "not found")
        if args == ["-Qu"]:
            out = "\n".join(f"{n} {o} -> {nw}" for n, o, nw in self.upgradable) + "\n"
            return CommandResult(0, out, "")
        if args == ["-Qdtq"]:
            return CommandResult(0, "\n".join(self.orphans) + "\n", "")
        if args == ["-Qeq"]:
            return CommandResult(0, "bash\npython\n", "")
        if args == ["-Qdq"]:
            return CommandResult(0, "openssl\n", "")
        if args[0] == "-Ss":
            return CommandResult(
                0,
                "core/openssl 3.4.0-1\n    The Open Source toolkit for SSL/TLS\n"
                "extra/neovim 0.10.0-1\n    Fork of Vim aiming to improve user experience\n",
                "",
            )
        if args[0] in ("-Si", "-Qi") and len(args) == 2:
            pkg = args[1]
            if pkg in ("openssl", "base-devel", "neovim"):
                return CommandResult(
                    0,
                    f"Repository      : extra\n"
                    f"Name            : {pkg}\n"
                    f"Version         : 3.4.0-1\n"
                    f"Description     : Sample package {pkg}\n"
                    f"Architecture    : x86_64\n"
                    f"URL             : https://archlinux.org\n"
                    f"Depends On      : glibc\n"
                    f"Required By     : bash\n"
                    f"Installed Size  : 1.50 MiB\n",
                    "",
                )
            return CommandResult(1, "", "error: package not found")
        if args[0] == "-Slq":
            return CommandResult(0, "bash\nneovim\nopenssl\npython\n", "")
        if args[0] == "-Qlq":
            return CommandResult(0, "/usr/bin/bash\n", "")
        if args[0] == "-Qo":
            return CommandResult(0, "/usr/bin/bash is owned by bash 5.2.0-1\n", "")
        return CommandResult(1, "", "unhandled")


def make_app(tmp_path: Path, is_root: bool = True) -> tuple[AptApp, FakePacmanBackend]:
    sources_list = tmp_path / "sources.list"
    sources_list.write_text("arch core /etc/pacman.d/mirrorlist\n", encoding="utf-8")
    cfg = AptConfig(
        sources_list=sources_list,
        sources_dir=tmp_path / "sources.list.d",
        holds_conf=tmp_path / "67-apt-holds.conf",
        repos_conf=tmp_path / "67-apt-repos.conf",
        color="never",
    )
    backend = FakePacmanBackend()
    app = AptApp(config=cfg, backend=backend, console=Console(color=False), is_root=is_root)
    return app, backend


def test_non_root_rejected_for_mutations(tmp_path: Path, capsys):
    app, backend = make_app(tmp_path, is_root=False)
    rc = app.run_apt(["install", "neovim"])
    assert rc == 100
    assert backend.interactive_calls == []
    err = capsys.readouterr().err
    assert "Permission denied" in err


def test_dry_run_allowed_without_root(tmp_path: Path):
    app, backend = make_app(tmp_path, is_root=False)
    rc = app.run_apt(["install", "--dry-run", "-y", "build-essential"])
    assert rc == 0
    assert backend.interactive_calls == [["-S", "--needed", "--noconfirm", "base-devel"]]


def test_update_and_upgrade(tmp_path: Path, capsys):
    app, backend = make_app(tmp_path)
    assert app.run_apt(["update"]) == 0
    out = capsys.readouterr().out
    assert "Hit:1 /etc/pacman.d/mirrorlist core" in out
    assert "1 packages can be upgraded" in out
    assert backend.interactive_calls[-1] == ["-Sy"]

    assert app.run_apt(["upgrade", "-y"]) == 0
    assert backend.interactive_calls[-1] == ["-Syu", "--noconfirm"]

    assert app.run_apt(["full-upgrade", "-y"]) == 0
    assert backend.interactive_calls[-1] == ["-Syyu", "--noconfirm"]


def test_install_maps_debian_names_and_skips_virtual(tmp_path: Path, capsys):
    app, backend = make_app(tmp_path)
    rc = app.run_apt(["install", "-y", "build-essential", "libssl-dev", "apt-transport-https"])
    assert rc == 0
    assert backend.interactive_calls == [["-S", "--needed", "--noconfirm", "base-devel", "openssl"]]
    out = capsys.readouterr().out
    assert "build-essential" in out
    assert "base-devel" in out


def test_install_local_deb_file(tmp_path: Path):
    deb_file = build_synthetic_deb(tmp_path / "hello-67.deb")
    app, backend = make_app(tmp_path)
    rc = app.run_apt(["install", "-y", str(deb_file)])
    assert rc == 0
    assert len(backend.interactive_calls) == 1
    cmd = backend.interactive_calls[0]
    assert cmd[0] == "-U"
    assert cmd[1] == "--noconfirm"
    assert cmd[2].endswith("hello-67-1_2.4.0-1ubuntu1-x86_64.pkg.tar.gz")


def test_remove_purge_and_autoremove(tmp_path: Path):
    app, backend = make_app(tmp_path)
    assert app.run_apt(["remove", "-y", "neovim"]) == 0
    assert backend.interactive_calls[-1] == ["-Rs", "--noconfirm", "neovim"]

    assert app.run_apt(["purge", "-y", "neovim"]) == 0
    assert backend.interactive_calls[-1] == ["-Rns", "--noconfirm", "neovim"]

    assert app.run_apt(["autoremove", "-y"]) == 0
    assert backend.interactive_calls[-1] == ["-Rns", "--noconfirm", "unused-lib"]


def test_search_show_list_and_policy(tmp_path: Path, capsys):
    app, _ = make_app(tmp_path)
    assert app.run_apt(["search", "ssl"]) == 0
    out = capsys.readouterr().out
    assert "openssl/core 3.4.0-1 [installed]" in out

    assert app.run_apt(["show", "libssl-dev"]) == 0
    out = capsys.readouterr().out
    assert "Package: openssl" in out

    assert app.run_apt(["list", "--upgradable"]) == 0
    out = capsys.readouterr().out
    assert "openssl/arch 3.4.0-1 [upgradable from: 3.3.0-1]" in out

    assert app.run_apt(["policy", "openssl"]) == 0
    out = capsys.readouterr().out
    assert "Installed: 3.3.0-1" in out
    assert "Candidate: 3.4.0-1" in out


def test_hold_unhold_and_apt_mark(tmp_path: Path, capsys):
    app, backend = make_app(tmp_path)
    assert app.run_apt_mark(["hold", "openssl"]) == 0
    assert "IgnorePkg = openssl" in app.config.holds_conf.read_text(encoding="utf-8")

    assert app.run_apt_mark(["showhold"]) == 0
    assert "openssl" in capsys.readouterr().out

    assert app.run_apt_mark(["unhold", "openssl"]) == 0
    assert "IgnorePkg" not in app.config.holds_conf.read_text(encoding="utf-8")

    assert app.run_apt_mark(["manual", "openssl"]) == 0
    assert backend.interactive_calls[-1] == ["-D", "--asexplicit", "openssl"]


def test_dpkg_commands_and_add_apt_repository(tmp_path: Path, capsys):
    app, _ = make_app(tmp_path)
    assert app.run_dpkg(["-l", "py*"]) == 0
    out = capsys.readouterr().out
    assert "ii  python" in out

    assert app.run_dpkg(["--print-architecture"]) == 0
    assert capsys.readouterr().out.strip() in ("amd64", "arm64", "i386", "x86_64")

    assert app.run_add_apt_repository(["multilib"]) == 0
    assert "[multilib]" in app.config.repos_conf.read_text(encoding="utf-8")

    assert app.run_apt(["doctor"]) == 0
    assert "67-OS 67-apt" in capsys.readouterr().out

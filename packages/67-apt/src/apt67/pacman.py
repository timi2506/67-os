"""Pacman / ALPM execution and query backend for 67-apt."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
from typing import Sequence


@dataclass
class CommandResult:
    """Result of invoking pacman."""

    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass
class PackageInfo:
    """Structured metadata parsed from `pacman -Qi` or `pacman -Si`."""

    name: str
    version: str = ""
    repository: str = ""
    description: str = ""
    architecture: str = ""
    url: str = ""
    installed_size: str = ""
    download_size: str = ""
    depends_on: list[str] | None = None
    required_by: list[str] | None = None
    install_reason: str = ""
    raw: str = ""


class PacmanBackend:
    """Thin wrapper around the `pacman` binary."""

    def __init__(self, pacman_bin: str = "pacman", dry_run: bool = False) -> None:
        self.pacman_bin = pacman_bin
        self.dry_run = dry_run

    def is_available(self) -> bool:
        return shutil.which(self.pacman_bin) is not None

    def run_capture(self, args: Sequence[str]) -> CommandResult:
        cmd = [self.pacman_bin, *args]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            return CommandResult(proc.returncode, proc.stdout, proc.stderr)
        except FileNotFoundError:
            return CommandResult(127, "", f"{self.pacman_bin}: command not found")

    def run_interactive(self, args: Sequence[str]) -> int:
        cmd = [self.pacman_bin, *args]
        if self.dry_run:
            print(f"[simulate] {' '.join(cmd)}")
            return 0
        try:
            proc = subprocess.run(cmd, check=False)
            return proc.returncode
        except FileNotFoundError:
            return 127

    def exists_in_sync_db(self, pkg: str) -> bool:
        """Check whether a package or group exists in synced Arch repositories."""
        res = self.run_capture(["-Si", pkg])
        if res.returncode == 0:
            return True
        grp = self.run_capture(["-Sqg", pkg])
        return grp.returncode == 0 and bool(grp.stdout.strip())

    def is_installed(self, pkg: str) -> bool:
        return self.run_capture(["-Q", pkg]).returncode == 0

    def list_upgradable(self) -> list[tuple[str, str, str]]:
        """Return list of (name, current_ver, new_ver) from `pacman -Qu`."""
        res = self.run_capture(["-Qu"])
        if res.returncode != 0:
            return []
        items: list[tuple[str, str, str]] = []
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[2] == "->":
                items.append((parts[0], parts[1], parts[3]))
        return items

    def list_orphans(self) -> list[str]:
        res = self.run_capture(["-Qdtq"])
        if res.returncode != 0:
            return []
        return [line.strip() for line in res.stdout.splitlines() if line.strip()]

    def list_installed(self) -> list[tuple[str, str]]:
        res = self.run_capture(["-Q"])
        if res.returncode != 0:
            return []
        items: list[tuple[str, str]] = []
        for line in res.stdout.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                items.append((parts[0], parts[1]))
        return items

    def list_explicit(self) -> list[str]:
        res = self.run_capture(["-Qeq"])
        return [l.strip() for l in res.stdout.splitlines() if l.strip()] if res.returncode == 0 else []

    def list_auto(self) -> list[str]:
        res = self.run_capture(["-Qdq"])
        return [l.strip() for l in res.stdout.splitlines() if l.strip()] if res.returncode == 0 else []

    def parse_info_blocks(self, text: str) -> list[PackageInfo]:
        blocks = [b.strip() for b in text.strip().split("\n\n") if b.strip()]
        results: list[PackageInfo] = []
        for block in blocks:
            fields: dict[str, str] = {}
            last_key: str | None = None
            for line in block.splitlines():
                if ":" in line and not line.startswith(" "):
                    k, v = line.split(":", 1)
                    last_key = k.strip().lower()
                    fields[last_key] = v.strip()
                elif last_key is not None:
                    fields[last_key] += " " + line.strip()
            name = fields.get("name", "")
            if not name:
                continue
            deps_raw = fields.get("depends on", "None")
            deps = [] if deps_raw == "None" else deps_raw.split()
            req_raw = fields.get("required by", "None")
            reqs = [] if req_raw == "None" else req_raw.split()
            results.append(
                PackageInfo(
                    name=name,
                    version=fields.get("version", ""),
                    repository=fields.get("repository", ""),
                    description=fields.get("description", ""),
                    architecture=fields.get("architecture", ""),
                    url=fields.get("url", ""),
                    installed_size=fields.get("installed size", ""),
                    download_size=fields.get("download size", ""),
                    depends_on=deps,
                    required_by=reqs,
                    install_reason=fields.get("install reason", ""),
                    raw=block,
                )
            )
        return results

    def show_package(self, pkg: str) -> list[PackageInfo]:
        res = self.run_capture(["-Si", pkg])
        if res.returncode != 0:
            res = self.run_capture(["-Qi", pkg])
        if res.returncode != 0:
            return []
        return self.parse_info_blocks(res.stdout)

    def search_sync(self, terms: Sequence[str]) -> list[tuple[str, str, str, str]]:
        """Run `pacman -Ss` and return (repo, name, version, description) tuples."""
        res = self.run_capture(["-Ss", *terms])
        if res.returncode != 0:
            return []
        lines = res.stdout.splitlines()
        items: list[tuple[str, str, str, str]] = []
        i = 0
        while i < len(lines):
            header = lines[i]
            if not header.startswith(" ") and "/" in header:
                repo_pkg, _, rest = header.partition(" ")
                repo, _, name = repo_pkg.partition("/")
                version = rest.split()[0] if rest.split() else ""
                desc = ""
                if i + 1 < len(lines) and lines[i + 1].startswith(" "):
                    desc = lines[i + 1].strip()
                    i += 1
                items.append((repo, name, version, desc))
            i += 1
        return items

    def read_holds(self, holds_conf: Path) -> list[str]:
        if not holds_conf.is_file():
            return []
        held: list[str] = []
        for line in holds_conf.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("IgnorePkg"):
                _, _, rhs = s.partition("=")
                held.extend(rhs.split())
        return sorted(set(held))

    def write_holds(self, holds_conf: Path, packages: list[str]) -> None:
        holds_conf.parent.mkdir(parents=True, exist_ok=True)
        unique = sorted(set(packages))
        if unique:
            content = (
                "# Managed by 67-apt (apt-mark hold / unhold)\n"
                f"IgnorePkg = {' '.join(unique)}\n"
            )
        else:
            content = "# Managed by 67-apt (no held packages)\n"
        holds_conf.write_text(content, encoding="utf-8")

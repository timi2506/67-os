"""CLI entrypoints for 67-apt: apt, apt-get, apt-cache, apt-mark, dpkg, add-apt-repository."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from typing import Sequence

from . import DISTRO_NAME, __version__
from .config import AptConfig
from .deb import convert_deb_to_arch_pkg, inspect_deb
from .mapping import PackageMapper
from .pacman import PacmanBackend
from .sources import add_repository, load_all_sources, sync_sources_to_pacman
from .ui import Console


class AptApp:
    """Core command dispatcher for 67-apt."""

    def __init__(
        self,
        config: AptConfig | None = None,
        backend: PacmanBackend | None = None,
        console: Console | None = None,
        is_root: bool | None = None,
    ) -> None:
        self.config = config or AptConfig.load()
        self.backend = backend or PacmanBackend(pacman_bin=self.config.pacman_bin)
        color_flag = None
        if self.config.color == "always":
            color_flag = True
        elif self.config.color == "never":
            color_flag = False
        self.console = console or Console(color=color_flag)
        self._is_root_override = is_root

    def is_root(self) -> bool:
        if self._is_root_override is not None:
            return self._is_root_override
        return os.geteuid() == 0

    def require_root(self, dry_run: bool) -> bool:
        if dry_run or self.is_root():
            return True
        self.console.error(
            "Could not open lock file /var/lib/pacman/db.lck - open (13: Permission denied)"
        )
        self.console.error("Unable to acquire the dpkg/ALPM frontend lock, are you root?")
        return False

    def make_mapper(self, exact: bool = False) -> PackageMapper:
        use_mapping = self.config.map_debian_names and not exact
        exists_cb = self.backend.exists_in_sync_db if self.backend.is_available() else None
        return PackageMapper(
            custom_aliases=self.config.custom_aliases,
            exists_in_repo=exists_cb,
            enabled=use_mapping,
        )

    def _split_flags_and_args(
        self, argv: Sequence[str]
    ) -> tuple[dict[str, bool], list[str]]:
        """Parse common APT flags regardless of position (before or after subcommand)."""
        flags = {
            "yes": False,
            "quiet": False,
            "dry_run": False,
            "purge": False,
            "reinstall": False,
            "exact": False,
            "fix_broken": False,
            "no_recommends": False,
            "installed": False,
            "upgradable": False,
            "all_versions": False,
            "remove": False,
            "version": False,
            "help": False,
        }
        positional: list[str] = []
        i = 0
        while i < len(argv):
            arg = argv[i]
            if arg == "--":
                positional.extend(argv[i + 1 :])
                break
            if arg in ("-y", "--yes", "--assume-yes"):
                flags["yes"] = True
            elif arg in ("-q", "-qq", "--quiet"):
                flags["quiet"] = True
            elif arg in ("-s", "--simulate", "--dry-run", "--just-print"):
                flags["dry_run"] = True
            elif arg == "--purge":
                flags["purge"] = True
            elif arg == "--reinstall":
                flags["reinstall"] = True
            elif arg in ("--exact", "--no-map"):
                flags["exact"] = True
            elif arg in ("-f", "--fix-broken"):
                flags["fix_broken"] = True
            elif arg in ("--no-install-recommends", "--no-install-suggests"):
                flags["no_recommends"] = True
            elif arg == "--installed":
                flags["installed"] = True
            elif arg == "--upgradable":
                flags["upgradable"] = True
            elif arg in ("-a", "--all-versions"):
                flags["all_versions"] = True
            elif arg in ("-r", "--remove"):
                flags["remove"] = True
            elif arg in ("-v", "--version"):
                flags["version"] = True
            elif arg in ("-h", "--help"):
                flags["help"] = True
            elif arg.startswith("-o") or arg.startswith("--option"):
                # Accept and ignore Debian APT -o Key=Val options gracefully for script compat
                if arg in ("-o", "--option") and i + 1 < len(argv):
                    i += 1
            elif arg.startswith("-t") or arg == "--target-release":
                if arg in ("-t", "--target-release") and i + 1 < len(argv):
                    i += 1
            elif arg.startswith("-") and not arg.startswith("--") and len(arg) > 2:
                # Combined short flags like -yq, -sy
                unknown = False
                for ch in arg[1:]:
                    if ch == "y":
                        flags["yes"] = True
                    elif ch == "q":
                        flags["quiet"] = True
                    elif ch == "s":
                        flags["dry_run"] = True
                    elif ch == "f":
                        flags["fix_broken"] = True
                    elif ch == "r":
                        flags["remove"] = True
                    else:
                        unknown = True
                if unknown:
                    positional.append(arg)
            else:
                positional.append(arg)
            i += 1

        if flags["quiet"]:
            self.console.quiet = True
        if flags["dry_run"]:
            self.backend.dry_run = True
        return flags, positional

    # ------------------------------------------------------------------
    # Command implementations
    # ------------------------------------------------------------------

    def cmd_update(self, flags: dict[str, bool]) -> int:
        if not self.require_root(flags["dry_run"]):
            return 100

        sources = load_all_sources(self.config.sources_list, self.config.sources_dir)
        for idx, src in enumerate(sources, start=1):
            self.console.info(f"Hit:{idx} {src.uri} {src.name}")

        rc = self.backend.run_interactive(["-Sy"])
        if rc != 0:
            self.console.error("Failed to synchronize package databases.")
            return rc

        self.console.reading_lists()
        upgradable = self.backend.list_upgradable()
        if upgradable:
            self.console.info(
                f"{len(upgradable)} packages can be upgraded. "
                "Run 'apt list --upgradable' to see them."
            )
        else:
            self.console.info("All packages are up to date.")
        return 0

    def cmd_upgrade(self, flags: dict[str, bool], full: bool = False) -> int:
        if not self.require_root(flags["dry_run"]):
            return 100
        self.console.reading_lists()
        pacman_args = ["-Syu"]
        if full:
            # Force refresh on full-upgrade/dist-upgrade if requested
            pacman_args = ["-Syyu"]
        if flags["yes"]:
            pacman_args.append("--noconfirm")
        return self.backend.run_interactive(pacman_args)

    def _resolve_targets(
        self, raw_pkgs: list[str], exact: bool
    ) -> tuple[list[str], list[Path], list[str]]:
        """Split requested arguments into Arch repo packages, local .deb files, and local .pkg files."""
        mapper = self.make_mapper(exact=exact)
        repo_pkgs: list[str] = []
        deb_files: list[Path] = []
        pkg_files: list[Path] = []

        for item in raw_pkgs:
            path = Path(item)
            if item.endswith(".deb") and (path.is_file() or "/" in item):
                deb_files.append(path)
                continue
            if item.endswith((".pkg.tar.zst", ".pkg.tar.gz", ".pkg.tar.xz")) and (
                path.is_file() or "/" in item
            ):
                pkg_files.append(path)
                continue

            res = mapper.resolve(item)
            if res.virtual:
                self.console.note(
                    f"Package '{item}' is a virtual/APT-only package already satisfied on {DISTRO_NAME}; skipping."
                )
                continue
            if res.mapped:
                joined = ", ".join(res.targets)
                self.console.note(
                    f"Mapping Debian package '{item}' -> Arch '{joined}' ({res.reason})"
                )
            for t in res.targets:
                if t not in repo_pkgs:
                    repo_pkgs.append(t)
        return repo_pkgs, deb_files, pkg_files

    def cmd_install(
        self, packages: list[str], flags: dict[str, bool], reinstall: bool = False
    ) -> int:
        if not packages and flags["fix_broken"]:
            if not self.require_root(flags["dry_run"]):
                return 100
            self.console.reading_lists()
            self.console.info("Correcting dependencies... Done")
            args = ["-Syu"]
            if flags["yes"]:
                args.append("--noconfirm")
            return self.backend.run_interactive(args)

        if not packages:
            self.console.error("You must specify at least one package to install.")
            return 100

        if not self.require_root(flags["dry_run"]):
            return 100

        self.console.reading_lists()
        repo_pkgs, deb_files, pkg_files = self._resolve_targets(packages, exact=flags["exact"])

        rc = 0
        if repo_pkgs:
            self.console.pkg_block("The following packages will be installed:", repo_pkgs)
            pacman_args = ["-S"]
            if self.config.safe_rolling_upgrade:
                pacman_args = ["-Syu"]
            if not (reinstall or flags["reinstall"]):
                pacman_args.append("--needed")
            if flags["yes"]:
                pacman_args.append("--noconfirm")
            pacman_args.extend(repo_pkgs)
            rc = self.backend.run_interactive(pacman_args)
            if rc != 0:
                return rc

        if pkg_files:
            pacman_args = ["-U"]
            if flags["yes"]:
                pacman_args.append("--noconfirm")
            pacman_args.extend(str(p) for p in pkg_files)
            rc = self.backend.run_interactive(pacman_args)
            if rc != 0:
                return rc

        if deb_files:
            rc = self._install_deb_files(deb_files, flags)
            if rc != 0:
                return rc

        return rc

    def _install_deb_files(self, deb_files: list[Path], flags: dict[str, bool]) -> int:
        mapper = self.make_mapper(exact=flags["exact"])
        with tempfile.TemporaryDirectory(prefix="67apt-install-deb-") as tmp:
            out_dir = Path(tmp)
            converted_pkgs: list[str] = []
            for deb_path in deb_files:
                if not deb_path.is_file():
                    self.console.error(f"Unsupported file {deb_path} given on commandline (not found)")
                    return 100
                try:
                    arch_pkg, meta = convert_deb_to_arch_pkg(
                        deb_path, out_dir, mapper=mapper, include_depends=False
                    )
                except Exception as exc:
                    self.console.error(f"Failed to convert {deb_path}: {exc}")
                    return 1
                self.console.note(
                    f"Converted .deb '{meta.package} ({meta.version})' -> '{arch_pkg.name}'"
                )
                converted_pkgs.append(str(arch_pkg))

            pacman_args = ["-U"]
            if flags["yes"]:
                pacman_args.append("--noconfirm")
            pacman_args.extend(converted_pkgs)
            return self.backend.run_interactive(pacman_args)

    def cmd_remove(
        self, packages: list[str], flags: dict[str, bool], purge: bool = False
    ) -> int:
        if not packages:
            self.console.error("You must specify at least one package to remove.")
            return 100
        if not self.require_root(flags["dry_run"]):
            return 100

        self.console.reading_lists()
        repo_pkgs, _, _ = self._resolve_targets(packages, exact=flags["exact"])
        if not repo_pkgs:
            self.console.info("0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.")
            return 0

        is_purge = purge or flags["purge"]
        self.console.pkg_block(
            "The following packages will be PURGED:"
            if is_purge
            else "The following packages will be REMOVED:",
            repo_pkgs,
        )
        pacman_args = ["-Rns" if is_purge else "-Rs"]
        if flags["yes"]:
            pacman_args.append("--noconfirm")
        pacman_args.extend(repo_pkgs)
        return self.backend.run_interactive(pacman_args)

    def cmd_autoremove(self, flags: dict[str, bool]) -> int:
        if not self.require_root(flags["dry_run"]):
            return 100
        self.console.reading_lists()
        orphans = self.backend.list_orphans()
        if not orphans:
            self.console.info("0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.")
            return 0
        self.console.pkg_block("The following packages will be REMOVED:", orphans)
        pacman_args = ["-Rns"]
        if flags["yes"]:
            pacman_args.append("--noconfirm")
        pacman_args.extend(orphans)
        return self.backend.run_interactive(pacman_args)

    def cmd_search(self, terms: list[str]) -> int:
        if not terms:
            self.console.error("You must give at least one search pattern.")
            return 100
        self.console.info("Sorting... Done")
        self.console.info("Full Text Search... Done")
        results = self.backend.search_sync(terms)
        installed_set = {name for name, _ in self.backend.list_installed()}
        for repo, name, version, desc in results:
            tag = " [installed]" if name in installed_set else ""
            pkg_col = self.console.colors.green(name)
            print(f"{pkg_col}/{repo} {version}{tag}")
            if desc:
                print(f"  {desc}")
        return 0

    def cmd_show(self, packages: list[str], flags: dict[str, bool]) -> int:
        if not packages:
            self.console.error("You must specify at least one package name.")
            return 100
        repo_pkgs, deb_files, _ = self._resolve_targets(packages, exact=flags["exact"])
        found_any = False

        for deb_path in deb_files:
            if not deb_path.is_file():
                self.console.error(f"File not found: {deb_path}")
                continue
            meta = inspect_deb(deb_path)
            found_any = True
            print(f"Package: {meta.package}")
            print(f"Version: {meta.version}")
            print(f"Architecture: {meta.architecture}")
            print(f"Maintainer: {meta.maintainer}")
            if meta.depends:
                print(f"Depends: {', '.join(meta.depends)}")
            if meta.homepage:
                print(f"Homepage: {meta.homepage}")
            print(f"Description: {meta.description}")
            print()

        for pkg in repo_pkgs:
            infos = self.backend.show_package(pkg)
            if not infos:
                self.console.error(f"No packages found matching '{pkg}'")
                continue
            found_any = True
            for info in infos:
                print(f"Package: {info.name}")
                print(f"Version: {info.version}")
                if info.repository:
                    print(f"APT-Sources: {info.repository} (Arch ALPM)")
                if info.architecture:
                    print(f"Architecture: {info.architecture}")
                if info.installed_size:
                    print(f"Installed-Size: {info.installed_size}")
                if info.download_size:
                    print(f"Download-Size: {info.download_size}")
                if info.depends_on:
                    print(f"Depends: {', '.join(info.depends_on)}")
                if info.url:
                    print(f"Homepage: {info.url}")
                print(f"Description: {info.description}")
                print()

        return 0 if found_any else 100

    def cmd_list(self, patterns: list[str], flags: dict[str, bool]) -> int:
        self.console.info("Listing... Done")
        if flags["upgradable"]:
            items = self.backend.list_upgradable()
            for name, cur, new in items:
                if patterns and not any(fnmatch.fnmatch(name, p) for p in patterns):
                    continue
                print(f"{self.console.colors.green(name)}/arch {new} [upgradable from: {cur}]")
            return 0

        if flags["installed"] or not patterns:
            installed = self.backend.list_installed()
            for name, ver in installed:
                if patterns and not any(fnmatch.fnmatch(name, p) for p in patterns):
                    continue
                print(f"{self.console.colors.green(name)}/now {ver} [installed]")
            return 0

        # Otherwise search sync db matching patterns
        results = self.backend.search_sync(patterns)
        installed_set = {n for n, _ in self.backend.list_installed()}
        for repo, name, ver, _ in results:
            tag = " [installed]" if name in installed_set else ""
            print(f"{self.console.colors.green(name)}/{repo} {ver}{tag}")
        return 0

    def cmd_policy(self, packages: list[str], flags: dict[str, bool]) -> int:
        if not packages:
            print("Package files:")
            for src in load_all_sources(self.config.sources_list, self.config.sources_dir):
                print(f" 500 {src.uri} [{src.name}]")
            return 0

        repo_pkgs, _, _ = self._resolve_targets(packages, exact=flags["exact"])
        for pkg in repo_pkgs:
            inst_res = self.backend.run_capture(["-Q", pkg])
            inst_ver = (
                inst_res.stdout.strip().split()[1]
                if inst_res.returncode == 0 and len(inst_res.stdout.split()) >= 2
                else "(none)"
            )
            infos = self.backend.show_package(pkg)
            cand_ver = infos[0].version if infos else "(none)"
            repo = infos[0].repository if infos else "unknown"
            print(f"{pkg}:")
            print(f"  Installed: {inst_ver}")
            print(f"  Candidate: {cand_ver}")
            print("  Version table:")
            if cand_ver != "(none)":
                marker = "***" if inst_ver == cand_ver else "   "
                print(f" {marker} {cand_ver} 500")
                print(f"        500 Arch/{repo} (ALPM)")
        return 0

    def cmd_depends(self, packages: list[str], reverse: bool, flags: dict[str, bool]) -> int:
        if not packages:
            self.console.error("You must specify at least one package name.")
            return 100
        repo_pkgs, _, _ = self._resolve_targets(packages, exact=flags["exact"])
        for pkg in repo_pkgs:
            infos = self.backend.show_package(pkg)
            if not infos:
                self.console.error(f"No packages found matching '{pkg}'")
                continue
            info = infos[0]
            print(info.name)
            if reverse:
                print("Reverse Depends:")
                for dep in info.required_by or []:
                    print(f"  {dep}")
            else:
                for dep in info.depends_on or []:
                    print(f"  Depends: {dep}")
        return 0

    def cmd_clean(self, flags: dict[str, bool], autoclean: bool = False) -> int:
        if not self.require_root(flags["dry_run"]):
            return 100
        pacman_args = ["-Sc" if autoclean else "-Scc"]
        if flags["yes"]:
            pacman_args.append("--noconfirm")
        return self.backend.run_interactive(pacman_args)

    def cmd_download(self, packages: list[str], flags: dict[str, bool]) -> int:
        if not packages:
            self.console.error("You must specify at least one package to download.")
            return 100
        if not self.require_root(flags["dry_run"]):
            return 100
        repo_pkgs, _, _ = self._resolve_targets(packages, exact=flags["exact"])
        args = ["-Sw"]
        if flags["yes"]:
            args.append("--noconfirm")
        args.extend(repo_pkgs)
        return self.backend.run_interactive(args)

    def cmd_edit_sources(self, flags: dict[str, bool]) -> int:
        if not self.require_root(flags["dry_run"]):
            return 100
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano"
        if not shutil.which(editor):
            editor = "vi"
        if flags["dry_run"]:
            print(f"[simulate] {editor} {self.config.sources_list}")
            return 0
        self.config.sources_list.parent.mkdir(parents=True, exist_ok=True)
        if not self.config.sources_list.exists():
            self.config.sources_list.write_text(
                "# 67-OS APT sources.list\n"
                "arch core /etc/pacman.d/mirrorlist\n"
                "arch extra /etc/pacman.d/mirrorlist\n",
                encoding="utf-8",
            )
        rc = subprocess.run([editor, str(self.config.sources_list)], check=False).returncode
        if rc == 0:
            entries = sync_sources_to_pacman(
                self.config.sources_list,
                self.config.sources_dir,
                self.config.repos_conf,
            )
            self.console.info(
                f"Synced {len(entries)} repository entries to {self.config.repos_conf}"
            )
        return rc

    def cmd_hold(self, packages: list[str], unhold: bool, flags: dict[str, bool]) -> int:
        if not packages:
            self.console.error("You must specify at least one package.")
            return 100
        if not self.require_root(flags["dry_run"]):
            return 100
        repo_pkgs, _, _ = self._resolve_targets(packages, exact=flags["exact"])
        held = set(self.backend.read_holds(self.config.holds_conf))
        for pkg in repo_pkgs:
            if unhold:
                held.discard(pkg)
                self.console.info(f"Canceled hold on {pkg}.")
            else:
                held.add(pkg)
                self.console.info(f"{pkg} set on hold.")
        if not flags["dry_run"]:
            self.backend.write_holds(self.config.holds_conf, sorted(held))
        return 0

    def cmd_history(self, limit: int = 30) -> int:
        log_path = Path("/var/log/pacman.log")
        if not log_path.is_file():
            self.console.warn("No package history found (/var/log/pacman.log does not exist).")
            return 0
        lines = [
            line
            for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if "[ALPM] " in line
            and any(k in line for k in ("installed ", "upgraded ", "removed "))
        ]
        for line in lines[-limit:]:
            print(line)
        return 0

    def cmd_doctor(self) -> int:
        print(f"{DISTRO_NAME} 67-apt v{__version__} Diagnostics")
        print("-" * 44)
        print(f"Pacman backend : {'OK' if self.backend.is_available() else 'MISSING'} ({self.config.pacman_bin})")
        print(f"Sources list   : {self.config.sources_list} ({'exists' if self.config.sources_list.is_file() else 'missing'})")
        print(f"Debian mapping : {'enabled' if self.config.map_debian_names else 'disabled'}")
        print(f"Safe rolling   : {'enabled' if self.config.safe_rolling_upgrade else 'disabled'}")
        sources = load_all_sources(self.config.sources_list, self.config.sources_dir)
        print(f"Configured repos: {', '.join(s.name for s in sources) or '(none)'}")
        holds = self.backend.read_holds(self.config.holds_conf)
        print(f"Held packages  : {', '.join(holds) or '(none)'}")
        return 0

    # ------------------------------------------------------------------
    # Entrypoint dispatchers
    # ------------------------------------------------------------------

    def run_apt(self, argv: Sequence[str], prog: str = "apt") -> int:
        flags, pos = self._split_flags_and_args(argv)
        if flags["version"]:
            print(f"{prog} {__version__} ({DISTRO_NAME} Arch/ALPM backend)")
            return 0
        if flags["help"] or not pos:
            self._print_apt_help(prog)
            return 0 if flags["help"] else 1

        cmd = pos[0]
        rest = pos[1:]

        if cmd == "update":
            return self.cmd_update(flags)
        if cmd == "upgrade":
            return self.cmd_upgrade(flags, full=False)
        if cmd in ("full-upgrade", "dist-upgrade"):
            return self.cmd_upgrade(flags, full=True)
        if cmd == "install":
            return self.cmd_install(rest, flags, reinstall=False)
        if cmd == "reinstall":
            return self.cmd_install(rest, flags, reinstall=True)
        if cmd == "remove":
            return self.cmd_remove(rest, flags, purge=False)
        if cmd == "purge":
            return self.cmd_remove(rest, flags, purge=True)
        if cmd == "autoremove":
            return self.cmd_autoremove(flags)
        if cmd == "search":
            return self.cmd_search(rest)
        if cmd == "show":
            return self.cmd_show(rest, flags)
        if cmd == "list":
            return self.cmd_list(rest, flags)
        if cmd == "policy":
            return self.cmd_policy(rest, flags)
        if cmd == "depends":
            return self.cmd_depends(rest, reverse=False, flags=flags)
        if cmd == "rdepends":
            return self.cmd_depends(rest, reverse=True, flags=flags)
        if cmd == "clean":
            return self.cmd_clean(flags, autoclean=False)
        if cmd == "autoclean":
            return self.cmd_clean(flags, autoclean=True)
        if cmd == "download":
            return self.cmd_download(rest, flags)
        if cmd == "edit-sources":
            return self.cmd_edit_sources(flags)
        if cmd == "hold":
            return self.cmd_hold(rest, unhold=False, flags=flags)
        if cmd == "unhold":
            return self.cmd_hold(rest, unhold=True, flags=flags)
        if cmd == "history":
            return self.cmd_history()
        if cmd in ("doctor", "check"):
            return self.cmd_doctor()
        if cmd == "help":
            self._print_apt_help(prog)
            return 0
        if cmd == "version":
            print(f"{prog} {__version__} ({DISTRO_NAME} Arch/ALPM backend)")
            return 0

        self.console.error(f"Invalid operation {cmd}")
        return 100

    def run_apt_cache(self, argv: Sequence[str]) -> int:
        flags, pos = self._split_flags_and_args(argv)
        if flags["version"]:
            print(f"apt-cache {__version__} ({DISTRO_NAME} Arch/ALPM backend)")
            return 0
        if flags["help"] or not pos:
            print(
                "Usage: apt-cache <command> [args]\n\n"
                "Commands:\n"
                "  search <pattern>    Search package descriptions\n"
                "  show <pkg>...       Show readable package record\n"
                "  policy [pkg]...     Show repository/version policy\n"
                "  depends <pkg>...    Show package dependencies\n"
                "  rdepends <pkg>...   Show reverse dependencies\n"
                "  pkgnames [prefix]   List all known package names\n"
                "  stats               Show package database statistics"
            )
            return 0 if flags["help"] else 1

        cmd, rest = pos[0], pos[1:]
        if cmd == "search":
            return self.cmd_search(rest)
        if cmd == "show":
            return self.cmd_show(rest, flags)
        if cmd in ("policy", "madison"):
            return self.cmd_policy(rest, flags)
        if cmd == "depends":
            return self.cmd_depends(rest, reverse=False, flags=flags)
        if cmd == "rdepends":
            return self.cmd_depends(rest, reverse=True, flags=flags)
        if cmd == "pkgnames":
            prefix = rest[0] if rest else ""
            res = self.backend.run_capture(["-Slq"])
            for line in res.stdout.splitlines():
                if not prefix or line.startswith(prefix):
                    print(line)
            return 0
        if cmd == "stats":
            inst = len(self.backend.list_installed())
            avail = len(self.backend.run_capture(["-Slq"]).stdout.splitlines())
            print(f"Total package names (sync): {avail}")
            print(f"Total installed packages  : {inst}")
            return 0

        self.console.error(f"Invalid operation {cmd}")
        return 100

    def run_apt_mark(self, argv: Sequence[str]) -> int:
        flags, pos = self._split_flags_and_args(argv)
        if flags["help"] or not pos:
            print(
                "Usage: apt-mark <auto|manual|hold|unhold|showauto|showmanual|showhold> [pkg...]"
            )
            return 0 if flags["help"] else 1

        cmd, rest = pos[0], pos[1:]
        if cmd == "showmanual":
            for pkg in self.backend.list_explicit():
                print(pkg)
            return 0
        if cmd == "showauto":
            for pkg in self.backend.list_auto():
                print(pkg)
            return 0
        if cmd == "showhold":
            for pkg in self.backend.read_holds(self.config.holds_conf):
                print(pkg)
            return 0
        if cmd == "hold":
            return self.cmd_hold(rest, unhold=False, flags=flags)
        if cmd == "unhold":
            return self.cmd_hold(rest, unhold=True, flags=flags)
        if cmd in ("manual", "auto"):
            if not rest:
                self.console.error("You must specify at least one package.")
                return 100
            if not self.require_root(flags["dry_run"]):
                return 100
            repo_pkgs, _, _ = self._resolve_targets(rest, exact=flags["exact"])
            flag = "--asexplicit" if cmd == "manual" else "--asdeps"
            rc = self.backend.run_interactive(["-D", flag, *repo_pkgs])
            if rc == 0:
                for p in repo_pkgs:
                    self.console.info(f"{p} set to {'manually' if cmd == 'manual' else 'automatically'} installed.")
            return rc

        self.console.error(f"Invalid operation {cmd}")
        return 100

    def run_dpkg(self, argv: Sequence[str]) -> int:
        if not argv or argv[0] in ("-h", "--help"):
            print(
                "dpkg (67-OS ALPM compatibility shim)\n"
                "Usage:\n"
                "  dpkg -i <file.deb>...       Convert & install local .deb package(s)\n"
                "  dpkg -l [pattern]           List installed packages\n"
                "  dpkg -L <pkg>               List files owned by package\n"
                "  dpkg -S <path>              Find package owning a file\n"
                "  dpkg -s <pkg>               Show installed package status\n"
                "  dpkg -r|-P <pkg>            Remove / purge package\n"
                "  dpkg --print-architecture   Print Debian-style architecture name"
            )
            return 0

        op = argv[0]
        rest = list(argv[1:])
        if op == "--print-architecture":
            machine = platform.machine()
            arch_map = {"x86_64": "amd64", "aarch64": "arm64", "i686": "i386"}
            print(arch_map.get(machine, machine))
            return 0
        if op in ("-i", "--install"):
            flags, _ = self._split_flags_and_args([])
            if not self.require_root(flags["dry_run"]):
                return 100
            return self._install_deb_files([Path(p) for p in rest], flags)
        if op in ("-l", "--list"):
            pattern = rest[0] if rest else "*"
            installed = self.backend.list_installed()
            print("Desired=Unknown/Install/Remove/Purge/Hold")
            print("| Status=Not/Inst/Conf-files/Unpacked/halF-conf/Half-inst/trig-aWait/Trig-pend")
            print("|/ Err?=(none)/Reinst-required (Status,Err: uppercase=bad)")
            print("||/ Name                           Version                 Architecture")
            print("+++-==============================-=======================-============")
            machine = platform.machine()
            for name, ver in installed:
                if fnmatch.fnmatch(name, pattern):
                    print(f"ii  {name:<30} {ver:<23} {machine}")
            return 0
        if op in ("-L", "--listfiles"):
            if not rest:
                self.console.error("dpkg -L requires a package name.")
                return 2
            res = self.backend.run_capture(["-Qlq", rest[0]])
            if res.returncode != 0:
                self.console.error(f"package '{rest[0]}' is not installed")
                return 1
            print(res.stdout, end="")
            return 0
        if op in ("-S", "--search"):
            if not rest:
                self.console.error("dpkg -S requires a filename pattern.")
                return 2
            res = self.backend.run_capture(["-Qo", rest[0]])
            if res.returncode != 0:
                self.console.error(f"no path found matching pattern {rest[0]}")
                return 1
            print(res.stdout, end="")
            return 0
        if op in ("-s", "--status"):
            if not rest:
                self.console.error("dpkg -s requires a package name.")
                return 2
            flags, _ = self._split_flags_and_args([])
            return self.cmd_show(rest, flags)
        if op in ("-r", "--remove", "-P", "--purge"):
            flags, _ = self._split_flags_and_args([])
            return self.cmd_remove(rest, flags, purge=(op in ("-P", "--purge")))
        if op == "--version":
            print(f"dpkg {__version__} ({DISTRO_NAME} ALPM compatibility layer)")
            return 0

        self.console.error(f"Unsupported dpkg option: {op}")
        return 2

    def run_add_apt_repository(self, argv: Sequence[str]) -> int:
        flags, pos = self._split_flags_and_args(argv)
        if flags["help"] or not pos:
            print(
                "Usage: add-apt-repository [-y] [-r|--remove] <repo>\n\n"
                "Examples:\n"
                "  sudo add-apt-repository multilib\n"
                "  sudo add-apt-repository myrepo=https://example.com/repo/x86_64\n"
                "  sudo add-apt-repository --remove multilib"
            )
            return 0 if flags["help"] else 1
        if not self.require_root(flags["dry_run"]):
            return 100

        repo_spec = " ".join(pos)
        if flags["dry_run"]:
            action = "remove" if flags["remove"] else "add"
            print(f"[simulate] {action} repository: {repo_spec}")
            return 0
        try:
            target, name = add_repository(
                repo_spec, self.config.sources_dir, remove=flags["remove"]
            )
        except ValueError as exc:
            self.console.error(str(exc))
            return 1

        sync_sources_to_pacman(
            self.config.sources_list,
            self.config.sources_dir,
            self.config.repos_conf,
        )
        if flags["remove"]:
            self.console.info(f"Removed repository '{name}' ({target}).")
        else:
            self.console.info(f"Added repository '{name}' in {target}.")
        return 0

    def _print_apt_help(self, prog: str) -> None:
        print(
            f"{prog} {__version__} ({DISTRO_NAME} — Arch Linux with APT)\n"
            f"Usage: {prog} [options] command [args...]\n\n"
            "Most used commands:\n"
            "  update          Update list of available packages (pacman -Sy)\n"
            "  upgrade         Upgrade the system (pacman -Syu)\n"
            "  full-upgrade    Force refresh & full system upgrade (pacman -Syyu)\n"
            "  install <pkg>   Install Arch packages, Debian names, or local .deb files\n"
            "  reinstall <pkg> Reinstall packages\n"
            "  remove <pkg>    Remove packages (pacman -Rs)\n"
            "  purge <pkg>     Remove packages and config backups (pacman -Rns)\n"
            "  autoremove      Remove unused orphan dependencies\n"
            "  search <term>   Search available packages\n"
            "  show <pkg>      Show package details\n"
            "  list            List packages (--installed, --upgradable)\n"
            "  policy [pkg]    Display installed vs candidate version\n"
            "  depends <pkg>   Show package dependencies\n"
            "  rdepends <pkg>  Show reverse dependencies\n"
            "  hold / unhold   Pin or unpin package upgrades\n"
            "  clean/autoclean Clear downloaded package cache\n"
            "  edit-sources    Edit /etc/apt/sources.list and sync to pacman\n"
            "  history         Show recent package transactions\n"
            "  doctor          Inspect 67-apt and ALPM backend status\n\n"
            "Options:\n"
            "  -y, --yes       Automatic yes to prompts\n"
            "  -s, --dry-run   Simulate actions without modifying the system\n"
            "  -q, --quiet     Reduce console output\n"
            "  --exact         Disable Debian-to-Arch package name mapping\n"
            "  -v, --version   Show version information"
        )


def main_apt(argv: Sequence[str] | None = None) -> int:
    app = AptApp()
    return app.run_apt(sys.argv[1:] if argv is None else argv, prog="apt")


def main_apt_get(argv: Sequence[str] | None = None) -> int:
    app = AptApp()
    return app.run_apt(sys.argv[1:] if argv is None else argv, prog="apt-get")


def main_apt_cache(argv: Sequence[str] | None = None) -> int:
    app = AptApp()
    return app.run_apt_cache(sys.argv[1:] if argv is None else argv)


def main_apt_mark(argv: Sequence[str] | None = None) -> int:
    app = AptApp()
    return app.run_apt_mark(sys.argv[1:] if argv is None else argv)


def main_dpkg(argv: Sequence[str] | None = None) -> int:
    app = AptApp()
    return app.run_dpkg(sys.argv[1:] if argv is None else argv)


def main_add_apt_repository(argv: Sequence[str] | None = None) -> int:
    app = AptApp()
    return app.run_add_apt_repository(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main_apt())

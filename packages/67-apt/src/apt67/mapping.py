"""Debian/Ubuntu to Arch Linux package name mapper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


# Comprehensive built-in Debian/Ubuntu -> Arch package mapping.
# Empty list means the package is virtual / already satisfied on Arch Linux.
BUILTIN_PACKAGE_MAP: dict[str, list[str]] = {
    # Build & toolchain
    "build-essential": ["base-devel"],
    "software-properties-common": ["base-devel"],
    "pkg-config": ["pkgconf"],
    "g++": ["gcc"],
    "libc6-dev": ["glibc"],
    "linux-headers-generic": ["linux-headers"],
    "ninja-build": ["ninja"],
    "cmake": ["cmake"],
    "gdb": ["gdb"],
    "autoconf": ["autoconf"],
    "automake": ["automake"],
    "libtool": ["libtool"],
    # Virtual / APT-only compatibility packages
    "apt-transport-https": [],
    "gnupg2": ["gnupg"],
    "lsb-release": ["lsb-release"],
    # Python ecosystem
    "python3": ["python"],
    "python3-pip": ["python-pip"],
    "python3-venv": ["python"],
    "python3-dev": ["python"],
    "python3-setuptools": ["python-setuptools"],
    "python3-wheel": ["python-wheel"],
    "python3-pytest": ["python-pytest"],
    "python3-requests": ["python-requests"],
    "python3-numpy": ["python-numpy"],
    "python3-scipy": ["python-scipy"],
    "python3-yaml": ["python-yaml"],
    "python3-gi": ["python-gobject"],
    "python-is-python3": ["python"],
    # Networking & servers
    "openssh-server": ["openssh"],
    "openssh-client": ["openssh"],
    "net-tools": ["net-tools"],
    "iputils-ping": ["iputils"],
    "dnsutils": ["bind"],
    "bind9-dnsutils": ["bind"],
    "netcat-openbsd": ["openbsd-netcat"],
    "netcat-traditional": ["gnu-netcat"],
    "apache2": ["apache"],
    "nginx-full": ["nginx"],
    "postgresql-client": ["postgresql"],
    "mariadb-server": ["mariadb"],
    "mariadb-client": ["mariadb-clients"],
    "redis-server": ["redis"],
    "redis-tools": ["redis"],
    "isc-dhcp-client": ["dhclient"],
    "network-manager": ["networkmanager"],
    "wpasupplicant": ["wpa_supplicant"],
    "ufw": ["ufw"],
    "wireguard-tools": ["wireguard-tools"],
    # Libraries & -dev packages (Arch ships headers in main library packages)
    "libssl-dev": ["openssl"],
    "zlib1g-dev": ["zlib"],
    "libffi-dev": ["libffi"],
    "libbz2-dev": ["bzip2"],
    "libreadline-dev": ["readline"],
    "libsqlite3-dev": ["sqlite"],
    "libncurses5-dev": ["ncurses"],
    "libncursesw5-dev": ["ncurses"],
    "liblzma-dev": ["xz"],
    "libxml2-dev": ["libxml2"],
    "libxslt1-dev": ["libxslt"],
    "libcurl4-openssl-dev": ["curl"],
    "libpq-dev": ["postgresql-libs"],
    "libjpeg-dev": ["libjpeg-turbo"],
    "libpng-dev": ["libpng"],
    "libfreetype6-dev": ["freetype2"],
    "libgtk-3-dev": ["gtk3"],
    "libgtk-4-dev": ["gtk4"],
    "libglib2.0-dev": ["glib2"],
    "libdbus-1-dev": ["dbus"],
    "libudev-dev": ["systemd-libs"],
    "libx11-dev": ["libx11"],
    "libwayland-dev": ["wayland"],
    "libvulkan-dev": ["vulkan-headers", "vulkan-icd-loader"],
    "libgl1-mesa-dev": ["mesa"],
    "libsdl2-dev": ["sdl2"],
    "libasound2-dev": ["alsa-lib"],
    "libpulse-dev": ["libpulse"],
    "libfuse2": ["fuse2"],
    "libfuse3-dev": ["fuse3"],
    # Languages & runtimes
    "default-jdk": ["jdk-openjdk"],
    "default-jre": ["jre-openjdk"],
    "openjdk-17-jdk": ["jdk17-openjdk"],
    "openjdk-21-jdk": ["jdk21-openjdk"],
    "golang-go": ["go"],
    "golang": ["go"],
    "rustc": ["rust"],
    "cargo": ["rust"],
    "nodejs": ["nodejs"],
    "npm": ["npm"],
    "ruby-full": ["ruby"],
    "php-cli": ["php"],
    # Containers & virtualization
    "docker.io": ["docker"],
    "docker-ce": ["docker"],
    "docker-compose-plugin": ["docker-compose"],
    "qemu-kvm": ["qemu-full"],
    "qemu-system-x86": ["qemu-system-x86"],
    "libvirt-daemon-system": ["libvirt"],
    "virt-manager": ["virt-manager"],
    # CLI utilities
    "fd-find": ["fd"],
    "bat": ["bat"],
    "ripgrep": ["ripgrep"],
    "vim-nox": ["vim"],
    "neovim": ["neovim"],
    "p7zip-full": ["7zip"],
    "unzip": ["unzip"],
    "zip": ["zip"],
    "xz-utils": ["xz"],
    "bzip2": ["bzip2"],
    "gzip": ["gzip"],
    "zstd": ["zstd"],
    "tar": ["tar"],
    "man-db": ["man-db"],
    "manpages": ["man-pages"],
    "locales": ["glibc"],
    "tzdata": ["tzdata"],
    "cron": ["cronie"],
    "rsyslog": ["rsyslog"],
    "pciutils": ["pciutils"],
    "usbutils": ["usbutils"],
    "lsof": ["lsof"],
    "strace": ["strace"],
    "htop": ["htop"],
    "btop": ["btop"],
    "fastfetch": ["fastfetch"],
    "neofetch": ["fastfetch"],
    "tree": ["tree"],
    "jq": ["jq"],
    "tmux": ["tmux"],
    "git": ["git"],
    "curl": ["curl"],
    "wget": ["wget"],
    # Desktop environments & media
    "ubuntu-desktop": ["gnome"],
    "gnome-core": ["gnome"],
    "kde-plasma-desktop": ["plasma"],
    "kde-standard": ["plasma"],
    "kde-full": ["plasma", "kde-applications"],
    "xfce4": ["xfce4", "xfce4-goodies"],
    "xorg": ["xorg"],
    "xserver-xorg": ["xorg-server"],
    "pulseaudio": ["pipewire-pulse"],
    "pipewire": ["pipewire", "pipewire-pulse", "wireplumber"],
    "chromium-browser": ["chromium"],
    "firefox-esr": ["firefox"],
    "vlc": ["vlc"],
    "ffmpeg": ["ffmpeg"],
    "imagemagick": ["imagemagick"],
    "fonts-dejavu": ["ttf-dejavu"],
    "fonts-liberation": ["ttf-liberation"],
    "fonts-noto": ["noto-fonts"],
    "fonts-noto-color-emoji": ["noto-fonts-emoji"],
    "fonts-jetbrains-mono": ["ttf-jetbrains-mono"],
}


@dataclass
class MappingResult:
    """Result of resolving a requested package name to Arch package(s)."""

    original: str
    targets: list[str]
    mapped: bool
    virtual: bool = False
    reason: str = ""


class PackageMapper:
    """Resolves Debian/Ubuntu package names to Arch Linux package names."""

    def __init__(
        self,
        custom_aliases: dict[str, list[str]] | None = None,
        exists_in_repo: Callable[[str], bool] | None = None,
        enabled: bool = True,
    ) -> None:
        self.custom_aliases = custom_aliases or {}
        self.exists_in_repo = exists_in_repo
        self.enabled = enabled

    def resolve(self, name: str) -> MappingResult:
        """Resolve a single package specifier (stripping optional Debian =version or :arch)."""
        clean = name.strip()
        if not clean:
            return MappingResult(original=name, targets=[], mapped=False)

        # Strip Debian pinned version like pkg=1.2.3 (Arch uses rolling latest)
        if "=" in clean and not clean.startswith(("/", "./", "../")):
            clean = clean.split("=", 1)[0]

        # Strip Debian arch suffix like :amd64 / :any
        if ":" in clean and not clean.startswith(("/", "./", "../")):
            base, suffix = clean.split(":", 1)
            if suffix in ("amd64", "i386", "arm64", "armhf", "all", "any", "native"):
                clean = base

        if not self.enabled:
            return MappingResult(original=name, targets=[clean], mapped=(clean != name))

        # 1. User/system custom alias override always wins
        if clean in self.custom_aliases:
            targets = list(self.custom_aliases[clean])
            return MappingResult(
                original=name,
                targets=targets,
                mapped=True,
                virtual=(len(targets) == 0),
                reason="custom alias",
            )

        # 2. Built-in mapping table
        if clean in BUILTIN_PACKAGE_MAP:
            targets = list(BUILTIN_PACKAGE_MAP[clean])
            # If the exact name exists in Arch and maps to itself, mark unmapped
            if targets == [clean]:
                return MappingResult(original=name, targets=targets, mapped=False)
            return MappingResult(
                original=name,
                targets=targets,
                mapped=True,
                virtual=(len(targets) == 0),
                reason="Debian compatibility map",
            )

        # 3. If it directly exists in Arch repos, keep as-is
        if self.exists_in_repo and self.exists_in_repo(clean):
            return MappingResult(original=name, targets=[clean], mapped=False)

        # 4. Smart heuristics when checking against live Arch repos (or pure pattern fallback)
        candidates = self._heuristic_candidates(clean)
        if self.exists_in_repo:
            for cand in candidates:
                if self.exists_in_repo(cand):
                    return MappingResult(
                        original=name,
                        targets=[cand],
                        mapped=True,
                        reason="heuristic match",
                    )

        return MappingResult(original=name, targets=[clean], mapped=(clean != name))

    @staticmethod
    def _heuristic_candidates(name: str) -> list[str]:
        candidates: list[str] = []
        # python3-foo -> python-foo
        if name.startswith("python3-"):
            candidates.append("python-" + name[len("python3-") :])
        # libfoo-dev -> libfoo, foo
        if name.endswith("-dev"):
            stem = name[: -len("-dev")]
            candidates.append(stem)
            if stem.startswith("lib") and len(stem) > 3:
                candidates.append(stem[3:])
            # strip trailing ABI digits e.g. libpng16 -> libpng
            stripped = stem.rstrip("0123456789.")
            if stripped and stripped != stem:
                candidates.append(stripped)
                if stripped.startswith("lib") and len(stripped) > 3:
                    candidates.append(stripped[3:])
        # fonts-foo -> ttf-foo, otf-foo
        if name.startswith("fonts-"):
            stem = name[len("fonts-") :]
            candidates.append(f"ttf-{stem}")
            candidates.append(f"otf-{stem}")
        # foo-bin -> foo
        if name.endswith("-bin"):
            candidates.append(name[: -len("-bin")])
        return candidates

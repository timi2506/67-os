"""Native .deb to Arch Linux .pkg.tar.gz converter for 67-apt."""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

from .mapping import PackageMapper


AR_MAGIC = b"!<arch>\n"

ARCH_MAP = {
    "amd64": "x86_64",
    "x86_64": "x86_64",
    "arm64": "aarch64",
    "aarch64": "aarch64",
    "i386": "i686",
    "all": "any",
    "any": "any",
}

# Arch Linux /usr-merge path remappings so converted .deb files never conflict
# with Arch's root symlinks (/bin -> usr/bin, /lib -> usr/lib, etc.).
PATH_PREFIX_REMAP = (
    ("bin/", "usr/bin/"),
    ("sbin/", "usr/bin/"),
    ("usr/sbin/", "usr/bin/"),
    ("lib/", "usr/lib/"),
    ("lib64/", "usr/lib/"),
    ("usr/lib64/", "usr/lib/"),
)


@dataclass
class DebMetadata:
    """Parsed metadata from a .deb archive's DEBIAN/control file."""

    package: str
    version: str
    architecture: str = "any"
    description: str = "Converted Debian package"
    maintainer: str = "67-apt converter"
    homepage: str = ""
    depends: list[str] = field(default_factory=list)
    installed_size: int = 0


def parse_ar_archive(data: bytes) -> dict[str, bytes]:
    """Parse a Unix `ar` archive (used by .deb files) into member name -> bytes."""
    if not data.startswith(AR_MAGIC):
        raise ValueError("Not a valid .deb (ar) archive: missing !<arch> magic header")

    members: dict[str, bytes] = {}
    pos = len(AR_MAGIC)
    total = len(data)

    while pos + 60 <= total:
        header = data[pos : pos + 60]
        pos += 60
        if header[58:60] != b"`\n":
            raise ValueError(f"Corrupt ar member header at byte offset {pos - 60}")
        raw_name = header[0:16].decode("ascii", errors="replace").strip()
        if raw_name.endswith("/"):
            raw_name = raw_name[:-1]
        size_str = header[48:58].decode("ascii", errors="replace").strip()
        size = int(size_str)
        if pos + size > total:
            raise ValueError(f"Truncated ar member '{raw_name}'")
        members[raw_name] = data[pos : pos + size]
        pos += size
        if size % 2 == 1 and pos < total:
            pos += 1  # ar members are 2-byte aligned

    return members


def _decompress_zstd(blob: bytes) -> bytes:
    """Decompress zstd bytes using the system `zstd` CLI (always installed on Arch)."""
    zstd_bin = shutil.which("zstd")
    if not zstd_bin:
        raise RuntimeError("zstd is required to extract .zst members inside this .deb package")
    proc = subprocess.run(
        [zstd_bin, "-d", "-c"],
        input=blob,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"zstd decompression failed: {proc.stderr.decode(errors='replace')}")
    return proc.stdout


def _open_tar_member(member_name: str, blob: bytes) -> tarfile.TarFile:
    """Open a control.tar.* or data.tar.* member from raw bytes."""
    if member_name.endswith(".zst"):
        raw = _decompress_zstd(blob)
        return tarfile.open(fileobj=io.BytesIO(raw), mode="r:")
    return tarfile.open(fileobj=io.BytesIO(blob), mode="r:*")


def parse_control_text(text: str) -> DebMetadata:
    """Parse Debian RFC822-style control file text."""
    fields: dict[str, str] = {}
    current_key: str | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line[0] in (" ", "\t") and current_key is not None:
            fields[current_key] += "\n" + line.strip()
        elif ":" in line:
            key, val = line.split(":", 1)
            current_key = key.strip().lower()
            fields[current_key] = val.strip()

    pkg = fields.get("package", "").strip()
    ver = fields.get("version", "").strip()
    if not pkg or not ver:
        raise ValueError("Invalid DEBIAN/control: missing Package or Version")

    raw_desc = fields.get("description", "Converted Debian package").splitlines()[0].strip()
    raw_deps = fields.get("depends", "")
    depends: list[str] = []
    if raw_deps:
        for item in raw_deps.split(","):
            # Take primary alternative in `foo | bar` and strip version constraints `(>= 1.0)`
            primary = item.split("|", 1)[0].strip()
            primary = re.sub(r"\s*\([^)]*\)", "", primary).strip()
            if primary:
                depends.append(primary)

    try:
        installed_size = int(fields.get("installed-size", "0")) * 1024
    except ValueError:
        installed_size = 0

    return DebMetadata(
        package=pkg,
        version=ver,
        architecture=fields.get("architecture", "all").strip(),
        description=raw_desc,
        maintainer=fields.get("maintainer", "67-apt converter").strip(),
        homepage=fields.get("homepage", "").strip(),
        depends=depends,
        installed_size=installed_size,
    )


def inspect_deb(deb_path: Path) -> DebMetadata:
    """Inspect a .deb file and return its DebMetadata without installing."""
    members = parse_ar_archive(deb_path.read_bytes())
    control_name = next((n for n in members if n.startswith("control.tar")), None)
    if not control_name:
        raise ValueError(f"{deb_path} is missing control.tar.*")

    with _open_tar_member(control_name, members[control_name]) as tf:
        control_member = None
        for m in tf.getmembers():
            if m.name.lstrip("./") == "control":
                control_member = m
                break
        if control_member is None:
            raise ValueError(f"{deb_path} control archive is missing 'control' file")
        extracted = tf.extractfile(control_member)
        if extracted is None:
            raise ValueError("Could not read control file from .deb")
        control_text = extracted.read().decode("utf-8", errors="replace")

    return parse_control_text(control_text)


def sanitize_arch_pkgver(deb_version: str) -> str:
    """Convert a Debian version string (e.g. '1:2.3.4-1ubuntu2') into a valid Arch pkgver-pkgrel."""
    cleaned = deb_version.strip()
    # Replace Debian epoch ':' and '-' or '~' safely for pacman
    if "-" in cleaned:
        upstream, rev = cleaned.rsplit("-", 1)
    else:
        upstream, rev = cleaned, "1"
    upstream = re.sub(r"[^a-zA-Z0-9._+]", "_", upstream)
    rev = re.sub(r"[^a-zA-Z0-9._]", "_", rev) or "1"
    return f"{upstream}-{rev}"


def normalize_arch_path(member_path: str) -> str | None:
    """Normalize a .deb tar member path for Arch Linux's /usr-merged filesystem."""
    rel = member_path.lstrip("/")
    while rel.startswith("./"):
        rel = rel[2:]
    if not rel or rel == ".":
        return None
    parts = Path(rel).parts
    if ".." in parts:
        raise ValueError(f"Unsafe path traversal in .deb archive: {member_path}")

    for src_prefix, dst_prefix in PATH_PREFIX_REMAP:
        if rel == src_prefix.rstrip("/"):
            return dst_prefix.rstrip("/")
        if rel.startswith(src_prefix):
            return dst_prefix + rel[len(src_prefix) :]
    return rel


def convert_deb_to_arch_pkg(
    deb_path: Path,
    output_dir: Path,
    mapper: PackageMapper | None = None,
    include_depends: bool = False,
) -> tuple[Path, DebMetadata]:
    """Convert a .deb file into an installable Arch .pkg.tar.gz package.

    Args:
        deb_path: Path to the source .deb archive.
        output_dir: Directory where the converted .pkg.tar.gz will be written.
        mapper: Optional PackageMapper to translate Debian dependency names.
        include_depends: Whether to emit mapped Debian Depends into .PKGINFO.
            Defaults to False for standalone/offline .deb compatibility unless
            explicitly requested or verified against live Arch repos.
    """
    members = parse_ar_archive(deb_path.read_bytes())
    meta = inspect_deb(deb_path)

    data_name = next((n for n in members if n.startswith("data.tar")), None)
    if not data_name:
        raise ValueError(f"{deb_path} is missing data.tar.*")

    arch_pkgname = re.sub(r"[^a-z0-9@._+-]", "-", meta.package.lower())
    arch_pkgver = sanitize_arch_pkgver(meta.version)
    arch_arch = ARCH_MAP.get(meta.architecture, "any")

    mapped_deps: list[str] = []
    if include_depends and meta.depends:
        pkg_mapper = mapper or PackageMapper()
        for dep in meta.depends:
            res = pkg_mapper.resolve(dep)
            for target in res.targets:
                if target not in mapped_deps:
                    mapped_deps.append(target)

    output_dir.mkdir(parents=True, exist_ok=True)
    out_pkg = output_dir / f"{arch_pkgname}-{arch_pkgver}-{arch_arch}.pkg.tar.gz"

    with tempfile.TemporaryDirectory(prefix="67apt-deb-") as tmp:
        stage_dir = Path(tmp) / "root"
        stage_dir.mkdir()
        total_size = 0

        with _open_tar_member(data_name, members[data_name]) as tf:
            for item in tf.getmembers():
                norm = normalize_arch_path(item.name)
                if not norm:
                    continue
                dest = stage_dir / norm
                if item.isdir():
                    dest.mkdir(parents=True, exist_ok=True)
                elif item.issym():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if dest.exists() or dest.is_symlink():
                        dest.unlink()
                    os.symlink(item.linkname, dest)
                elif item.isreg():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    src_f = tf.extractfile(item)
                    if src_f is not None:
                        content = src_f.read()
                        dest.write_bytes(content)
                        os.chmod(dest, item.mode & 0o7777)
                        total_size += len(content)

        size_bytes = total_size or meta.installed_size
        pkginfo_lines = [
            f"# Generated by 67-apt from {deb_path.name}",
            f"pkgname = {arch_pkgname}",
            f"pkgbase = {arch_pkgname}",
            f"pkgver = {arch_pkgver}",
            f"pkgdesc = {meta.description}",
            f"url = {meta.homepage or 'https://github.com/timi2506/67-os'}",
            f"builddate = {int(time.time())}",
            f"packager = 67-apt <{meta.maintainer}>",
            f"size = {size_bytes}",
            f"arch = {arch_arch}",
        ]
        for dep in mapped_deps:
            pkginfo_lines.append(f"depend = {dep}")
        pkginfo_bytes = ("\n".join(pkginfo_lines) + "\n").encode("utf-8")

        with tarfile.open(out_pkg, "w:gz") as out_tf:
            info = tarfile.TarInfo(name=".PKGINFO")
            info.size = len(pkginfo_bytes)
            info.mtime = int(time.time())
            info.mode = 0o644
            out_tf.addfile(info, io.BytesIO(pkginfo_bytes))

            for root, dirs, files in os.walk(stage_dir):
                dirs.sort()
                files.sort()
                root_path = Path(root)
                for d in dirs:
                    full = root_path / d
                    arcname = full.relative_to(stage_dir).as_posix()
                    out_tf.add(full, arcname=arcname, recursive=False)
                for f in files:
                    full = root_path / f
                    arcname = full.relative_to(stage_dir).as_posix()
                    out_tf.add(full, arcname=arcname, recursive=False)

    return out_pkg, meta

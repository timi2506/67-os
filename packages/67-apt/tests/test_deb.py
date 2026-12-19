"""Tests for native .deb archive parsing and Arch .pkg.tar.gz conversion."""

from __future__ import annotations

import io
from pathlib import Path
import tarfile
import pytest

from apt67.deb import (
    AR_MAGIC,
    convert_deb_to_arch_pkg,
    inspect_deb,
    normalize_arch_path,
    parse_ar_archive,
    sanitize_arch_pkgver,
)


def _ar_entry(name: str, payload: bytes) -> bytes:
    header = (
        f"{name:<16}"
        f"{'0':<12}"
        f"{'0':<6}"
        f"{'0':<6}"
        f"{'100644':<8}"
        f"{len(payload):<10}"
        "`\n"
    ).encode("ascii")
    assert len(header) == 60
    pad = b"\n" if len(payload) % 2 == 1 else b""
    return header + payload + pad


def build_synthetic_deb(dest: Path, files: dict[str, bytes] | None = None) -> Path:
    """Create a valid minimal .deb file in-memory for testing."""
    control_text = (
        "Package: hello-67\n"
        "Version: 1:2.4.0-1ubuntu1\n"
        "Architecture: amd64\n"
        "Maintainer: Test Maintainer <test@67os.org>\n"
        "Depends: libssl-dev (>= 3.0), python3-pip\n"
        "Homepage: https://github.com/timi2506/67-os\n"
        "Description: Sample Debian tool for 67-OS\n"
        " Extended description line.\n"
    ).encode("utf-8")

    control_buf = io.BytesIO()
    with tarfile.open(fileobj=control_buf, mode="w:gz") as tf:
        info = tarfile.TarInfo(name="./control")
        info.size = len(control_text)
        tf.addfile(info, io.BytesIO(control_text))

    data_buf = io.BytesIO()
    payload_files = files or {
        "./bin/hello-67": b"#!/bin/sh\necho hello\n",
        "./lib/libhello.so": b"ELF",
        "./usr/share/doc/hello-67/README": b"hello docs\n",
    }
    with tarfile.open(fileobj=data_buf, mode="w:gz") as tf:
        for path, content in payload_files.items():
            info = tarfile.TarInfo(name=path)
            info.size = len(content)
            info.mode = 0o755 if "bin/" in path else 0o644
            tf.addfile(info, io.BytesIO(content))

    deb_bytes = (
        AR_MAGIC
        + _ar_entry("debian-binary", b"2.0\n")
        + _ar_entry("control.tar.gz", control_buf.getvalue())
        + _ar_entry("data.tar.gz", data_buf.getvalue())
    )
    dest.write_bytes(deb_bytes)
    return dest


def test_parse_and_inspect_deb(tmp_path: Path):
    deb_file = build_synthetic_deb(tmp_path / "hello-67_2.4.0_amd64.deb")
    members = parse_ar_archive(deb_file.read_bytes())
    assert "debian-binary" in members
    assert "control.tar.gz" in members
    assert "data.tar.gz" in members

    meta = inspect_deb(deb_file)
    assert meta.package == "hello-67"
    assert meta.version == "1:2.4.0-1ubuntu1"
    assert meta.architecture == "amd64"
    assert meta.depends == ["libssl-dev", "python3-pip"]


def test_normalize_arch_paths_and_security():
    assert normalize_arch_path("./bin/foo") == "usr/bin/foo"
    assert normalize_arch_path("/sbin/bar") == "usr/bin/bar"
    assert normalize_arch_path("usr/sbin/baz") == "usr/bin/baz"
    assert normalize_arch_path("./lib/libx.so") == "usr/lib/libx.so"
    assert normalize_arch_path("./usr/share/test.txt") == "usr/share/test.txt"

    with pytest.raises(ValueError, match="path traversal"):
        normalize_arch_path("../../etc/passwd")


def test_sanitize_arch_pkgver():
    assert sanitize_arch_pkgver("1:2.4.0-1ubuntu1") == "1_2.4.0-1ubuntu1"
    assert sanitize_arch_pkgver("3.1.2") == "3.1.2-1"


def test_convert_deb_to_arch_pkg(tmp_path: Path):
    deb_file = build_synthetic_deb(tmp_path / "hello-67.deb")
    out_dir = tmp_path / "out"
    arch_pkg, meta = convert_deb_to_arch_pkg(deb_file, out_dir, include_depends=True)

    assert arch_pkg.is_file()
    assert arch_pkg.name == "hello-67-1_2.4.0-1ubuntu1-x86_64.pkg.tar.gz"
    assert meta.package == "hello-67"

    with tarfile.open(arch_pkg, "r:gz") as tf:
        names = tf.getnames()
        assert ".PKGINFO" in names
        assert "usr/bin/hello-67" in names
        assert "usr/lib/libhello.so" in names
        assert "usr/share/doc/hello-67/README" in names

        pkginfo = tf.extractfile(".PKGINFO").read().decode("utf-8")
        assert "pkgname = hello-67" in pkginfo
        assert "arch = x86_64" in pkginfo
        assert "depend = openssl" in pkginfo
        assert "depend = python-pip" in pkginfo

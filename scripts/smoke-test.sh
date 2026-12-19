#!/usr/bin/env bash
# Validate shell scripts, PKGBUILDs, ArchISO profile, JSON configs, and Python unit tests.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> 1. Checking bash script & PKGBUILD syntax"
bash -n "${ROOT_DIR}/scripts/"*.sh
bash -n "${ROOT_DIR}/archiso/profiledef.sh"
bash -n "${ROOT_DIR}/archiso/airootfs/root/.automated_script.sh"
bash -n "${ROOT_DIR}/archiso/airootfs/usr/local/bin/choose-mirror"
bash -n "${ROOT_DIR}/packages/67-apt/PKGBUILD"
bash -n "${ROOT_DIR}/packages/67-apt/67-apt.install"
bash -n "${ROOT_DIR}/packages/67-os-release/PKGBUILD"
bash -n "${ROOT_DIR}/packages/67-os-release/67-os-release.install"
bash -n "${ROOT_DIR}/packages/67-os-release/files/67-apply-branding"
bash -n "${ROOT_DIR}/packages/67-installer/PKGBUILD"
bash -n "${ROOT_DIR}/packages/67-installer/files/67-install"

echo "==> 2. Validating JSON and TOML configs"
python3 - <<PY
import json, tomllib
from pathlib import Path

root = Path("${ROOT_DIR}")
json.loads((root / "packages/67-installer/files/archinstall-defaults.json").read_text())
tomllib.loads((root / "packages/67-apt/etc/apt/67-apt.conf").read_text())
tomllib.loads((root / "packages/67-apt/etc/apt/aliases.toml").read_text())
print("All JSON and TOML files parsed successfully.")
PY

echo "==> 3. Validating ArchISO profile structure"
required_paths=(
    "archiso/profiledef.sh"
    "archiso/pacman.conf"
    "archiso/packages.x86_64"
    "archiso/bootstrap_packages.x86_64"
    "archiso/syslinux/syslinux.cfg"
    "archiso/syslinux/archiso_sys.cfg"
    "archiso/efiboot/loader/loader.conf"
    "archiso/efiboot/loader/entries/01-67os-x86_64-linux.conf"
    "archiso/airootfs/etc/mkinitcpio.conf.d/archiso.conf"
    "archiso/airootfs/etc/mkinitcpio.d/linux.preset"
)
for rel in "${required_paths[@]}"; do
    if [[ ! -f "${ROOT_DIR}/${rel}" ]]; then
        echo "E: Missing required ArchISO file: ${rel}" >&2
        exit 1
    fi
done

echo "==> 4. Running 67-apt unit test suite"
pytest "${ROOT_DIR}/packages/67-apt/tests" -v

echo "==> All smoke tests passed!"

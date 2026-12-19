#!/usr/bin/env bash
# Build 67-OS Arch packages (67-apt, 67-os-release, 67-installer) and create a local pacman repo.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="${1:-${REPO_DIR:-/opt/67-os/repo}}"
PACKAGES=(67-apt 67-os-release 67-installer)

if ! command -v makepkg >/dev/null 2>&1; then
    echo "E: makepkg not found. Run this on Arch Linux or via docker/Dockerfile.builder." >&2
    exit 1
fi

mkdir -p "${REPO_DIR}"
rm -f "${REPO_DIR}"/*.pkg.tar.* "${REPO_DIR}"/67-os-local.*

BUILD_TMP="$(mktemp -d /tmp/67os-pkgbuild-XXXXXX)"
trap 'rm -rf "${BUILD_TMP}"' EXIT

build_one() {
    local pkg="$1"
    local src_dir="${ROOT_DIR}/packages/${pkg}"
    local tmp_dir="${BUILD_TMP}/${pkg}"

    mkdir -p "${tmp_dir}"
    cp -a "${src_dir}/." "${tmp_dir}/"

    if [[ ${EUID} -eq 0 ]]; then
        if ! id builder >/dev/null 2>&1; then
            useradd -m builder
        fi
        chown -R builder:builder "${tmp_dir}"
        su -s /bin/bash builder -c "cd '${tmp_dir}' && makepkg -sf --noconfirm --nodeps"
    else
        (cd "${tmp_dir}" && makepkg -sf --noconfirm --nodeps)
    fi

    cp -v "${tmp_dir}"/*.pkg.tar.* "${REPO_DIR}/"
}

for pkg in "${PACKAGES[@]}"; do
    echo "==> Building package: ${pkg}"
    build_one "${pkg}"
done

echo "==> Generating pacman repository database in ${REPO_DIR}"
repo-add "${REPO_DIR}/67-os-local.db.tar.gz" "${REPO_DIR}"/*.pkg.tar.*
echo "==> Done! Packages ready in ${REPO_DIR}"

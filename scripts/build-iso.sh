#!/usr/bin/env bash
# Build the bootable 67-OS Live ISO (supports native Arch Linux or Docker on any host OS).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${ROOT_DIR}/out"
WORK_DIR="${ROOT_DIR}/build/work"
STAGED_PROFILE="${ROOT_DIR}/build/profile"
REPO_DIR="/opt/67-os/repo"
NATIVE_MODE=false

for arg in "$@"; do
    case "${arg}" in
        --native)
            NATIVE_MODE=true
            ;;
        -h|--help)
            echo "Usage: $0 [--native]"
            echo "  Without --native: automatically uses Docker if mkarchiso is not installed locally."
            exit 0
            ;;
    esac
done

if [[ "${NATIVE_MODE}" == false ]] && ! command -v mkarchiso >/dev/null 2>&1; then
    if ! command -v docker >/dev/null 2>&1; then
        echo "E: Neither mkarchiso (Arch Linux) nor docker was found." >&2
        exit 1
    fi
    echo "==> mkarchiso not found locally; building 67-OS ISO inside Arch Linux Docker container..."
    docker build -t 67-os-builder -f "${ROOT_DIR}/docker/Dockerfile.builder" "${ROOT_DIR}"
    mkdir -p "${OUT_DIR}"
    docker run --rm --privileged \
        -v "${ROOT_DIR}:/workspace" \
        67-os-builder \
        /bin/bash /workspace/scripts/build-iso.sh --native
    exit 0
fi

if [[ ${EUID} -ne 0 ]]; then
    echo "E: mkarchiso requires root privileges (run with sudo)." >&2
    exit 1
fi

echo "==> Step 1/3: Building 67-OS packages into ${REPO_DIR}"
bash "${ROOT_DIR}/scripts/build-packages.sh" "${REPO_DIR}"

echo "==> Step 2/3: Staging ArchISO profile with embedded offline 67-OS package repository"
rm -rf "${WORK_DIR}" "${STAGED_PROFILE}"
mkdir -p "${OUT_DIR}" "${WORK_DIR}" "${STAGED_PROFILE}"
cp -a "${ROOT_DIR}/archiso/." "${STAGED_PROFILE}/"

# Embed the offline 67-OS package repo into the Live ISO so `67-install` can install
# 67-apt and 67-os-release into the user's target disk cleanly.
mkdir -p "${STAGED_PROFILE}/airootfs/opt/67-os/repo"
cp -a "${REPO_DIR}/." "${STAGED_PROFILE}/airootfs/opt/67-os/repo/"

echo "==> Step 3/3: Running mkarchiso"
mkarchiso -v -w "${WORK_DIR}" -o "${OUT_DIR}" "${STAGED_PROFILE}"

echo "==> Generating SHA256 checksums"
(
    cd "${OUT_DIR}"
    for iso in 67-os-*.iso; do
        [[ -f "${iso}" ]] || continue
        sha256sum "${iso}" > "${iso}.sha256"
        echo "Built: ${OUT_DIR}/${iso}"
        cat "${iso}.sha256"
    done
)

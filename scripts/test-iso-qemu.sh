#!/usr/bin/env bash
# Boot the built 67-OS Live ISO in QEMU (auto-detects KVM and UEFI OVMF firmware).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ISO_PATH="${1:-}"

if [[ -z "${ISO_PATH}" ]]; then
    ISO_PATH="$(ls -t "${ROOT_DIR}"/out/67-os-*.iso 2>/dev/null | head -n 1 || true)"
fi

if [[ -z "${ISO_PATH}" || ! -f "${ISO_PATH}" ]]; then
    echo "E: No 67-OS ISO found in ${ROOT_DIR}/out/. Build one first with: make build-iso" >&2
    exit 1
fi

if ! command -v qemu-system-x86_64 >/dev/null 2>&1; then
    echo "E: qemu-system-x86_64 not found. Install QEMU first." >&2
    exit 1
fi

QEMU_ARGS=(
    -m 2048
    -smp 2
    -cdrom "${ISO_PATH}"
    -boot d
    -netdev user,id=net0
    -device virtio-net-pci,netdev=net0
)

if [[ -e /dev/kvm && -r /dev/kvm && -w /dev/kvm ]]; then
    QEMU_ARGS+=(-enable-kvm -cpu host)
fi

for ovmf in \
    /usr/share/edk2/x64/OVMF.4m.fd \
    /usr/share/edk2-ovmf/x64/OVMF.fd \
    /usr/share/OVMF/OVMF_CODE.fd \
    /usr/share/ovmf/OVMF.fd; do
    if [[ -f "${ovmf}" ]]; then
        QEMU_ARGS+=(-bios "${ovmf}")
        break
    fi
done

echo "==> Booting ${ISO_PATH} in QEMU..."
exec qemu-system-x86_64 "${QEMU_ARGS[@]}"

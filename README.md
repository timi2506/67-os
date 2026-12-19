# 67-OS

**67-OS** is an Arch Linux–based rolling-release distribution that uses **`apt`** (`67-apt`) as its native package manager and **`archinstall`** (`67-install`) as its interactive installer so you can pick any desktop environment, kernel, filesystem, and disk layout during installation.

## Highlights

- **True Arch Linux base**: Rolling-release Arch Linux kernel, `systemd`, ALPM repositories (`core`, `extra`, optional `multilib`), and clean native dependency resolution.
- **Native APT experience (`67-apt`)**: Ships `apt`, `apt-get`, `apt-cache`, `apt-mark`, `dpkg`, and `add-apt-repository` backed directly by Arch's `pacman`/ALPM.
- **Smart Debian/Ubuntu package name mapping**: Run `sudo apt install build-essential libssl-dev python3-pip` and `67-apt` automatically translates them to Arch equivalents (`base-devel`, `openssl`, `python-pip`), or pass `--exact` for literal Arch names.
- **Local `.deb` installation**: Run `sudo apt install ./package.deb` or `sudo dpkg -i ./package.deb` to convert `.deb` archives (with Arch `/usr`-merge path normalization) into native ALPM packages tracked by `apt` and `pacman`.
- **Interactive `archinstall` installer (`67-install`)**: Boot the Live ISO and run `67-install` to pick GNOME, KDE Plasma, Hyprland, Sway, XFCE, Minimal, or Server — `67-apt` and `67-os-release` branding are installed into your target system automatically from the ISO's embedded offline repo.
- **Upgrade-safe OS branding (`67-os-release`)**: Uses an ALPM post-transaction hook so `/etc/os-release` and `/etc/lsb-release` stay branded as **67-OS** across every rolling `filesystem` update.

## APT Command Reference

| Command | Action | Underlying ALPM Operation |
| --- | --- | --- |
| `sudo apt update` | Refresh repository package lists | `pacman -Sy` |
| `sudo apt upgrade` | Rolling system upgrade | `pacman -Syu` |
| `sudo apt full-upgrade` | Force refresh & full upgrade | `pacman -Syyu` |
| `sudo apt install <pkg>` | Install Arch packages, Debian names, or `./file.deb` | `pacman -S --needed` / `.deb` -> `pacman -U` |
| `sudo apt remove <pkg>` | Remove package & unused deps | `pacman -Rs` |
| `sudo apt purge <pkg>` | Remove package, deps & config backups | `pacman -Rns` |
| `sudo apt autoremove` | Remove orphan dependencies | `pacman -Rns $(pacman -Qdtq)` |
| `apt search <term>` | Search repositories | `pacman -Ss` |
| `apt show <pkg>` | Display package metadata | `pacman -Si` / `-Qi` |
| `apt list --installed` / `--upgradable` | List installed or upgradable packages | `pacman -Q` / `-Qu` |
| `apt policy [pkg]` | Show installed vs candidate version | `pacman -Q` + `-Si` |
| `sudo apt hold <pkg>` / `unhold` | Pin/unpin package upgrades | `/etc/pacman.d/67-apt-holds.conf` |
| `sudo apt edit-sources` | Edit `/etc/apt/sources.list` & sync | `/etc/pacman.d/67-apt-repos.conf` |
| `sudo add-apt-repository multilib` | Enable Arch `multilib` or custom repo | `/etc/apt/sources.list.d/` |
| `dpkg -i <file.deb>` / `dpkg -l` / `-L` / `-S` | Local `.deb` install & package queries | `.deb` converter / `pacman -Q*` |
| `apt doctor` | Check 67-apt & backend health | Diagnostics |

## Repository Layout

```
67-os/
├── packages/
│   ├── 67-apt/          # Native APT CLI frontend + Debian mapper + .deb converter + PKGBUILD
│   ├── 67-os-release/   # 67-OS identity files + ALPM branding preservation hook
│   └── 67-installer/    # 67-install wrapper around archinstall + defaults JSON
├── archiso/             # Bootable Live ISO profile (BIOS syslinux + UEFI systemd-boot)
├── docker/              # Arch Linux ISO builder image & lightweight 67-OS runtime image
├── scripts/             # Package builder, ISO builder, QEMU test runner, smoke tests
└── .github/workflows/   # CI validation and automated bootable ISO build & release
```

## Building the Bootable Live ISO

### On any Linux host with Docker (Ubuntu, Debian, Fedora, Arch, etc.)

```bash
make build-iso
```

`scripts/build-iso.sh` automatically detects whether `mkarchiso` is installed locally; if not, it builds `docker/Dockerfile.builder` (`archlinux:base-devel` + `archiso`), compiles `67-apt`, `67-os-release`, and `67-installer`, embeds them in the ISO's offline repo (`/opt/67-os/repo`), and outputs:

- `out/67-os-YYYY.MM.DD-x86_64.iso`
- `out/67-os-YYYY.MM.DD-x86_64.iso.sha256`

### On native Arch Linux

```bash
sudo pacman -S --needed archiso base-devel python zstd
sudo bash scripts/build-iso.sh --native
```

### Booting the ISO in QEMU

```bash
make test-iso
```

### Installing 67-OS from the Live ISO

1. Boot the ISO (BIOS or UEFI). You will be logged into the live root shell automatically.
2. Connect to Wi-Fi if needed:
   ```bash
   iwctl station wlan0 connect "YourSSID"
   ```
3. Run the interactive installer and pick your desktop environment, disk layout, kernel, and users:
   ```bash
   67-install
   ```
4. Reboot into your installed **67-OS** system and start using `sudo apt update && sudo apt install ...`!

## Trying 67-OS Instantly in Docker

```bash
make run-docker
# Inside the container:
apt doctor
apt update
apt install -y fastfetch build-essential
```

## Running Tests

```bash
make test
```

## License

GPL-3.0-or-later

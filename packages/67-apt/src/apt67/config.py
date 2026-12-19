"""Configuration loader for 67-apt."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib


DEFAULT_CONF_PATH = Path("/etc/apt/67-apt.conf")
DEFAULT_ALIASES_PATH = Path("/etc/apt/aliases.toml")
DEFAULT_SOURCES_LIST = Path("/etc/apt/sources.list")
DEFAULT_SOURCES_DIR = Path("/etc/apt/sources.list.d")
DEFAULT_HOLDS_CONF = Path("/etc/pacman.d/67-apt-holds.conf")
DEFAULT_REPOS_CONF = Path("/etc/pacman.d/67-apt-repos.conf")


@dataclass
class AptConfig:
    """Runtime settings for 67-apt."""

    map_debian_names: bool = True
    safe_rolling_upgrade: bool = False
    color: str = "auto"
    pacman_bin: str = "pacman"
    aur_helper: str = ""
    conf_path: Path = DEFAULT_CONF_PATH
    aliases_path: Path = DEFAULT_ALIASES_PATH
    sources_list: Path = DEFAULT_SOURCES_LIST
    sources_dir: Path = DEFAULT_SOURCES_DIR
    holds_conf: Path = DEFAULT_HOLDS_CONF
    repos_conf: Path = DEFAULT_REPOS_CONF
    custom_aliases: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def load(
        cls,
        conf_path: Path | None = None,
        aliases_path: Path | None = None,
    ) -> "AptConfig":
        cfg = cls()
        if conf_path is not None:
            cfg.conf_path = conf_path
        if aliases_path is not None:
            cfg.aliases_path = aliases_path

        if cfg.conf_path.is_file():
            try:
                data = tomllib.loads(cfg.conf_path.read_text(encoding="utf-8"))
                apt_sec = data.get("apt", {})
                if isinstance(apt_sec, dict):
                    cfg.map_debian_names = bool(
                        apt_sec.get("map_debian_names", cfg.map_debian_names)
                    )
                    cfg.safe_rolling_upgrade = bool(
                        apt_sec.get("safe_rolling_upgrade", cfg.safe_rolling_upgrade)
                    )
                    cfg.color = str(apt_sec.get("color", cfg.color))
                    cfg.pacman_bin = str(apt_sec.get("pacman_bin", cfg.pacman_bin))
                    cfg.aur_helper = str(apt_sec.get("aur_helper", cfg.aur_helper))
            except (OSError, tomllib.TOMLDecodeError):
                pass

        if cfg.aliases_path.is_file():
            try:
                alias_data = tomllib.loads(cfg.aliases_path.read_text(encoding="utf-8"))
                aliases_sec = alias_data.get("aliases", alias_data)
                if isinstance(aliases_sec, dict):
                    for key, val in aliases_sec.items():
                        if isinstance(val, str):
                            cfg.custom_aliases[key] = [val] if val else []
                        elif isinstance(val, list):
                            cfg.custom_aliases[key] = [str(v) for v in val if str(v)]
            except (OSError, tomllib.TOMLDecodeError):
                pass

        return cfg

"""Tests for APT sources.list parsing and pacman repository bridging."""

from pathlib import Path

from apt67.sources import (
    add_repository,
    load_all_sources,
    parse_sources_text,
    render_pacman_repos,
    sync_sources_to_pacman,
)


def test_parse_and_render_sources():
    text = """
    # Comment line
    arch core /etc/pacman.d/mirrorlist
    arch [SigLevel=Optional,TrustAll] 67-os-local file:///opt/67-os/repo
    arch extra https://geo.mirror.pkgbuild.com/$repo/os/$arch # inline comment
    """
    entries = parse_sources_text(text)
    assert len(entries) == 3
    assert entries[0].name == "core"
    assert entries[1].siglevel == "Optional TrustAll"
    assert entries[2].uri == "https://geo.mirror.pkgbuild.com/$repo/os/$arch"

    rendered = render_pacman_repos(entries)
    assert "[core]\nInclude = /etc/pacman.d/mirrorlist" in rendered
    assert "[67-os-local]\nSigLevel = Optional TrustAll\nServer = file:///opt/67-os/repo" in rendered
    assert "[extra]\nServer = https://geo.mirror.pkgbuild.com/$repo/os/$arch" in rendered


def test_add_and_remove_repository(tmp_path: Path):
    sources_list = tmp_path / "sources.list"
    sources_dir = tmp_path / "sources.list.d"
    pacman_conf = tmp_path / "67-apt-repos.conf"

    sources_list.write_text("arch core /etc/pacman.d/mirrorlist\n", encoding="utf-8")

    added_path, name = add_repository("multilib", sources_dir)
    assert name == "multilib"
    assert added_path.is_file()

    entries = sync_sources_to_pacman(sources_list, sources_dir, pacman_conf)
    assert [e.name for e in entries] == ["core", "multilib"]
    assert "[multilib]" in pacman_conf.read_text(encoding="utf-8")

    # Remove multilib
    add_repository("multilib", sources_dir, remove=True)
    assert not added_path.exists()
    remaining = load_all_sources(sources_list, sources_dir)
    assert [e.name for e in remaining] == ["core"]


def test_sync_deduplicates_existing_pacman_conf_repos(tmp_path: Path):
    sources_list = tmp_path / "sources.list"
    sources_dir = tmp_path / "sources.list.d"
    pacman_conf = tmp_path / "pacman.conf"
    pacman_repos_conf = tmp_path / "67-apt-repos.conf"

    pacman_conf.write_text("[options]\nColor\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n", encoding="utf-8")
    sources_list.write_text(
        "arch core /etc/pacman.d/mirrorlist\narch multilib /etc/pacman.d/mirrorlist\n",
        encoding="utf-8",
    )

    sync_sources_to_pacman(sources_list, sources_dir, pacman_repos_conf, pacman_conf=pacman_conf)
    rendered = pacman_repos_conf.read_text(encoding="utf-8")
    assert "[core]" not in rendered
    assert "[multilib]" in rendered


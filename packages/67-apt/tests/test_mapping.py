"""Tests for Debian/Ubuntu -> Arch package name mapping."""

from apt67.mapping import PackageMapper


def test_builtin_mappings():
    mapper = PackageMapper()
    res = mapper.resolve("build-essential")
    assert res.mapped is True
    assert res.targets == ["base-devel"]

    res_ssl = mapper.resolve("libssl-dev")
    assert res_ssl.mapped is True
    assert res_ssl.targets == ["openssl"]

    res_pip = mapper.resolve("python3-pip")
    assert res_pip.mapped is True
    assert res_pip.targets == ["python-pip"]


def test_virtual_package_skipped():
    mapper = PackageMapper()
    res = mapper.resolve("apt-transport-https")
    assert res.virtual is True
    assert res.targets == []


def test_strip_arch_and_version():
    mapper = PackageMapper()
    res = mapper.resolve("libssl-dev:amd64=3.0.13-0ubuntu3")
    assert res.mapped is True
    assert res.targets == ["openssl"]


def test_custom_alias_overrides_builtin():
    mapper = PackageMapper(custom_aliases={"build-essential": ["gcc", "make"]})
    res = mapper.resolve("build-essential")
    assert res.mapped is True
    assert res.targets == ["gcc", "make"]
    assert res.reason == "custom alias"


def test_heuristic_matching_with_repo_lookup():
    known_arch = {"python-rich", "libyaml", "ttf-fira-code"}
    mapper = PackageMapper(exists_in_repo=lambda p: p in known_arch)

    assert mapper.resolve("python3-rich").targets == ["python-rich"]
    assert mapper.resolve("libyaml-dev").targets == ["libyaml"]
    assert mapper.resolve("fonts-fira-code").targets == ["ttf-fira-code"]


def test_exact_mode_disables_mapping():
    mapper = PackageMapper(enabled=False)
    res = mapper.resolve("build-essential")
    assert res.mapped is False
    assert res.targets == ["build-essential"]

.PHONY: help test build-packages build-iso build-docker run-docker test-iso clean

help:
	@echo "67-OS Build & Development Targets:"
	@echo "  make test            Run unit tests and profile/script smoke checks"
	@echo "  make build-packages  Build 67-apt, 67-os-release, and 67-installer Arch packages"
	@echo "  make build-iso       Build the bootable 67-OS Live ISO (native Arch or via Docker)"
	@echo "  make build-docker    Build the lightweight 67-OS runtime container image"
	@echo "  make run-docker      Start an interactive 67-OS container shell to test apt"
	@echo "  make test-iso        Boot the built ISO in QEMU"
	@echo "  make clean           Remove temporary build artifacts"

test:
	bash scripts/smoke-test.sh

build-packages:
	bash scripts/build-packages.sh build/repo

build-iso:
	bash scripts/build-iso.sh

build-docker:
	docker build -t 67-os:latest -f docker/Dockerfile.runtime .

run-docker: build-docker
	docker run --rm -it 67-os:latest

test-iso:
	bash scripts/test-iso-qemu.sh

clean:
	rm -rf build out packages/*/*.pkg.tar.* packages/*/pkg packages/*/src/.pytest_cache

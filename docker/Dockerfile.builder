FROM archlinux:base-devel

RUN pacman -Syu --noconfirm && \
    pacman -S --noconfirm --needed \
        archiso \
        git \
        python \
        sudo \
        zstd \
        squashfs-tools \
        dosfstools \
        mtools \
        libisoburn \
        syslinux && \
    pacman -Scc --noconfirm

# makepkg must run as a non-root user
RUN useradd -m -G wheel builder && \
    echo '%wheel ALL=(ALL:ALL) NOPASSWD: ALL' > /etc/sudoers.d/wheel

WORKDIR /workspace
CMD ["/bin/bash", "/workspace/scripts/build-iso.sh", "--native"]

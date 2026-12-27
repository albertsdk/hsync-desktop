# syntax=docker/dockerfile:1.6
#
# HSYNC — RPM builder image (x86_64 / aarch64)
#
# Single-stage builder on a RHEL-family base, 64-bit only: RHEL/Rocky publish
# no armv7 userspace, so RPM covers x86_64 + aarch64 only (armv7 stays on the
# .deb armhf / rpi binaries — and is unsupported for this GUI anyway, since
# PySide6 publishes no armv7 Linux wheels).
#
# BASE_IMAGE is chosen per arch by the rpm-all target (see compile.sh):
# rockylinux:9 (glibc 2.34) for x86_64, whose PySide6 wheel is manylinux_2_34,
# and almalinux:10 (glibc 2.39) for aarch64, whose wheel is manylinux_2_39.
#
# Installs a pinned python-build-standalone CPython 3.14.11 (the version of every
# HSYNC package; glibc 2.17+ baseline), Poetry and rpm-build; ready to:
#   1. invoke PyInstaller on the project sources mounted at /repo
#   2. assemble a .rpm with rpmbuild from a staged buildroot mounted at /pkg
#
# Multi-arch manifest, so ``--platform`` selects the arch:
#   linux/amd64  -> x86_64
#   linux/arm64  -> aarch64
# ``BASE_IMAGE`` (default rockylinux:9) is overridden per arch by rpm-all.
#
# Built and consumed locally by:  compile.sh --target rpm-all
# Never published to any registry.

ARG BASE_IMAGE=rockylinux:9
ARG TARGET_PLATFORM=linux/amd64

FROM --platform=${TARGET_PLATFORM} ${BASE_IMAGE}

# BuildKit sets TARGETARCH (amd64 / arm64) from --platform.
ARG TARGETARCH

# POETRY_VIRTUALENVS_IN_PROJECT must NOT be set here: an environment variable
# overrides the POETRY_VIRTUALENVS_IN_PROJECT=1 the container command exports
# for the hsync-client in-project .venv, which that build requires.
ENV LC_ALL=C.UTF-8 \
    PATH=/opt/python3.14/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    POETRY_VIRTUALENVS_CREATE=true \
    POETRY_NO_INTERACTION=1

# binutils for PyInstaller --strip, rpm-build for packaging, tar/gzip for the
# pinned CPython download, plus the minimal X/Qt runtime libraries the frozen
# GUI links against at run time (also declared as Requires: in the spec).
# PySide6 ships binary manylinux wheels, so it installs on the matching glibc
# baseline without a source build.
RUN dnf -y install --setopt=install_weak_deps=False \
        ca-certificates \
        tar \
        gzip \
        binutils \
        rpm-build \
        redhat-rpm-config \
        libglvnd-egl \
        libglvnd-glx \
        libxkbcommon \
        libxkbcommon-x11 \
        xcb-util-cursor \
        xcb-util-wm \
        xcb-util-keysyms \
        xcb-util-renderutil \
        fontconfig \
        dbus-libs \
    && dnf clean all

# Pin the exact interpreter used to build the bundle: python-build-standalone
# release 20261215 ships CPython 3.14.11 for x86_64 and aarch64. The SHA256
# pins the artifact so the build is reproducible.
ARG PBS_RELEASE=20261215
RUN set -eux; \
    case "${TARGETARCH}" in \
        amd64) pbs_arch=x86_64;  sha=a4077fcbc4043af06bde0e6739bacc660dcbacb52d39d0f69287031f6113d018 ;; \
        arm64) pbs_arch=aarch64; sha=5426f31ae33f3ace9fed4fea4a381ba8d2592792778933de9e44ca20e2a1805c ;; \
        *) echo "unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    asset="cpython-3.14.11+${PBS_RELEASE}-${pbs_arch}-unknown-linux-gnu-install_only.tar.gz"; \
    curl -fsSL --retry 3 -o /tmp/python.tar.gz \
        "https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/${asset}"; \
    echo "${sha}  /tmp/python.tar.gz" | sha256sum -c -; \
    mkdir -p /opt/python3.14; \
    tar -xzf /tmp/python.tar.gz -C /opt/python3.14 --strip-components=1; \
    rm -f /tmp/python.tar.gz; \
    /opt/python3.14/bin/python3.14 --version

# The interpreter's directory also provides the bare ``python`` that Poetry needs
# to create the project venvs.
RUN /opt/python3.14/bin/python3.14 -m pip install --no-cache-dir --prefer-binary "poetry==2.5.1"

WORKDIR /src

CMD ["bash"]

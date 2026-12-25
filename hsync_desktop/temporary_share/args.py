# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Engine command line and launch profile for a temporary share.

The creator's direction is the key: the creator's own engine uses it, a
participant uses the complementary direction, and the serving side enforces the
same table. Temporary sessions never use the peer mesh, delta transfer or
symlinks and run continuously; discovery is mDNS-only unless the plan carries
rendezvous endpoints, in which case both roles enable rendezvous with the
invite's servers. Every run carries its generated session key as the group
secret.

Consumers: ``hsync_desktop.main_window.temporary_share`` (start) and
``hsync_desktop.engine.process.HsyncEngine.start`` (profile application).
"""

from __future__ import annotations

from hsync_desktop.config import DEFAULT_P2P_RENDEZVOUS_TRUST
from hsync_desktop.engine.launch import EngineLaunchProfile
from hsync_desktop.temporary_share.model import TemporaryShareSession

__all__ = ["build_launch_profile", "build_temporary_share_args", "temporary_rendezvous_trust"]

# The desktop subprocess has no terminal, so an interactive ``ask`` policy would
# fail closed; a temporary session maps it to ``auto`` (stored pin, else pin the
# first sighting), which is the desktop's own default.
_INTERACTIVE_POLICIES = frozenset({"ask"})


def temporary_rendezvous_trust(configured: str | None) -> str:
    """Return the rendezvous-server trust policy a temporary run may use.

    ``configured`` is the operator's ``p2p/rendezvous_server_trust`` setting; an
    unknown value falls back to the desktop default and ``ask`` becomes
    ``auto`` because no terminal is attached.
    """
    policy = configured or DEFAULT_P2P_RENDEZVOUS_TRUST
    if policy in _INTERACTIVE_POLICIES:
        return DEFAULT_P2P_RENDEZVOUS_TRUST
    return policy


def build_temporary_share_args(
    session: TemporaryShareSession, device_name: str | None
) -> list[str]:
    """Return the client argv for *session* (no secret, no events fd).

    The events fd and the passphrase fd are appended by the engine at spawn
    time, so the secret never appears here. *device_name* is passed explicitly
    because the session's isolated state holds no saved name; ``None`` leaves the
    client on the host name.
    """
    direction = session.engine_direction
    args: list[str] = [
        "p2p",
        "-b",
        session.share_name,
        "-p",
        str(session.folder),
        "--group",
        session.share_name,
        "--sync-direction",
        direction,
        "--no-delta",
        "--no-serve-peer-blocks",
        "--no-fetch-from-peers",
        "--color",
        "always",
    ]

    if device_name is not None:
        # One token, so a name that starts with a dash is never read as an option.
        args.append(f"--device-name={device_name}")

    if session.is_host:
        args.append("--temporary-host")
    else:
        args.extend(
            [
                "--temporary-creator-cid",
                session.creator_cid,
                "--never-master",
                "--p2p-trust",
                "strict",
            ]
        )

    if session.plan.endpoints:
        args.append("--temporary-rendezvous")
        for endpoint in session.plan.endpoints:
            args.extend(["--rendezvous-server", endpoint])
        args.extend(["--rendezvous-server-trust", temporary_rendezvous_trust(None)])

    # Temporary sharing never propagates delete/rename/permission-only changes;
    # Exchange is additions and content modifications only.
    args.extend(["--deletion-policy", "keep"])
    return args


def build_launch_profile(session: TemporaryShareSession) -> EngineLaunchProfile:
    """Return the isolated environment and session key for *session*.

    ``HSYNC_STATE_DIR`` relocates the device identity, pinned peers, sync state,
    trash and logs; ``HSYNC_LOCKS_DIR`` keeps the instance lock inside the same
    ephemeral state. The key authenticates and encrypts the group.
    """
    env = {
        "HSYNC_STATE_DIR": str(session.state_dir),
        "HSYNC_LOCKS_DIR": str(session.state_dir / "locks"),
    }
    return EngineLaunchProfile(
        env=env,
        p2p_passphrase=session.plan.password,
    )

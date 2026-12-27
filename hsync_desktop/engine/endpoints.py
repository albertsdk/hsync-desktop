# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Server/rendezvous-server endpoint grammar and probe TLS context for the desktop GUI.

The endpoint grammar itself lives in ``hsync_common.endpoint`` (SSOT). This
module fixes only the GUI's server default port and the probe's SSL policy, so
the share editor and the setup wizard interpret the "server address" and
"discovery servers" fields identically.
"""

from __future__ import annotations

import ssl

from hsync_common.constants import SERVER_DEFAULT_PORT
from hsync_common.endpoint import normalize_endpoint_list, normalize_server_url
from hsync_common.protocol.tls_trust import TrustPolicy
from hsync_common.tls_context import unverified_ssl_context, verified_ssl_context

__all__ = [
    "SERVER_DEFAULT_PORT",
    "build_probe_ssl_context",
    "normalize_rendezvous_server_endpoints",
    "normalize_server_endpoint",
]

# Trust policies that trust the fingerprint rather than the chain. A probe
# cannot answer the client's terminal prompt, so it connects without chain
# validation in these modes (the real client still enforces the pin).
_FINGERPRINT_POLICIES = frozenset({TrustPolicy.ask, TrustPolicy.accept_new, TrustPolicy.strict})


def normalize_server_endpoint(raw: str) -> str | None:
    """Canonicalize the server field; raise ``ValueError`` on invalid input.

    Delegates to the shared grammar (``hsync_common.endpoint.normalize_server_url``)
    so the GUI field and the client's ``HSYNC_SERVER_URL`` cannot normalize
    differently. Empty input yields ``None``.
    """
    return normalize_server_url(raw, default_port=SERVER_DEFAULT_PORT)


def normalize_rendezvous_server_endpoints(raw: str) -> str | None:
    """Canonicalize the rendezvous-server field; raise ``ValueError`` on invalid input.

    Returns the ordered comma-separated list of ``host``/``host:port``/
    ``[IPv6]:port`` endpoints; empty input yields ``None``. Delegates to the
    shared rule (``hsync_common.endpoint.normalize_endpoint_list``, strict) so
    the GUI field and the client's ``HSYNC_RENDEZVOUS_SERVER_ENDPOINTS`` cannot
    normalize differently, and a typo is reported instead of silently dropped.
    """
    return normalize_endpoint_list(raw, strict=True)


def build_probe_ssl_context(
    *,
    insecure: bool,
    trust_policy: str | None,
    ca_cert: str = "",
) -> ssl.SSLContext:
    """SSL context for a reachability probe, honouring the TLS settings.

    The probe must agree with how the client will connect: ``insecure`` /
    ``none`` skip verification, a ``--ca-cert`` file anchors it, a pinning
    policy (``ask``/``accept-new``/``strict``) trusts the fingerprint rather
    than the chain, and ``chain`` uses the default CA.

    Raises ``OSError`` (``ssl.SSLError`` included) for a *ca_cert* that cannot be
    loaded, under every policy: the client refuses to start with it too.
    """
    if insecure:
        return unverified_ssl_context()
    anchored = verified_ssl_context(ca_cert) if ca_cert else None
    if trust_policy == TrustPolicy.none:
        return unverified_ssl_context()
    if anchored is not None:
        return anchored
    if trust_policy in _FINGERPRINT_POLICIES:
        return unverified_ssl_context()
    return verified_ssl_context()

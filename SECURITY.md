# Security Policy

## Supported Versions

Security fixes are applied to the latest released version on the `main` branch.

| Version        | Supported |
|----------------|-----------|
| Latest release | ✅        |
| Older releases | ❌        |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, use GitHub's private vulnerability reporting:

1. Open the **Security** tab of this repository.
2. Click **Report a vulnerability** to start a private advisory.

Please include the affected version, steps to reproduce, the impact, and any
suggested mitigation. Allow a reasonable time for a fix before any public
disclosure. We aim to acknowledge reports within a few days and to keep you
informed of remediation progress.

## Security Model

`hsync-desktop` is a GUI front-end that drives the HSYNC sync engine. It shares
the client's security model:

- **Credentials** — the API key and the passwords are kept in the operating
  system's credential store, never on the command line; the settings file holds
  only a reference. See [Secrets](docs/secrets.md).
- **Transport security** — HTTPS/WSS supported, including trusting a self-signed
  server certificate via a CA file. Disabling verification is intended for
  testing only.
- **P2P mode** — HTTPS/WSS only, with a persistent self-signed identity and
  connection-level fingerprint pinning (TOFU); optional shared-secret authentication.

## Hardening Recommendations

- Lock down the OS user account: it can read the credential store.
- Prefer verified HTTPS endpoints over disabling certificate checks.

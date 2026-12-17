# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 1.x     | Yes       |

## Reporting a Vulnerability

If you discover a security issue in this repository, please report it privately via GitHub Security Advisory:

1. Open the repository's **Security** tab.
2. Click **Report a vulnerability**.
3. Provide details (do not open a public issue).

## Scope

This is a portfolio/demonstration repository that uses the synthetic **Wide World Importers NYC Taxi** sample dataset. It contains no production credentials, API keys, tokens, or personal data.

Fabric workspace identifiers (warehouse hostname, model/report GUIDs) that appear in TMDL, PBIR, and Data Pipeline definitions are non-secret resource references managed by Microsoft Fabric Git integration.

## Secret Handling

- No secrets, tokens, or connection strings are committed.
- Any future authentication must use environment variables (for example `FABRIC_TOKEN`) or managed identity, never committed values.
- The `NYC Taxi Report Builder` notebook does not call `getpass` or `input`; it authenticates through Fabric's native notebook identity.

## Response

I aim to acknowledge reports within 72 hours and provide a remediation plan within 7 days where applicable.

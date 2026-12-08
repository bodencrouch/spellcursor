# Security Policy — Spellcursor

## Supported Versions

Security fixes and hardening updates target the current development branch (`0.1.x`).

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately using GitHub Security Advisories:

- [Report a vulnerability](https://github.com/bodencrouch/spellcursor/security/advisories/new)

Please do **not** open public issues for unpatched security vulnerabilities or include sensitive personal data or credentials in reports.

## Security Boundaries

Users and integrators should note the following architectural boundaries:

1. **Extension Trust Boundaries:** Community addons installed via `<AppLocalDataLocation>/extensions` or `spellcursor.addons` entry points are declarative JSON metadata validated by `spellcursor-sdk` and never executed as third-party Python code. The isolated worker helper in `extensions/isolated_worker.py` is restricted to host-approved local scripts with explicit user confirmation per source hash.
2. **Local Storage Is Unencrypted:** Local SQLite databases (`observations.sqlite3`, `pending-observations.sqlite3`), source-crop images, and `QSettings` files are stored unencrypted in standard user directories. Protect sensitive workspaces with OS filesystem permissions and disk encryption.
3. **Read-Only Scope (No OS Input Injection):** Spellcursor contains no OS pointer or keyboard injection modules and cannot dispatch synthetic mouse clicks or keystrokes.

## Out-of-Scope Requests

Requests, vulnerability claims, or feature reports seeking assistance to bypass CAPTCHAs, Cloudflare or other WAF/bot-mitigation systems, anti-cheat protections, authentication gates, or third-party terms of service are strictly out of scope and will be closed without support.

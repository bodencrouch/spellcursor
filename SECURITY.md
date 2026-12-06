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

1. **Third-Party Extensions Are Unsandboxed:** Python planner extensions loaded via `spellcursor.planners` or custom extension packages execute with the privileges of the Spellcursor process. `discover_planners()` inspects distribution metadata without importing plugin code; `load_planner()` executes plugin code only when explicitly requested and supports an `allowed_distributions` allowlist.
2. **Local Storage Is Unencrypted:** Local SQLite databases (`observations.sqlite3`, `pending-observations.sqlite3`), source-crop images, and `QSettings` files are stored unencrypted in standard user directories. Protect sensitive workspaces with OS filesystem permissions and disk encryption.
3. **Read-Only Scope (No OS Input Injection):** Spellcursor contains no OS pointer or keyboard injection modules. `pointer_planner` and `planner_registry` expose pure in-memory protocol definitions and metadata-only discovery helpers only.

## Out-of-Scope Requests

Requests, vulnerability claims, or feature reports seeking assistance to bypass CAPTCHAs, Cloudflare or other WAF/bot-mitigation systems, anti-cheat protections, authentication gates, or third-party terms of service are strictly out of scope and will be closed without support.

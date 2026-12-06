# Terms of Use — Spellcursor

Effective Date: December 6, 2026

## 1. General-Purpose Read-Only Utility

Spellcursor is an open-source, general-purpose read-only local desktop overlay, accessibility-tree inspection, frozen screen review, local OCR, and note-taking utility licensed under the [GNU Affero General Public License v3.0 (AGPL-3.0-only)](LICENSE).

Legitimate, non-infringing uses include visual accessibility assistance, local content annotation, inspecting exposed desktop accessibility trees, and testing user-owned graphical interfaces. Spellcursor contains **no** OS pointer/keyboard input injection and bundles **no** third-party application adapters.

## 2. Shipped Modules vs. Independent Community Extensions

Spellcursor strictly separates minimal app-agnostic shipped helpers from independent community extensions:

- **Shipped / Bundled Modules:** Spellcursor ships solely app-agnostic utilities (`spellcursor.accessibility` and the opt-in `selected_text` action) under `spellcursor_extensions`. No third-party application adapter is bundled, and local accessibility capture is opt-in and paused by default.
- **Independent Community / Third-Party Extensions:** Spellcursor defines neutral, opt-in extension interfaces compatible with the independent [`spellcursor-sdk`](https://github.com/bodencrouch/spellcursor-sdk) protocol, discovering Python entry points (`spellcursor.planners`, `spellcursor.addons`) or user-placed declarative JSON manifests under your local application data directory (`<AppLocalDataLocation>/extensions`). Any application-specific provider, planner, or addon installed alongside Spellcursor is created, published, distributed, and maintained solely by its independent developer or by the user.

Spellcursor and its contributors:
- do **not** host, curate, audit, certify, endorse, or control third-party extensions;
- do **not** automatically download, install, or execute third-party Python extensions without explicit caller/user action; and
- disclaim all responsibility and liability for any third-party extension, its functionality, or any consequences of its use.

## 3. Intended Scope, Non-Endorsement & License Precedence

Spellcursor is designed and published solely for lawful read-only desktop accessibility, screen inspection, local note-keeping, and authorized UI tooling. It is **not** designed, intended, marketed, supported, or endorsed for bypassing CAPTCHAs, Cloudflare or other web-application firewall (WAF) / bot-mitigation challenges, anti-cheat systems, digital rights management (DRM), authentication gates, or any technological protection measure, nor for violating third-party terms of service or computer-access laws.

The authors and maintainers provide **no** configuration advice, patches, troubleshooting, or endorsement for circumvention or unauthorized automation, and reserve the right to close, refuse, or remove support requests, pull requests, or references involving circumvention or unlawful use.

**License Precedence:** Nothing in this document imposes any "further restriction" on your rights under the [GNU AGPL-3.0](LICENSE) (see AGPL-3.0 Sections 7 and 10). In the event of any conflict between this document and `LICENSE`, `LICENSE` controls. This document states project policy, permissible warranty and liability disclaimers (AGPL-3.0 Section 7(a)), trademark and endorsement reservations (AGPL-3.0 Section 7(e)), and rules governing project-hosted support or issue channels.

## 4. Trademark Non-Affiliation Disclaimer

All third-party product names, service marks, and trademarks (including Qt, Tesseract, Cloudflare, and Google) belong to their respective owners and are referenced solely for descriptive identification. Spellcursor is an independent project and is **not** affiliated with, sponsored by, authorized by, or endorsed by The Qt Company, Cloudflare Inc., Google LLC, or any third-party application or platform.

## 5. User Responsibility, OS Permissions & Indemnification

You are solely responsible for how you configure and use Spellcursor and any independently installed extensions, including obtaining required operating-system permissions (such as XDG Desktop Portal screen capture or accessibility-tree access) and complying with all applicable laws, regulations, and third-party terms of service.

To the fullest extent permitted by applicable law, if you distribute modified versions, host remote instances, or combine Spellcursor with third-party extensions under terms assuming additional support or warranty obligations (consistent with AGPL-3.0 Section 7(f)), you agree to indemnify and hold harmless the upstream authors and contributors from third-party claims arising out of your distribution or misuse, without limiting any upstream disclaimers under `LICENSE`.

## 6. Disclaimer of Warranties, Limitation of Liability & Local-Law Savings

TO THE MAXIMUM EXTENT PERMITTED BY APPLICABLE LAW AND CONSISTENT WITH SECTION 15 AND SECTION 16 OF THE GNU AGPL-3.0 (`LICENSE`), SPELLCURSOR IS PROVIDED "AS IS" AND "AS AVAILABLE", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, TITLE, AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES, OR OTHER LIABILITY ARISING FROM THE USE OF SPELLCURSOR OR ANY THIRD-PARTY EXTENSIONS.

Some jurisdictions do not allow the exclusion of implied warranties or limitation of certain damages; in such jurisdictions, liability is disclaimed or limited to the greatest extent permitted by applicable law.

## 7. Copyright, Trademark, Legal & Abuse Notices; Severability

If you believe repository content or a linked resource raises a copyright, trademark, security, or abuse concern, please report it via a private [GitHub Security Advisory](https://github.com/bodencrouch/spellcursor/security/advisories/new) or the repository's [issue tracker](https://github.com/bodencrouch/spellcursor/issues) so the maintainers can review and respond in good faith.

These terms may be updated from time to time in the repository. If any provision of this document is held invalid or unenforceable, the remaining provisions continue in full force and effect.

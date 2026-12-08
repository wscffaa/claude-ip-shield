---
name: claude-ip-shield
description: macOS Only — harden and audit four-layer fail-closed IP leak protection for Claude Desktop and Claude Code CLI using Clash Party (dedicated port 17896 listener + REJECT fallback), ~/.claude/settings.json proxy pinning, and LuLu v4.6+ passive firewall rules. Use when setting up, verifying, troubleshooting, or rolling back macOS Claude IP isolation.
---

# Claude IP Shield (macOS Only)

**macOS Only.** Configure and audit four-layer fail-closed IP leak isolation for **Claude Desktop** and **Claude Code CLI** on macOS using **Clash Party** and **LuLu Firewall (v4.6.0+ passive mode)**. This skill keeps Claude traffic pinned to a dedicated localhost listener (`127.0.0.1:17896`) backed by a `REJECT`-terminated proxy group, preventing direct leaks even if Clash Party switches to Global/Direct mode or if all configured nodes go offline.

## Mandatory Safety Guardrails

Follow these rules before executing any command or editing any file:

1. **Always audit first**: run the bundled read-only script `scripts/audit_claude_ip.sh` before proposing any change. Note that exit `3` (`unverified`) means no failures were found but root-owned LuLu files could not be read without elevated privileges.
2. **Backup, diff, and confirm before any write**: before installing casks, editing Clash Party overrides, modifying `~/.claude/settings.json`, changing LuLu preferences/rules (including disabling `allowLocalHost`), or restarting Clash Party or Claude, back up every target file, display the exact diff or command, and obtain explicit user approval.
3. **Never bypass macOS security controls**: never disable SIP, code signing, or TCC. LuLu's macOS System/Network Extension approval must be clicked by the human user in **System Settings → General → Login Items & Extensions**.
4. **Never expose secrets or private data**: never read, print, log, or commit API keys, auth tokens, proxy credentials, cookies, or subscription URLs.

## Official Software Downloads & Homebrew Commands

Check whether each tool is already installed locally before suggesting installation. Install missing tools only after explicit user confirmation.

| Software | Homebrew Cask | Official Download / Release Page |
|---|---|---|
| **Clash Party** (formerly Mihomo Party) | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| **LuLu Firewall** (Objective-See, v4.6.0+) | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) · [GitHub Releases](https://github.com/objective-see/LuLu/releases) |
| **Claude Desktop** | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| **Claude Code CLI** | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

Verification tools:

- Real browser egress check: open `https://ip.net.coffee/claude/` in a real browser to inspect egress IP, Trust Score, DNS resolution, WebRTC UDP, and IPv6 posture.
- Optional third-party CLI diagnostic: `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)) — third-party tool; review the versioned false-positive notes in [references/verification-and-false-positives.md](references/verification-and-false-positives.md) before acting on its warnings.

> **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, introduces redundant packet interception, and requires a paid license. LuLu v4.6.0+ passive mode is free, open-source, and enforces per-process fail-closed socket rules cleanly alongside Clash Party TUN mode.

## Workflow Overview

Execute these five stages in order:

1. Read-Only Audit: run `./scripts/audit_claude_ip.sh` (add `--offline` if no network access, or `--json` for structured output) to capture the baseline across installed apps, port `17896`, `~/.claude/settings.json`, LuLu active preferences/rules, and isolated live proxy probes (`curl -q --noproxy '' --proxy http://127.0.0.1:17896`).
2. Software Check & Guided Install: identify missing apps from the table above, confirm with the user, and install via Homebrew Cask or official releases. If LuLu is newly installed, pause for the user to approve its Network Extension in System Settings.
3. Four-Layer Fail-Closed Hardening: apply the templates in `templates/` with explicit user confirmation per layer:
   - Layer 1 (Clash Party dedicated listener + `REJECT` fallback): prefer `templates/clash-party-override.js` (primary JS Override with idempotent deduplication and placeholder/node validation) or `templates/clash-party-override.yaml` (Clash Party `+listeners`/`+proxy-groups`/`+rules` prepend syntax) to bind `127.0.0.1:17896` (`udp: false`) to a `fallback` group ending in `REJECT`, block Claude UDP/443 (QUIC), and route Anthropic domains, Claude processes, and WebRTC STUN ports (`3478`, `19302`) through that group.
   - Layer 2 (`~/.claude/settings.json` proxy pinning): merge the 6 proxy keys from `templates/claude-settings.env.json` (`HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, `NO_PROXY`, `no_proxy` with IPv4/IPv6 loopback `localhost,127.0.0.1,::1` and no `*` or Anthropic domain bypasses). Note that higher-precedence managed/project/local settings or shell exports can override `~/.claude/settings.json`.
   - Layer 3 (LuLu v4.6.0+ passive mode): disable `allowLocalHost` (`allowLocalHost=false`), review global allowlists, set `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, and configure the rules from `templates/lulu-rules.template.json` (reference rule spec, configured via LuLu UI) covering all 5 Anthropic PBC (`Q6L2SF6YDW`) signed identifiers (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, `com.anthropic.claude-code`, `ShipIt`, `chrome_crashpad_handler`) plus 2 block-only directory fallbacks.
   - Layer 4 (fail-closed verification): confirm that when all configured Claude proxy nodes are unavailable, requests fail with no direct leak.
4. Live Verification: re-run `./scripts/audit_claude_ip.sh`, open `https://ip.net.coffee/claude/` in a real browser, and cross-check any optional `npx claude-leak-check` output against versioned false-positive notes.
5. Rollback: if any layer breaks connectivity or needs removal, restore from timestamped backups using the exact per-layer rollback steps.

## Bundled References & Templates

- Four-layer setup, `codesign` verification, LuLu precedence, and FAQ: [references/architecture-and-layers.md](references/architecture-and-layers.md)
- Live verification checklist, exit codes, and `claude-leak-check` false positives: [references/verification-and-false-positives.md](references/verification-and-false-positives.md)
- Backup, rollback, and troubleshooting: [references/rollback-and-troubleshooting.md](references/rollback-and-troubleshooting.md)
- Read-only audit script: `scripts/audit_claude_ip.sh` (run `--help` for flags, exit codes `0`/`1`/`2`/`3`, and sanitized JSON schema)
- Generic templates: `templates/clash-party-override.js` (primary), `templates/clash-party-override.yaml` (`+key` prepend), `templates/claude-settings.env.json`, `templates/lulu-rules.template.json` (reference rule spec & audit baseline)

# claude-ip-shield

English | [中文](README.zh.md)

![claude-ip-shield — macOS Only 4-Layer Fail-Closed IP Shield](.github/social-preview.png)

![Platform: macOS Only](https://img.shields.io/badge/platform-macOS%20Only-10B981?style=flat-square) ![License: MIT](https://img.shields.io/badge/license-MIT-38BDF8?style=flat-square) ![Stack: Clash Party + LuLu v4.6+](https://img.shields.io/badge/stack-Clash%20Party%20%2B%20LuLu%20v4.6%2B-0EA5E9?style=flat-square) ![Cross-Host Agent Skill](https://img.shields.io/badge/skills.sh-Agent%20Skill-64748B?style=flat-square)

**macOS Only.** Four-layer fail-closed IP leak shield for **Claude Desktop** and **Claude Code CLI**, powered by **Clash Party** and **LuLu Firewall (v4.6.0+ passive mode)**.

## Why Residential IP + TUN Still Leaks

Even with a clean residential proxy and TUN mode enabled, macOS hosts routinely leak direct ISP egress when someone switches Clash Party to Direct or Global mode, an upstream node drops, Chromium bypasses TCP rules over QUIC (UDP/443), background helpers (`ShipIt`, `chrome_crashpad_handler`) ignore shell proxy settings, or Claude launches during a cold-start window before proxy rules attach. `claude-ip-shield` pins all Claude traffic to a dedicated loopback listener (`127.0.0.1:17896`) backed by a `REJECT`-terminated proxy group and reinforced by OS-level LuLu Network Extension rules.

## One-Command Install

Install the cross-host Agent Skill into Claude Code, Codex, Antigravity, Cursor, or OpenCode via `skills.sh`:

```sh
npx skills add wscffaa/claude-ip-shield
```

## 30-Second Read-Only Audit Preview

Run the bundled read-only audit script before changing anything (zero writes to host files; never prints API keys, proxy credentials, `NO_PROXY` hostnames, active profile names, raw `curl` stderr, or user IPs):

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

```text
claude-ip-shield audit (port=17896, offline=true)
  [PASS      ] software: All core applications detected
  [PASS      ] listener: Dedicated loopback listener active on 127.0.0.1:17896
  [PASS      ] settings: All 4 proxy keys pinned to loopback port 17896 with safe IPv4/IPv6 loopback NO_PROXY
  [PASS      ] lulu_preferences: LuLu active passive mode verified (disabled=false, passiveMode=true, action=0, rules=0, allowLocalHost=false, useAllowList=false)
  [UNVERIFIED] lulu_rules: LuLu rules plist requires root to read; verify the 5 Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI
  [SKIP      ] probe_claude_trace: Skipped in --offline mode
  [SKIP      ] probe_anthropic_api: Skipped in --offline mode
  [SKIP      ] probe_siftscience: Skipped in --offline mode
Overall: UNVERIFIED (pass=4 warn=0 unverified=1 fail=0 skip=3)
```

Exit codes: `0` = all checks verified pass, `1` = one or more checks failed, `2` = invalid CLI arguments, `3` = no failures detected but root-owned LuLu files are `unverified` (verify manually in the LuLu UI). Add `--json` for structured machine-readable output.

## How It Compares

| Tool | Scope | Primary Role | Works Together? |
|---|---|---|---|
| `claude-ip-shield` (this repo) | macOS Only (Desktop + CLI) | End-to-end Agent Skill: guided install, 4-layer fail-closed hardening, read-only audit, and rollback | Core shield |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + basic Windows | Read-only local diagnostic & HTML report (27 related domains & IP checks, WebRTC, LuLu check) | Yes — pair it for diagnostics after hardening |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI hook | Session-start & pre-prompt IP geolocation checks inside Claude Code CLI only | Optional — does not enforce Clash Party or OS firewall rules |

## Four-Layer Fail-Closed Architecture

```mermaid
flowchart LR
  App["Claude Desktop / Claude Code CLI"] --> Env["Layer 2: ~/.claude/settings.json (127.0.0.1:17896)"]
  App --> AllowIDs["Layer 3a: LuLu Passive (3 Signed IDs -> 127.0.0.1:17896 only)"]
  Helpers["ShipIt / chrome_crashpad_handler"] --> BlockIDs["Layer 3b: LuLu Passive (2 Signed IDs + 2 Dirs -> Block *:*)"]
  Env --> Listener["Layer 1: Clash Party Listener (127.0.0.1:17896, udp=false)"]
  AllowIDs --> Listener
  Listener --> Group["Fallback Group (Clean Residential Nodes -> REJECT)"]
  Group -.->|"Verified by"| Audit["Layer 4: Fail-Closed Verification & Read-Only Audit"]
```

- Layer 1 (Clash Party) binds a dedicated `mixed` listener on `127.0.0.1:17896` (`udp: false`) directly to a `fallback` proxy group that ends in `REJECT` (never `DIRECT`), blocks Claude UDP/443 (QUIC), and routes Claude processes (`Claude`, `Claude Helper`, `claude`, `claude.exe`, embedded CLI path), Anthropic's 6 core domains, and WebRTC STUN ports (`3478`, `19302`) through that group. Prefer `clash-party-override.js` (idempotent + static `config.proxies` validation) or `clash-party-override.yaml` (`+listeners`/`+proxy-groups`/`+rules` prepend syntax + `empty-fallback: REJECT`).
- Layer 2 (`~/.claude/settings.json`) pins `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, and `https_proxy` to `http://127.0.0.1:17896`, with unported IPv4/IPv6 loopback (`localhost,127.0.0.1,::1`) in `NO_PROXY`/`no_proxy` and zero wildcard or Anthropic domain bypasses.
- Layer 3 (LuLu v4.6.0+ passive mode) disables `allowLocalHost` (`allowLocalHost=false`) and global allowlists (`useAllowList=false`), keeps non-Claude apps quiet (`passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`), restricts `com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and `com.anthropic.claude-code` to `127.0.0.1:17896` (blocking `*:*`), blocks `ShipIt` and `chrome_crashpad_handler` on both `127.0.0.1:17896` and `*:*`, and keeps both directory fallbacks block-only (`*:*`).
- Layer 4 (fail-closed verification) confirms that when all configured proxy nodes are unavailable or Clash Party stops, requests fail with no direct leak.

## Official Software & Verification Links

Install missing software only after explicit user confirmation:

| Software | Homebrew Cask | Official Link |
|---|---|---|
| Clash Party (formerly Mihomo Party) | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu Firewall (Objective-See, v4.6.0+) | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| Claude Desktop | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

- Real browser egress check: [ip.net.coffee/claude/](https://ip.net.coffee/claude/) (verify residential IP, Trust Score, DNS, WebRTC UDP, and IPv6).
- Optional third-party CLI diagnostic: `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)).

> **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, adds redundant interception and license cost, and is unnecessary when LuLu v4.6.0+ passive mode enforces per-process socket rules cleanly alongside TUN for free.

## Safety Guardrails, Rollback & Known macOS Diagnostic Nuances

- Every agent workflow starts with `audit_claude_ip.sh` (read-only), backs up target files, displays the exact diff, and asks for explicit confirmation before any write; LuLu's Network Extension approval in System Settings is always clicked by the human user.
- Every layer reverts independently; see [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md), [skills/claude-ip-shield/references/architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md), and [LICENSE](LICENSE).
- Non-root `lsof` cannot see port `17896` because Clash Party TUN runs `mihomo` as `root`; use `netstat -an -p tcp | grep 17896` (as both `audit_claude_ip.sh` and `claude-leak-check` `0.1.3`/`0.2.0` do).
- On macOS, `route -n get 198.18.4.0` diverges from `route -n get 198.18.4.1` (`utun`) for `.0`-ending Fake-IPs; inspect `netstat -rn` and Clash Party's live Connections log to verify TUN routing, test the dedicated proxy chain separately via `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace`, and confirm end-to-end browser egress at `https://ip.net.coffee/claude/`.
- This repository provides generic templates and read-only audit tooling only; users are responsible for complying with applicable service terms and local network policies.

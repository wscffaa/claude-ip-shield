<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg" />
    <img alt="claude-ip-shield — macOS Only 4-Layer Fail-Closed IP Shield" src=".github/assets/hero-dark.svg" width="780" />
  </picture>

  <p><strong>macOS Only</strong> four-layer fail-closed IP leak shield for Claude Desktop &amp; Claude Code CLI.</p>

  <p>
    <a href="https://github.com/wscffaa/claude-ip-shield/actions/workflows/test-skill.yml"><img alt="CI" src="https://github.com/wscffaa/claude-ip-shield/actions/workflows/test-skill.yml/badge.svg" /></a>
    <a href="https://github.com/wscffaa/claude-ip-shield/releases"><img alt="Release" src="https://img.shields.io/github/v/release/wscffaa/claude-ip-shield?style=flat-square&color=10B981&label=release" /></a>
    <img alt="Platform: macOS Only" src="https://img.shields.io/badge/platform-macOS%20Only-111827?style=flat-square&logo=apple&logoColor=white" />
    <img alt="Stack: Clash Party + LuLu v4.6+" src="https://img.shields.io/badge/stack-Clash%20Party%20%2B%20LuLu%20v4.6%2B-0EA5E9?style=flat-square" />
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-38BDF8?style=flat-square" /></a>
  </p>

  <p>
    <a href="#quick-start">Quick Start</a> ·
    <a href="#live-audit-demo">Audit Demo</a> ·
    <a href="#four-layer-fail-closed-architecture">Architecture</a> ·
    <a href="#how-it-compares">Compare</a> ·
    <a href="#official-software--verification">Software</a> ·
    <a href="#faq-safety--troubleshooting">FAQ</a>
  </p>
</div>

# claude-ip-shield

English | [中文](README.zh.md)

> [!IMPORTANT]
>
> **macOS Only · Clash Party ONLY · Fail-Closed (`REJECT`, never `DIRECT`).** This skill hardens Claude Desktop and Claude Code CLI exclusively with **Clash Party** and **LuLu Firewall (v4.6.0+ passive mode)**. Untested proxy clients and Proxifier are intentionally excluded.

## Why Residential IP + TUN Still Leaks

- Switching Clash Party to Direct or Global mode can route Claude traffic straight through your local ISP interface.
- Upstream residential node outages silently fall back to direct egress unless the proxy group terminates with `REJECT`.
- Chromium/Electron uses QUIC (UDP/443) and background helpers (`ShipIt`, `chrome_crashpad_handler`) that bypass shell proxy variables.
- Cold-start windows on boot or wake let Claude connect before proxy rules attach unless an OS-level Network Extension firewall enforces per-signature rules.

## Quick Start

### Option 1: Cross-Host Agent Skill (`skills.sh`)

Works across Claude Code, Codex, Antigravity, Cursor, and OpenCode:

```sh
npx skills add wscffaa/claude-ip-shield
```

### Option 2: Native Claude Code Plugin Marketplace

Install directly inside Claude Code:

```text
/plugin marketplace add wscffaa/claude-ip-shield
/plugin install ip-shield@claude-ip-shield
```

### Option 3: 30-Second Read-Only Audit

Run the bundled read-only audit script before touching any host configuration (zero writes; never prints API keys, proxy credentials, `NO_PROXY` hostnames, active profile names, raw `curl` stderr, or user IPs):

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

## Live Audit Demo

<div align="center">
  <img alt="claude-ip-shield read-only terminal audit demo" src=".github/assets/audit-demo.gif" width="820" />
</div>

Exit codes: `0` = all checks verified pass, `1` = one or more checks failed, `2` = invalid CLI arguments, `3` = no failures detected but root-owned LuLu files are `unverified` (verify manually in the LuLu UI).

<details>
<summary>Inspect raw sanitized text output &amp; <code>--json</code> schema notes</summary>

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

Pass `--json` for compact machine-readable output (`schemaVersion: 1`, strictly sanitized booleans/counts/enums with zero raw proxy URLs, credentials, or profile names).

</details>

## Four-Layer Fail-Closed Architecture

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg" />
    <img alt="Four-layer fail-closed architecture for claude-ip-shield" src=".github/assets/architecture-dark.svg" width="880" />
  </picture>
</div>

| Layer | Component | Enforced Fail-Closed Contract |
|---|---|---|
| Layer 1 | Clash Party (`clash-party-override.js` / `+listeners`, `+proxy-groups`, `+rules` YAML) | Dedicated `127.0.0.1:17896` (`udp: false`) pinned to a `fallback` group ending in `REJECT` (`empty-fallback: REJECT`, never `DIRECT`); blocks Claude UDP/443 (QUIC) and routes Claude processes, 6 Anthropic domains, and STUN ports (`3478`, `19302`) |
| Layer 2 | `~/.claude/settings.json` | Pins `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy` to `http://127.0.0.1:17896` with unported IPv4/IPv6 loopback (`localhost,127.0.0.1,::1`) and zero `*` or Anthropic domain bypasses |
| Layer 3 | LuLu v4.6.0+ Passive Mode | `disabled=false`, `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false`; 3 signed IDs (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, `com.anthropic.claude-code`) allowed only to `127.0.0.1:17896`; `ShipIt`, `chrome_crashpad_handler`, and 2 directory fallbacks blocked `*:*` |
| Layer 4 | Read-Only Audit & Browser Check | `audit_claude_ip.sh` decodes native `NSKeyedArchiver` plists, runs isolated `curl -q --noproxy ''` probes, and pairs with `https://ip.net.coffee/claude/` |

## How It Compares

| Tool | Scope | Primary Role | Works Together? |
|---|---|---|---|
| `claude-ip-shield` (this repo) | macOS Only (Desktop + CLI) | End-to-end Agent Skill & Claude Code plugin: guided install, 4-layer fail-closed hardening, read-only audit, and rollback | Core shield |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + basic Windows | Read-only local diagnostic & HTML report (27 related domains & IP checks, WebRTC, LuLu check) | Yes — pair it for diagnostics after hardening |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI hook | Session-start & pre-prompt IP geolocation checks inside Claude Code CLI only | Optional — does not enforce Clash Party or OS firewall rules |

## Official Software & Verification

Install missing software only after explicit user confirmation:

| Software | Homebrew Cask | Official Link |
|---|---|---|
| Clash Party (formerly Mihomo Party) | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu Firewall (Objective-See, v4.6.0+) | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| Claude Desktop | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

Real browser egress check: [ip.net.coffee/claude/](https://ip.net.coffee/claude/) (verify residential IP, Trust Score, DNS, WebRTC UDP, and IPv6). Optional third-party CLI diagnostic: `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)).

> [!TIP]
>
> **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, adds redundant interception and license cost, and is unnecessary when free, open-source LuLu v4.6.0+ passive mode enforces per-process Network Extension rules cleanly alongside TUN.

## FAQ, Safety & Troubleshooting

<details>
<summary>Safety guardrails &amp; independent layer-by-layer rollback</summary>

Every agent workflow starts with read-only `audit_claude_ip.sh`, backs up target files, displays the exact diff, and asks for explicit confirmation before any write. LuLu's macOS Network Extension approval in System Settings is always clicked by the human user. Every layer reverts independently; see [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md) and [skills/claude-ip-shield/references/architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md).

</details>

<details>
<summary>Known macOS diagnostic nuances (<code>lsof</code> root visibility &amp; <code>.0</code> Fake-IP routes)</summary>

Non-root `lsof` cannot see port `17896` because Clash Party TUN runs `mihomo` as `root`; verify with `netstat -an -p tcp | grep 17896` (as both `audit_claude_ip.sh` and `claude-leak-check` `0.1.3`/`0.2.0` do). On macOS, `route -n get 198.18.4.0` diverges from `route -n get 198.18.4.1` (`utun`) for `.0`-ending Fake-IPs; inspect `netstat -rn` and Clash Party's live Connections log to verify TUN routing, and verify the dedicated proxy chain separately via `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace`.

</details>

## Community, Security & License

- Read [SECURITY.md](SECURITY.md) for private vulnerability reporting, [CHANGELOG.md](CHANGELOG.md) for release history, [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for community standards, and [CONTRIBUTING.md](https://github.com/wscffaa/claude-ip-shield/blob/main/CONTRIBUTING.md) for contributor guidelines.
- Licensed under the [MIT License](LICENSE). This repository provides generic templates and read-only audit tooling only; users are responsible for complying with applicable service terms and local network policies.

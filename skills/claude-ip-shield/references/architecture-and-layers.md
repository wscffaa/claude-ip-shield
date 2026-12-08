# Four-Layer Architecture & Hardening Guide

This reference details each layer of `claude-ip-shield` on macOS (**macOS Only**). Back up every existing file, show the exact diff, and confirm with the user before applying any layer.

## Layer 1: Clash Party Dedicated Listener & `REJECT` Fallback

Clash Party (mihomo core) supports JavaScript Overrides and YAML Overrides. Using a dedicated `listeners` entry pinned to a `fallback` proxy group isolates Claude traffic from Clash Party's global mode selector (Rule, Global, or Direct).

### Key design properties

- Dedicated loopback listener: `name: claude-only`, `type: mixed`, `port: 17896`, `listen: 127.0.0.1`, `udp: false`, `proxy: "<YOUR_CLAUDE_FAIL_CLOSED_GROUP>"`. Setting `udp: false` prevents UDP/QUIC bypass on the dedicated port, and binding `proxy:` directly makes the listener immune to switching Clash Party to Direct or Global mode.
- Fail-closed `fallback` group: place your clean supported-region residential proxy nodes first, strip `DIRECT`, set `empty-fallback: REJECT` for supported mihomo builds, and always end `proxies` with `REJECT`. When all configured nodes are unavailable, requests fail rather than leaking over a direct ISP interface. To put Claude in explicit lockdown mode, set `CLAUDE_PROXIES = []` in `clash-party-override.js` to emit `["REJECT"]` only.
- Prepended top rules: prepend rules in this exact order before existing subscription rules:
  1. Block UDP/443 (QUIC) for `Claude.app` (`AND,((PROCESS-NAME,Claude),(NETWORK,UDP),(DST-PORT,443)),REJECT`) so Chromium/Electron cannot bypass TCP proxy rules via HTTP/3.
  2. Route Claude processes and binaries to `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>`: `Claude`, `Claude Helper`, `claude`, `claude.exe` (Homebrew arm64 cask ships the real binary named `claude.exe`), and the Claude Desktop embedded `claude` path regex.
  3. Route all 6 Anthropic core domains (`anthropic.com`, `claude.ai`, `claude.com`, `claudeusercontent.com`, `claudemcpclient.com`, `claudemcpcontent.com`) and WebRTC STUN ports (`DST-PORT,3478`, `DST-PORT,19302`) to `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>`.

### Applying Layer 1

1. **JavaScript Override (recommended primary)**: copy `templates/clash-party-override.js` into Clash Party → **Override** → **New Local Override (JS)**, replace `CLAUDE_GROUP` and every placeholder in `CLAUDE_PROXIES` with static proxy node names defined under `config.proxies`, bind it to your active profile, and reload Clash Party. The JS override deduplicates listeners, proxy groups, and rules idempotently and throws an Error if any `<YOUR_...>` placeholder remains or if any non-empty `CLAUDE_PROXIES` entry cannot be verified against static `config.proxies` (for `proxy-providers`, configure `use:` explicitly in mihomo).
2. **YAML Override (alternative)**: `templates/clash-party-override.yaml` uses Clash Party v2.0.5+'s native `deepMerge` array-prepend keys (`+listeners`, `+proxy-groups`, `+rules`) and includes `empty-fallback: REJECT` (honored on mihomo builds supporting it) so existing profile arrays are preserved rather than replaced. Before binding it, confirm your profile does not already define a listener on port `17896` or a proxy group with the same name.

## Layer 2: Claude Code CLI Proxy Pinning (`~/.claude/settings.json`)

Pinning the proxy inside `~/.claude/settings.json` ensures user-level Claude Code CLI sessions route through `127.0.0.1:17896`.

1. Back up the existing file first: `cp -a ~/.claude/settings.json ~/.claude/settings.json.bak.$(date +%Y%m%d%H%M%S)` (skip if absent).
2. Merge the `env` block from `templates/claude-settings.env.json` into `~/.claude/settings.json` without removing existing keys:
   - `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy` = `"http://127.0.0.1:17896"`
   - `NO_PROXY`, `no_proxy` = `"localhost,127.0.0.1,::1"` (comma- or space-separated; include both IPv4 and IPv6 loopback, and NEVER include `*`, catch-all TLDs, or any Anthropic domain)
3. **Settings precedence**: `~/.claude/settings.json` is user-level configuration. Higher-precedence managed settings, `.claude/settings.local.json`, project `.claude/settings.json`, or exported shell variables (`HTTP_PROXY`, `NO_PROXY`) can override it. The snippet below checks only the current shell environment (without printing secrets or credentials); to verify effective runtime settings inside Claude Code or Claude Desktop itself, inspect `/status` in Claude Code or verify live traffic in Clash Party's Connections log alongside isolated proxy probes:

```sh
python3 -c 'import os; print({k: (os.environ.get(k) == "http://127.0.0.1:17896") for k in ("HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy")})'
```

## Layer 3: LuLu Firewall (v4.6.0+) Passive Mode

LuLu operates at the macOS Network Extension layer, reading active policy from `/Library/Objective-See/LuLu/preferences.plist` (and `/Library/Objective-See/LuLu/<currentProfile>/` when a named profile is active).

### Precheck: Disable `allowLocalHost` and Review Global Allowlists

In LuLu v4.6.0, missing `allowLocalHost` defaults to `true`, and both `allowLocalHost` and global allowlists evaluate **before** per-process rules. If `allowLocalHost` remains enabled, `ShipIt`, `chrome_crashpad_handler`, or other Claude binaries can still reach `127.0.0.1:17896` or other local ports despite block rules. Explain this side effect (local loopback connections from other processes remain allowed under passive mode's default allow action, while explicit Claude block rules now govern localhost too) and obtain explicit user approval before setting `allowLocalHost=false` and auditing global allowlists in LuLu Preferences.

### Passive Mode Settings

- `disabled = false`
- `passiveMode = true`
- `passiveModeAction = 0` (allow unmatched non-Claude connections by default)
- `passiveModeRules = 0` (do not auto-save temporary rules for unmatched apps)
- `allowLocalHost = false` (required so per-process rules govern loopback endpoints)
- `useAllowList = false` (required so global allowlists do not bypass per-process Claude blocks)

### Five Anthropic PBC (`Q6L2SF6YDW`) Identities + Two Block-Only Directory Fallbacks

`templates/lulu-rules.template.json` is a **reference rule specification and audit baseline** (not a directly importable LuLu native archive, because LuLu v4.6.0 Import/Export uses `NSKeyedArchiver` binary data). Configure these rules in the LuLu UI, then back up/export via LuLu's native Export Rules action:

| Signing Identifier / Path | Type | Exact `127.0.0.1:17896` | Wildcard `*:*` |
|---|---|---|---|
| `com.anthropic.claudefordesktop` | Signed ID (`Q6L2SF6YDW`) | Allow | Block |
| `com.anthropic.claudefordesktop.helper` | Signed ID (`Q6L2SF6YDW`) | Allow | Block |
| `com.anthropic.claude-code` | Signed ID (`Q6L2SF6YDW`) | Allow | Block |
| `ShipIt` | Signed ID (`Q6L2SF6YDW`) | Block | Block |
| `chrome_crashpad_handler` | Signed ID (`Q6L2SF6YDW`) | Block | Block |
| `/Applications/Claude.app/*` | Directory fallback | None (do NOT add Allow) | Block |
| `$HOME/Library/Application Support/Claude/claude-code/*` | Directory fallback | None (do NOT add Allow) | Block |

> **Critical precedence rule**: NEVER add `127.0.0.1:17896 -> Allow` on `/Applications/Claude.app/*` or `$HOME/Library/Application Support/Claude/claude-code/*`. LuLu merges directory and signing-identifier candidate rules and prioritizes exact-endpoint matches over wildcard matches, so a directory-level `127.0.0.1:17896 -> Allow` would override wildcard blocks on `ShipIt` and `chrome_crashpad_handler`.

Verify exact signing identifiers on future Claude Desktop releases before adding rules:

```sh
codesign -dv --verbose=4 "/Applications/Claude.app" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "/Applications/Claude.app/Contents/Frameworks/Squirrel.framework/Versions/A/Resources/ShipIt" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "/Applications/Claude.app/Contents/Frameworks/Electron Framework.framework/Versions/A/Helpers/chrome_crashpad_handler" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
```

> **Human approval required**: on first launch, macOS requires a human click in **System Settings → General → Login Items & Extensions** to enable LuLu's Network Extension. Agents must never attempt to automate or bypass this prompt.

## FAQ

- **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, adds redundant proxy overhead, and requires a commercial license. LuLu v4.6.0+ passive mode is free, open-source, and coexists cleanly with Clash Party TUN mode.
- **Can this pattern work on other mihomo-core GUI clients?** Other mihomo-core clients share the same underlying `listeners`, `fallback` (`REJECT`), and rule architecture, though this skill's templates and audit workflow are tested specifically against Clash Party.
- **Why block `ShipIt` and `chrome_crashpad_handler` completely?** Auto-updaters and crash reporters can initiate direct telemetry or download connections outside user proxy settings; blocking them on both `127.0.0.1:17896` and `*:*` prevents unexpected egress while keeping manual updates under user control.

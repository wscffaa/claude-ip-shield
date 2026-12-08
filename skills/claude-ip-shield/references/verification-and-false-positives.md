# Verification Checklist & Known False Positives

Run verification after applying or modifying any layer, and periodically after Clash Party, LuLu, or Claude updates.

## 1. Bundled Read-Only Audit Script

Run the bundled script from the skill root:

```sh
./scripts/audit_claude_ip.sh
```

Useful flags:

- `--json`: emit a compact, sanitized machine-readable JSON report (never echoes raw proxy URLs, credentials, `NO_PROXY` hostnames, raw `curl` stderr, or user IPs).
- `--offline`: skip live `curl` probes.
- `--port <port>`: audit a custom decimal port (`1..65535`) instead of `17896`.
- `--settings <path>`: inspect an alternate settings file.
- `--lulu-plist <path>` / `--lulu-rules <path>`: override default `/Library/Objective-See/LuLu/preferences.plist` and active-profile `rules.plist`.

### Exit codes

- `0`: all required checks verified and passed (warnings/skips allowed).
- `1`: one or more required checks failed.
- `2`: invalid CLI arguments.
- `3`: no failures detected, but one or more checks are `unverified` (for example, non-root execution cannot read `/Library/Objective-See/LuLu/rules.plist`; verify rules manually in the LuLu UI).

### Expected pass criteria

| Check | Expected Result |
|---|---|
| Installed apps | Clash Party, LuLu, Claude Desktop, and Claude Code CLI detected |
| Dedicated listener | `127.0.0.1:17896` in `LISTEN` state via `netstat -an -p tcp` |
| `~/.claude/settings.json` | All 4 proxy keys equal `http://127.0.0.1:17896`; `NO_PROXY`/`no_proxy` cover unported `localhost`, `127.0.0.1`, `::1` with zero `*` or Anthropic domain bypasses |
| LuLu preferences | `disabled=false`, `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false` (active profile `preferences.plist` must be present and readable) |
| LuLu rules (`NSKeyedArchiver`) | Decoded active `NSKeyedArchiver` plist verifies all 5 `Q6L2SF6YDW` Developer ID keys (`<signingId>:<leafAuthority>`), 2 block-only directory fallbacks, and zero conflicting external/global `Allow` rules (static JSON templates are rejected) |
| Live probe: `claude.ai/cdn-cgi/trace` | Isolated `curl -q --noproxy '' --proxy http://127.0.0.1:17896` returns valid 2-letter `loc=` and `tls=TLSv1.3` |
| Live probe: `api.anthropic.com/v1/models` | Isolated proxy probe returns HTTP `401` (reachable without credentials) |
| Live probe: `siftscience.com` | Isolated proxy probe returns HTTP `200`, `301`, or `302` |

## 2. Real Browser Egress Check

CLI probes cannot inspect browser WebRTC UDP candidates or browser-level IPv6 leaks. Open the following page in a real browser routed through your Clash Party profile:

- `https://ip.net.coffee/claude/`

Verify all five indicators on the page:

1. Egress IP belongs to your intended supported region and clean residential exit.
2. Trust Score is clean (no datacenter/abuse flag).
3. DNS resolver matches the proxy exit region (no local ISP DNS leak).
4. WebRTC UDP does not expose your local ISP public IP.
5. IPv6 is either disabled or exits cleanly through the same supported region.

## 3. Fail-Closed Negative Test

To verify that fail-closed protection triggers on outage without direct leakage:

1. Temporarily disconnect or disable all nodes in `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>` (or stop Clash Party).
2. Run an isolated proxy probe (using `-q` first to ignore `~/.curlrc` and `--noproxy ''` to prevent `NO_PROXY` bypass):

```sh
curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://api.anthropic.com/v1/models
```

3. Confirm the request fails cleanly (connection refused or proxy error) and does not return a direct response.
4. Restore your nodes or restart Clash Party, then re-run `./scripts/audit_claude_ip.sh`.

## 4. Two Known macOS Diagnostic Differences

When running manual checks or the optional third-party diagnostic `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)), keep these two macOS behaviors in mind:

### Issue 1: Non-root `lsof` cannot see port `17896`

- **Cause**: Clash Party's TUN helper runs `mihomo` as `root`. Non-root `lsof -i :17896` (commonly run manually or by custom diagnostic scripts) cannot list `root`-owned sockets on macOS and returns empty output.
- **How to verify**: use `netstat -an -p tcp | grep 17896` (as both `audit_claude_ip.sh` and `claude-leak-check` `0.1.3`/`0.2.0` do on macOS). Seeing `127.0.0.1.17896 ... LISTEN` confirms the listener is active.

### Issue 2: Fake-IP ending in `.0` diverges under `route -n get`

- **Cause**: Clash Party's Fake-IP pool (`198.18.0.0/15`) can allocate valid host addresses whose last octet is `.0` (for example, `198.18.4.0`). On macOS, `route -n get 198.18.4.0` resolves to a non-`utun` interface while `route -n get 198.18.4.1` resolves to `utun`, which demonstrates the `.0`-address diagnostic divergence for those two lookups.
- **How to verify actual routing**:
  - Inspect the OS routing table (`netstat -rn`) for `198.18` / `utun` entries and observe real Claude Desktop / browser connections in Clash Party's live Connections log to confirm Fake-IP/TUN capture.
  - Verify the dedicated proxy chain separately with `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace` (proves the `127.0.0.1:17896` listener chain, independent of Fake-IP/TUN).
  - Verify end-to-end browser egress at `https://ip.net.coffee/claude/`.

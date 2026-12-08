# Rollback & Troubleshooting

Every hardening layer can be reverted independently without affecting the rest of macOS networking. Always inspect backups before restoring and confirm with the user before overwriting live files.

## Layer-by-Layer Rollback

### Rollback Layer 1 (Clash Party Override)

1. Open Clash Party → **Override**.
2. Detach the `claude-ip-shield` JS/YAML override from your active profile (or delete the override entry).
3. Reload the profile in Clash Party. Port `17896` closes and normal profile rules resume.

### Rollback Layer 2 (`~/.claude/settings.json`)

If you saved a timestamped backup before editing:

```sh
ls -lt ~/.claude/settings.json.bak.*
cp -a ~/.claude/settings.json.bak.<TIMESTAMP> ~/.claude/settings.json
```

If no backup exists, remove only the 6 proxy keys (`HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, `NO_PROXY`, `no_proxy`) from the `env` object in `~/.claude/settings.json` while preserving all other settings.

### Rollback Layer 3 (LuLu Firewall Rules)

1. Open LuLu → **Rules** and remove the 5 Anthropic signing-identifier rules (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, `com.anthropic.claude-code`, `ShipIt`, `chrome_crashpad_handler`) plus the 2 Claude directory fallback rules.
2. Restore `allowLocalHost` or toggle **Passive Mode** in LuLu → **Preferences** if desired, or quit/uninstall LuLu via its official uninstaller if no longer needed.

## Common Troubleshooting

### Port `17896` is not listening

- Confirm Clash Party is running and the override is attached to the **active** profile (not merely saved in the Override library).
- Check Clash Party logs for errors in `clash-party-override.js` (for example, unreplaced `<YOUR_...>` placeholders or proxy names not found in `config.proxies`) or `clash-party-override.yaml`.
- Verify `netstat -an -p tcp | grep 17896` instead of `lsof` (root-owned `mihomo` sockets are invisible to non-root `lsof`).

### Claude Code CLI returns connection refused or proxy error

- Expected fail-closed behavior: if every node in `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>` is unreachable, requests fail rather than leaking directly. Check proxy node health in Clash Party and confirm at least one supported-region node is online.
- Settings mismatch or override: run `./scripts/audit_claude_ip.sh --offline` to check `~/.claude/settings.json`, and verify no higher-precedence project/local settings or shell `HTTP_PROXY`/`NO_PROXY` exports override it.

### Claude Desktop fails to load after enabling LuLu rules

- Confirm `com.anthropic.claudefordesktop` and `com.anthropic.claudefordesktop.helper` each have an **Allow** rule for `127.0.0.1:17896` paired with `*:* -> Block`.
- Do **not** add `127.0.0.1:17896 -> Allow` to `/Applications/Claude.app/*` (keep directory fallbacks block-only so `ShipIt` and `chrome_crashpad_handler` remain fully blocked).
- Confirm Clash Party is running before launching Claude Desktop.

### `audit_claude_ip.sh` exits with code `3` (`UNVERIFIED`)

- On macOS, `/Library/Objective-See/LuLu/rules.plist` (and active profile files) are owned by `root` with restricted permissions. `audit_claude_ip.sh` stays strictly read-only, never invokes `sudo` automatically, and exits `3` (`overall: "unverified"`) instead of falsely reporting `pass`. Verify the active rules directly in the LuLu UI or inspect an exported backup.

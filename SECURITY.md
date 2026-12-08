# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `1.x` | Yes |
| `< 1.0` | No |

## Reporting a Vulnerability

Do not open a public GitHub Issue for security vulnerabilities, credential-handling flaws, firewall-bypass bugs, or privacy leaks. Report them privately through [GitHub Security Advisories](https://github.com/wscffaa/claude-ip-shield/security/advisories/new).

Include reproduction steps, macOS version, Clash Party and LuLu versions, and sanitized `--offline --json` output from `skills/claude-ip-shield/scripts/audit_claude_ip.sh`. Never attach raw `~/.claude/settings.json`, proxy passwords, subscription URLs, or personal IP addresses.

## Scope and Non-Goals

- In scope: `skills/claude-ip-shield/scripts/audit_claude_ip.sh` secret/path sanitization, LuLu `NSKeyedArchiver` rule verification logic, Clash Party fail-closed templates (`clash-party-override.js` and `clash-party-override.yaml`), and `curl` proxy isolation.
- Out of scope: upstream vulnerabilities in Clash Party, mihomo, LuLu, Claude Desktop, or Claude Code CLI (report those directly to their respective maintainers), and non-macOS platforms (`claude-ip-shield` is macOS Only).

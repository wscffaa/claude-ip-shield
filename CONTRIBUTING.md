# Contributing to `claude-ip-shield`

Thank you for helping improve `claude-ip-shield` (**macOS Only**). Please review our [Code of Conduct](https://github.com/wscffaa/claude-ip-shield/blob/main/CODE_OF_CONDUCT.md) and [Security Policy](https://github.com/wscffaa/claude-ip-shield/blob/main/SECURITY.md) before opening an Issue or Pull Request.

## Local Verification

Run the read-only audit script and isolated unit test suite before opening a Pull Request:

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
bash -n skills/claude-ip-shield/scripts/audit_claude_ip.sh
node --check skills/claude-ip-shield/templates/clash-party-override.js
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v
```

## Contribution Rules

- Keep scope focused on **macOS + Clash Party + LuLu v4.6.0+ passive mode + `~/.claude/settings.json`**; do not add untested proxy clients or Proxifier configurations.
- Never commit API keys, auth tokens, proxy credentials, subscription URLs, real IP addresses, local user paths, or Python bytecode (`__pycache__/`, `*.pyc`).
- Keep `skills/claude-ip-shield/scripts/audit_claude_ip.sh` strictly read-only and preserve `schemaVersion: 1` JSON compatibility and exit codes `0`/`1`/`2`/`3`.
- Keep all tests isolated inside temporary directories so running tests never modifies host macOS configurations.

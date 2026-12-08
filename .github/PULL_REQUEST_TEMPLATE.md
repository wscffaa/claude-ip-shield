## Summary

- What changed and why:

## Verification

- [ ] `bash -n skills/claude-ip-shield/scripts/audit_claude_ip.sh`
- [ ] `node --check skills/claude-ip-shield/templates/clash-party-override.js`
- [ ] `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v`
- [ ] Confirmed zero API keys, proxy credentials, personal IPs, local paths, or `.pyc` files in diff

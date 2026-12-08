# Changelog

All notable changes to `claude-ip-shield` are documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-08

### Added

- Cross-host **macOS Only** Agent Skill (`skills/claude-ip-shield/SKILL.md`) with progressive-disclosure references for four-layer fail-closed IP leak protection (`Clash Party` + `LuLu v4.6.0+ passive mode`).
- Generic Clash Party overrides (`clash-party-override.js` with static `config.proxies` validation and explicit `[]` lockdown mode; `clash-party-override.yaml` with Clash Party v2.0.5 `+listeners`/`+proxy-groups`/`+rules` prepend syntax and `empty-fallback: REJECT`).
- Claude Code CLI proxy-pinning template (`claude-settings.env.json`) and LuLu v4.6.0+ reference rule specification (`lulu-rules.template.json`) covering all five Anthropic PBC (`Q6L2SF6YDW`) `codesign` identities (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, `com.anthropic.claude-code`, `ShipIt`, `chrome_crashpad_handler`) plus two block-only directory fallbacks.
- Pure read-only audit script (`skills/claude-ip-shield/scripts/audit_claude_ip.sh`) with native binary/XML `NSKeyedArchiver` LuLu decoding, strict output sanitization, isolated `curl -q --noproxy ''` probes, exit codes `0`/`1`/`2`/`3`, and `schemaVersion: 1` JSON output.
- Native Claude Code plugin marketplace manifests (`.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`), dark/light SVG visual assets, reproducible terminal audit demo GIF, and isolated Python unit test suite (`tests/test_audit_claude_ip.py`).

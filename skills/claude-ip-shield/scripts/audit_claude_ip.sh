#!/usr/bin/env bash
set -euo pipefail

# Read-only audit script for claude-ip-shield (macOS Only: Clash Party + LuLu v4.6+ passive mode).
# Performs zero writes to host configuration or system state.

PORT=17896
JSON_OUTPUT=0
OFFLINE=0
SETTINGS_PATH="${HOME}/.claude/settings.json"
LULU_PLIST_PATH="/Library/Objective-See/LuLu/preferences.plist"
LULU_RULES_PATH="/Library/Objective-See/LuLu/rules.plist"
LULU_RULES_EXPLICIT=0

APPS_DIR="${AUDIT_APPS_DIR:-/Applications}"
NETSTAT_CMD="${AUDIT_NETSTAT_CMD:-netstat}"
CURL_CMD="${AUDIT_CURL_CMD:-curl}"

usage() {
  cat <<'EOF'
Usage: audit_claude_ip.sh [OPTIONS]

Pure read-only audit for four-layer macOS Claude egress shielding
(Clash Party dedicated listener + ~/.claude/settings.json + LuLu v4.6+ passive mode).

Options:
  --help, -h             Show this help message and exit 0
  --json                 Emit compact structured JSON report
  --offline              Skip live curl network probes
  --port <port>          Dedicated localhost proxy port (default: 17896, decimal 1..65535)
  --settings <path>      Path to Claude settings.json (default: ~/.claude/settings.json)
  --lulu-plist <path>    Path to LuLu preferences plist (default: /Library/Objective-See/LuLu/preferences.plist)
  --lulu-rules <path>    Path to LuLu NSKeyedArchiver rules plist (default: active profile or /Library/Objective-See/LuLu/rules.plist)

Examples:
  ./audit_claude_ip.sh
  ./audit_claude_ip.sh --offline --json
  ./audit_claude_ip.sh --port 17896 --settings ~/.claude/settings.json

Exit codes:
  0  All required checks verified and passed (warnings/skips allowed)
  1  One or more required checks failed
  2  Invalid CLI arguments
  3  No failures detected, but one or more checks are unverified (e.g. root-owned LuLu files unreadable)

JSON schema summary (--json):
  {"schemaVersion":1,"port":17896,"offline":false,"overall":"pass|unverified|fail",
   "counts":{"pass":0,"warn":0,"unverified":0,"fail":0,"skip":0},
   "checks":[{"id":"...","status":"pass|warn|unverified|fail|skip","summary":"...","details":{}}]}
EOF
}

die_usage() {
  printf 'error: %s\n' "$1" >&2
  printf 'Run with --help for usage.\n' >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --help|-h)
      usage
      exit 0
      ;;
    --json)
      JSON_OUTPUT=1
      shift
      ;;
    --offline)
      OFFLINE=1
      shift
      ;;
    --port)
      [[ $# -ge 2 ]] || die_usage "--port requires a value"
      PORT="$2"
      shift 2
      ;;
    --settings)
      [[ $# -ge 2 ]] || die_usage "--settings requires a value"
      SETTINGS_PATH="$2"
      shift 2
      ;;
    --lulu-plist)
      [[ $# -ge 2 ]] || die_usage "--lulu-plist requires a value"
      LULU_PLIST_PATH="$2"
      shift 2
      ;;
    --lulu-rules)
      [[ $# -ge 2 ]] || die_usage "--lulu-rules requires a value"
      LULU_RULES_PATH="$2"
      LULU_RULES_EXPLICIT=1
      shift 2
      ;;
    *)
      die_usage "unknown option: $1"
      ;;
  esac
done

# Strict decimal validation (rejects leading zeros like 08 and >5-digit ints safely on Bash 3.2+).
if ! [[ "$PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( 10#$PORT < 1 || 10#$PORT > 65535 )); then
  die_usage "invalid --port value '${PORT}' (must be a decimal integer in 1..65535)"
fi

if ! command -v python3 >/dev/null 2>&1; then
  printf 'error: python3 is required to run audit_claude_ip.sh\n' >&2
  exit 1
fi

export AUDIT_PORT="$PORT"
export AUDIT_JSON="$JSON_OUTPUT"
export AUDIT_OFFLINE="$OFFLINE"
export AUDIT_SETTINGS_PATH="$SETTINGS_PATH"
export AUDIT_LULU_PLIST_PATH="$LULU_PLIST_PATH"
export AUDIT_LULU_RULES_PATH="$LULU_RULES_PATH"
export AUDIT_LULU_RULES_EXPLICIT="$LULU_RULES_EXPLICIT"
export AUDIT_APPS_DIR_RESOLVED="$APPS_DIR"
export AUDIT_NETSTAT_CMD_RESOLVED="$NETSTAT_CMD"
export AUDIT_CURL_CMD_RESOLVED="$CURL_CMD"

python3 - <<'PY'
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys

PORT = int(os.environ["AUDIT_PORT"])
PORT_STR = str(PORT)
JSON_OUTPUT = os.environ["AUDIT_JSON"] == "1"
OFFLINE = os.environ["AUDIT_OFFLINE"] == "1"
SETTINGS_PATH = os.environ["AUDIT_SETTINGS_PATH"]
LULU_PLIST_PATH = os.environ["AUDIT_LULU_PLIST_PATH"]
LULU_RULES_PATH = os.environ["AUDIT_LULU_RULES_PATH"]
LULU_RULES_EXPLICIT = os.environ["AUDIT_LULU_RULES_EXPLICIT"] == "1"
APPS_DIR = os.environ["AUDIT_APPS_DIR_RESOLVED"]
NETSTAT_CMD = os.environ["AUDIT_NETSTAT_CMD_RESOLVED"]
CURL_CMD = os.environ["AUDIT_CURL_CMD_RESOLVED"]

EXPECTED_PROXY = f"http://127.0.0.1:{PORT}"
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")
NO_PROXY_KEYS = ("NO_PROXY", "no_proxy")
PROTECTED_DOMAINS = (
    "anthropic.com",
    "claude.ai",
    "claude.com",
    "claudeusercontent.com",
    "claudemcpclient.com",
    "claudemcpcontent.com",
)
CATCH_ALL_BYPASS_TOKENS = {"*", ".*", "com", ".com", "ai", ".ai"}
ANTHROPIC_TEAM_ID = "Q6L2SF6YDW"

ALLOW_PROXY_IDENTITIES = (
    "com.anthropic.claudefordesktop",
    "com.anthropic.claudefordesktop.helper",
    "com.anthropic.claude-code",
)
BLOCK_ALL_IDENTITIES = (
    "ShipIt",
    "chrome_crashpad_handler",
)
CLAUDE_APP_DIR_PREFIX = "/Applications/Claude.app"
CLAUDE_CODE_DIR_SUFFIX = "/Library/Application Support/Claude/claude-code"
GLOBAL_RULE_KEYS = {"", "*", "global", "GLOBAL"}

LOC_RE = re.compile(r"^[A-Z]{2}$")
TLS_RE = re.compile(r"^TLSv[0-9.]+$")
WARP_RE = re.compile(r"^(off|on|plus)$")
HTTP_CODE_RE = re.compile(r"^[0-9]{3}$")

checks = []
resolved_active_rules_path = LULU_RULES_PATH


def add_check(check_id, status, summary, details=None):
    checks.append({
        "id": check_id,
        "status": status,
        "summary": summary,
        "details": details if details is not None else {},
    })


def check_software():
    clash_party = os.path.exists(os.path.join(APPS_DIR, "Clash Party.app"))
    lulu = os.path.exists(os.path.join(APPS_DIR, "LuLu.app"))
    claude_desktop = os.path.exists(os.path.join(APPS_DIR, "Claude.app"))
    claude_cli = shutil.which("claude") is not None
    brew = shutil.which("brew") is not None

    installed = {
        "clashParty": clash_party,
        "lulu": lulu,
        "claudeDesktop": claude_desktop,
        "claudeCodeCli": claude_cli,
        "homebrew": brew,
    }
    missing_core = [
        name for name, present in (
            ("Clash Party", clash_party),
            ("LuLu", lulu),
            ("Claude Desktop", claude_desktop),
            ("Claude Code CLI", claude_cli),
        )
        if not present
    ]
    if not missing_core:
        add_check("software", "pass", "All core applications detected", installed)
    else:
        add_check(
            "software",
            "fail",
            "Missing core applications: " + ", ".join(missing_core),
            installed,
        )


def check_listener():
    try:
        proc = subprocess.run(
            [NETSTAT_CMD, "-an", "-p", "tcp"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except FileNotFoundError:
        add_check("listener", "fail", "netstat command not found")
        return
    except subprocess.TimeoutExpired:
        add_check("listener", "fail", "netstat timed out while inspecting TCP listeners")
        return

    if proc.returncode != 0:
        add_check(
            "listener",
            "fail",
            f"netstat exited with code {proc.returncode}",
            {"returncode": proc.returncode},
        )
        return

    # Match both macOS (127.0.0.1.17896 ... LISTEN) and Linux (127.0.0.1:17896 ... LISTEN).
    pattern = re.compile(rf"127\.0\.0\.1[\.:]{PORT}\b.*\bLISTEN\b")
    matched = any(pattern.search(line) for line in proc.stdout.splitlines())
    if matched:
        add_check(
            "listener",
            "pass",
            f"Dedicated loopback listener active on 127.0.0.1:{PORT}",
            {"port": PORT, "listening": True},
        )
    else:
        add_check(
            "listener",
            "fail",
            f"No LISTEN socket found on 127.0.0.1:{PORT} via netstat",
            {"port": PORT, "listening": False},
        )


def unported_loopback_token(raw_token):
    """Return canonical loopback host ONLY if token is unported (rejects localhost:1, [::1]:1)."""
    token = raw_token.strip().lower()
    if token in ("localhost", "127.0.0.1", "::1", "[::1]"):
        return "::1" if token in ("::1", "[::1]") else token
    return None


def strip_optional_port_for_bypass_check(raw_token):
    token = raw_token.strip().lower()
    if token.startswith("[") and "]" in token:
        return token[1:token.index("]")]
    if token.count(":") == 1:
        host, maybe_port = token.rsplit(":", 1)
        if maybe_port.isdigit():
            return host
    return token


def is_protected_or_wildcard_bypass(raw_token):
    token = strip_optional_port_for_bypass_check(raw_token)
    if token in CATCH_ALL_BYPASS_TOKENS:
        return True
    cleaned = token.lstrip("*").lstrip(".")
    if not cleaned:
        return True
    for domain in PROTECTED_DOMAINS:
        if cleaned == domain or cleaned.endswith("." + domain):
            return True
    return False


def check_settings():
    if not os.path.exists(SETTINGS_PATH):
        add_check("settings", "fail", "Claude settings file not found", {"exists": False})
        return

    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        add_check(
            "settings",
            "fail",
            f"Unable to parse Claude settings JSON ({type(exc).__name__})",
            {"exists": True, "validJson": False},
        )
        return

    if not isinstance(data, dict) or not isinstance(data.get("env"), dict):
        add_check(
            "settings",
            "fail",
            "Claude settings JSON missing 'env' object",
            {"exists": True, "validJson": True, "hasEnv": False},
        )
        return

    env = data["env"]
    # Strictly allowlist ONLY the 6 proxy keys and NEVER emit raw values, URLs, credentials, or hostnames.
    sanitized_keys = {}
    problems = []

    for key in PROXY_KEYS:
        val = env.get(key)
        present = isinstance(val, str) and len(val) > 0
        matches = val == EXPECTED_PROXY
        has_creds = isinstance(val, str) and ("@" in val)
        sanitized_keys[key] = {
            "present": present,
            "matchesExpected": matches,
            "hasCredentials": has_creds,
        }
        if not matches:
            problems.append(f"{key} mismatch")

    for key in NO_PROXY_KEYS:
        val = env.get(key)
        if not isinstance(val, str) or not val.strip():
            sanitized_keys[key] = {
                "present": False,
                "hasLoopback": False,
                "hasWildcardOrProtectedBypass": False,
                "entryCount": 0,
            }
            problems.append(f"{key} missing")
            continue

        raw_tokens = [t for t in re.split(r"[,\s]+", val.strip()) if t]
        loopback_set = {lb for lb in (unported_loopback_token(t) for t in raw_tokens) if lb is not None}
        has_loopback = {"localhost", "127.0.0.1", "::1"}.issubset(loopback_set)
        has_bypass = any(is_protected_or_wildcard_bypass(t) for t in raw_tokens)
        sanitized_keys[key] = {
            "present": True,
            "hasLoopback": has_loopback,
            "hasWildcardOrProtectedBypass": has_bypass,
            "entryCount": len(raw_tokens),
        }
        if not has_loopback:
            problems.append(f"{key} missing unported IPv4/IPv6 loopback entries")
        if has_bypass:
            problems.append(f"{key} contains wildcard or protected-domain bypass")

    if not problems:
        add_check(
            "settings",
            "pass",
            f"All 4 proxy keys pinned to loopback port {PORT} with safe IPv4/IPv6 loopback NO_PROXY",
            {"proxyKeys": sanitized_keys},
        )
    else:
        add_check(
            "settings",
            "fail",
            "Proxy pinning incomplete: " + "; ".join(problems),
            {"proxyKeys": sanitized_keys},
        )


def load_plist_only(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    return plistlib.loads(raw)


def strict_bool(val):
    return val if isinstance(val, bool) else None


def objc_bool_truthy(val):
    """Match Objective-C NSNumber/NSString boolValue semantics (any non-zero int or True is truthy)."""
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes", "y")
    return False


def strict_int(val):
    return val if isinstance(val, int) and not isinstance(val, bool) else None


def check_lulu_preferences():
    global resolved_active_rules_path

    if not os.path.exists(LULU_PLIST_PATH):
        add_check(
            "lulu_preferences",
            "unverified",
            "LuLu preferences plist not found; verify LuLu passive mode manually in LuLu UI",
            {"exists": False, "hasActiveProfile": False, "activeProfileState": "none"},
        )
        return

    try:
        prefs = load_plist_only(LULU_PLIST_PATH)
    except PermissionError:
        add_check(
            "lulu_preferences",
            "unverified",
            "LuLu preferences plist requires elevated privileges to read; verify in LuLu UI",
            {"exists": True, "readable": False, "hasActiveProfile": False, "activeProfileState": "none"},
        )
        return
    except Exception as exc:
        add_check(
            "lulu_preferences",
            "fail",
            f"Failed to parse LuLu preferences plist ({type(exc).__name__})",
            {"exists": True, "readable": True, "hasActiveProfile": False, "activeProfileState": "none"},
        )
        return

    if not isinstance(prefs, dict):
        add_check(
            "lulu_preferences",
            "fail",
            "LuLu preferences plist root is not a dictionary",
            {"hasActiveProfile": False, "activeProfileState": "none"},
        )
        return

    raw_profile = prefs.get("currentProfile")
    has_active_profile = isinstance(raw_profile, str) and bool(raw_profile.strip())
    active_profile_state = "none"
    target = prefs

    if has_active_profile:
        base_dir = os.path.dirname(os.path.abspath(LULU_PLIST_PATH))
        profile_dir = os.path.join(base_dir, raw_profile.strip())
        if not LULU_RULES_EXPLICIT:
            resolved_active_rules_path = os.path.join(profile_dir, "rules.plist")
        profile_prefs_path = os.path.join(profile_dir, "preferences.plist")
        if not os.path.exists(profile_prefs_path):
            # Never silently reuse root preferences as verified when active profile prefs are missing.
            add_check(
                "lulu_preferences",
                "unverified",
                "Active LuLu profile preferences.plist not found; verify active profile settings in LuLu UI",
                {"hasActiveProfile": True, "activeProfileState": "missing"},
            )
            return
        try:
            prof_prefs = load_plist_only(profile_prefs_path)
        except PermissionError:
            add_check(
                "lulu_preferences",
                "unverified",
                "Active LuLu profile preferences require elevated privileges to read; verify in LuLu UI",
                {"hasActiveProfile": True, "activeProfileState": "unreadable"},
            )
            return
        except Exception as exc:
            add_check(
                "lulu_preferences",
                "fail",
                f"Failed to parse active LuLu profile preferences plist ({type(exc).__name__})",
                {"hasActiveProfile": True, "activeProfileState": "parse_error"},
            )
            return
        if not isinstance(prof_prefs, dict):
            add_check(
                "lulu_preferences",
                "fail",
                "Active LuLu profile preferences plist root is not a dictionary",
                {"hasActiveProfile": True, "activeProfileState": "parse_error"},
            )
            return
        active_profile_state = "loaded"
        # LuLu Preferences.m loads active profile preferences directly without inheriting root keys.
        target = prof_prefs

    disabled_raw = target.get("disabled")
    passive_mode_raw = target.get("passiveMode")
    passive_action_raw = target.get("passiveModeAction")
    passive_rules_raw = target.get("passiveModeRules")
    allow_localhost_explicit = "allowLocalHost" in target
    allow_localhost_raw = target.get("allowLocalHost")
    use_allow_list_raw = target.get("useAllowList")

    disabled = objc_bool_truthy(disabled_raw)
    passive_mode = strict_bool(passive_mode_raw)
    passive_action = strict_int(passive_action_raw)
    passive_rules = strict_int(passive_rules_raw)
    allow_localhost = strict_bool(allow_localhost_raw) if allow_localhost_explicit else True
    use_allow_list = objc_bool_truthy(use_allow_list_raw) if use_allow_list_raw is not None else False

    # Strictly typed sanitized details only (never emit raw currentProfile string or paths).
    details = {
        "hasActiveProfile": has_active_profile,
        "activeProfileState": active_profile_state,
        "disabled": disabled,
        "passiveMode": passive_mode,
        "passiveModeAction": passive_action,
        "passiveModeRules": passive_rules,
        "allowLocalHost": allow_localhost,
        "allowLocalHostExplicit": allow_localhost_explicit,
        "useAllowList": use_allow_list,
    }

    issues = []
    if disabled is True:
        issues.append("LuLu firewall is disabled")
    if passive_mode is not True:
        issues.append("passiveMode must be true")
    if passive_action != 0:
        issues.append("passiveModeAction must be 0")
    if passive_rules != 0:
        issues.append("passiveModeRules must be 0")
    if allow_localhost_raw is not False:
        issues.append("allowLocalHost must be explicitly false (LuLu defaults unset to true)")
    if use_allow_list is True:
        issues.append("global_allowlist_enabled (useAllowList=true evaluates before per-process rules)")

    if not issues:
        add_check(
            "lulu_preferences",
            "pass",
            "LuLu active passive mode verified (disabled=false, passiveMode=true, action=0, rules=0, allowLocalHost=false, useAllowList=false)",
            details,
        )
    else:
        add_check(
            "lulu_preferences",
            "fail",
            "LuLu passive mode misconfigured: " + "; ".join(issues),
            details,
        )


def decode_ns_keyed_archive(archive):
    objects = archive.get("$objects")
    top = archive.get("$top")
    if not isinstance(objects, list) or not isinstance(top, dict):
        raise ValueError("Invalid NSKeyedArchiver structure")

    memo = {}

    def resolve(node, stack):
        uid_idx = None
        if isinstance(node, plistlib.UID):
            uid_idx = node.data
        elif isinstance(node, dict) and len(node) == 1 and isinstance(node.get("CF$UID"), int):
            uid_idx = node["CF$UID"]
        if uid_idx is not None:
            if uid_idx in memo:
                return memo[uid_idx]
            if uid_idx in stack or uid_idx < 0 or uid_idx >= len(objects):
                return None
            stack.add(uid_idx)
            val = resolve(objects[uid_idx], stack)
            stack.remove(uid_idx)
            memo[uid_idx] = val
            return val
        if node == "$null":
            return None
        if isinstance(node, list):
            return [resolve(item, stack) for item in node]
        if isinstance(node, dict):
            if "NS.keys" in node and "NS.objects" in node:
                keys = resolve(node["NS.keys"], stack) or []
                vals = resolve(node["NS.objects"], stack) or []
                out = {}
                for k, v in zip(keys, vals):
                    if isinstance(k, str):
                        out[k] = v
                return out
            if "NS.objects" in node and len(node) <= 3:
                return resolve(node["NS.objects"], stack)
            if "NS.string" in node and len(node) <= 2:
                return node["NS.string"]
            out = {}
            for k, v in node.items():
                if k == "$class":
                    cls_obj = resolve(v, stack)
                    if isinstance(cls_obj, dict) and isinstance(cls_obj.get("$classname"), str):
                        out["__class__"] = cls_obj["$classname"]
                    continue
                out[k] = resolve(v, stack)
            return out
        return node

    root_uid = top.get("root")
    if root_uid is None and top:
        root_uid = next(iter(top.values()))
    return resolve(root_uid, set())


def normalize_action(raw_action):
    if raw_action in (1, "1", "allow", "ALLOW", True):
        return "allow"
    if raw_action in (0, "0", "block", "BLOCK", False):
        return "block"
    return None


def collect_authority_strings(node, cs_info):
    auths = []
    for candidate in (
        node.get("signatureAuthorities"),
        cs_info.get("signatureAuthorities"),
        cs_info.get("authorities"),
    ):
        if isinstance(candidate, str):
            auths.append(candidate)
        elif isinstance(candidate, list):
            auths.extend(s for s in candidate if isinstance(s, str))
    return auths


def extract_rules_from_decoded_archive(decoded):
    """Extract normalized active LuLu Rule dicts strictly from top-level {outerBucket: {rules: [...]}} buckets."""
    extracted = []
    if not isinstance(decoded, dict):
        return extracted

    for outer_bucket, bucket_val in decoded.items():
        if outer_bucket == "__class__" or not isinstance(outer_bucket, str):
            continue

        if isinstance(bucket_val, dict) and isinstance(bucket_val.get("rules"), list):
            bucket_items = bucket_val["rules"]
        elif isinstance(bucket_val, list):
            bucket_items = bucket_val
        else:
            continue

        for node in bucket_items:
            if not isinstance(node, dict) or "action" not in node:
                continue
            if objc_bool_truthy(node.get("disabled")) or objc_bool_truthy(node.get("isDisabled")):
                continue
            action = normalize_action(node.get("action"))
            if action is None:
                continue

            cs_info = node.get("csInfo") if isinstance(node.get("csInfo"), dict) else {}
            rule_key = node.get("key") if isinstance(node.get("key"), str) else ""
            path_val = node.get("path") if isinstance(node.get("path"), str) else ""
            sig_id = (
                node.get("signatureIdentifier")
                or cs_info.get("signatureIdentifier")
                or cs_info.get("signingID")
                or cs_info.get("identifier")
                or ""
            )
            if not isinstance(sig_id, str):
                sig_id = ""
            authorities = collect_authority_strings(node, cs_info)
            addr = str(node.get("endpointAddr") or "*").strip() or "*"
            port = str(node.get("endpointPort") or "*").strip() or "*"
            scope = str(node.get("scope") or "").strip().lower()

            is_global = (
                outer_bucket in GLOBAL_RULE_KEYS
                or rule_key == "*"
                or path_val == "*"
                or objc_bool_truthy(node.get("isGlobal"))
                or scope == "global"
            )
            is_dir = outer_bucket.endswith("/*") or path_val.endswith("/*")

            extracted.append({
                "outerBucket": outer_bucket,
                "key": rule_key,
                "path": path_val,
                "signatureIdentifier": sig_id,
                "authorities": authorities,
                "endpointAddr": addr,
                "endpointPort": port,
                "action": action,
                "isDirectory": is_dir,
                "isGlobal": is_global,
            })

    return extracted


def rule_matches_anthropic_identity(rule, ident):
    """Credit a signing identity ONLY when the Rule resides in the matching native outer bucket <signingId>:<authority>."""
    if rule["isGlobal"] or rule["isDirectory"]:
        return False

    outer = rule["outerBucket"]
    if not outer or ":" not in outer:
        return False
    prefix, authority = outer.split(":", 1)
    if prefix != ident:
        return False

    has_team_in_auths = any(ANTHROPIC_TEAM_ID in a for a in rule["authorities"])
    return (ANTHROPIC_TEAM_ID in authority) or has_team_in_auths


def directory_prefix_overlaps_protected_claude(dir_pattern, claude_code_prefixes):
    """Return True if a wildcard directory rule (ending with /*) is a parent or subdirectory of protected Claude paths."""
    if not dir_pattern.endswith("/*"):
        return False
    prefix = dir_pattern[:-1]  # keep trailing slash, e.g. /Applications/Claude.app/ or /
    if not prefix.endswith("/"):
        return False

    app_target = CLAUDE_APP_DIR_PREFIX + "/"
    if app_target.startswith(prefix) or prefix.startswith(app_target):
        return True

    if CLAUDE_CODE_DIR_SUFFIX + "/" in prefix:
        return True
    for cc_prefix in claude_code_prefixes:
        if cc_prefix.startswith(prefix) or prefix.startswith(cc_prefix):
            return True
    return False


def check_lulu_rules():
    rules_path = resolved_active_rules_path
    if not os.path.exists(rules_path):
        add_check(
            "lulu_rules",
            "unverified",
            "LuLu rules plist not found; verify the 5 Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI",
            {"exists": False},
        )
        return

    try:
        raw_data = load_plist_only(rules_path)
    except PermissionError:
        add_check(
            "lulu_rules",
            "unverified",
            "LuLu rules plist requires root to read; verify the 5 Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI",
            {"exists": True, "readable": False},
        )
        return
    except Exception as exc:
        add_check(
            "lulu_rules",
            "fail",
            f"Unrecognized or invalid LuLu rules plist ({type(exc).__name__}); active rules require NSKeyedArchiver plist",
            {"exists": True, "readable": True},
        )
        return

    if not (isinstance(raw_data, dict) and raw_data.get("$archiver") == "NSKeyedArchiver"):
        add_check(
            "lulu_rules",
            "fail",
            "Unrecognized LuLu rules format (expected NSKeyedArchiver plist)",
        )
        return

    try:
        decoded = decode_ns_keyed_archive(raw_data)
        rules = extract_rules_from_decoded_archive(decoded)
    except Exception as exc:
        add_check(
            "lulu_rules",
            "fail",
            f"Failed to decode NSKeyedArchiver LuLu rules ({type(exc).__name__})",
        )
        return

    if not rules:
        add_check("lulu_rules", "fail", "No active LuLu Rule entries decoded from rules plist")
        return

    def has_entry(entries, addr, port, action):
        return any(
            e["endpointAddr"] == addr and e["endpointPort"] == port and e["action"] == action
            for e in entries
        )

    issues = []

    # 0. Reject any active global Allow rule (evaluates alongside/above per-process blocks).
    global_allows = [r for r in rules if r["isGlobal"] and r["action"] == "allow"]
    if global_allows:
        issues.append("conflicting active global allow rule present")

    # 1. Three allowed-via-proxy Anthropic signing identities
    for ident in ALLOW_PROXY_IDENTITIES:
        entries = [r for r in rules if rule_matches_anthropic_identity(r, ident)]
        if not has_entry(entries, "127.0.0.1", PORT_STR, "allow"):
            issues.append(f"{ident} missing 127.0.0.1:{PORT_STR} allow rule")
        if not has_entry(entries, "*", "*", "block"):
            issues.append(f"{ident} missing *:* block rule")
        conflicting_allows = [
            e for e in entries
            if e["action"] == "allow" and not (e["endpointAddr"] == "127.0.0.1" and e["endpointPort"] == PORT_STR)
        ]
        if conflicting_allows:
            issues.append(f"{ident} has conflicting allow rule outside 127.0.0.1:{PORT_STR}")

    # 2. Two fully-blocked Anthropic signing identities (ShipIt, chrome_crashpad_handler)
    for ident in BLOCK_ALL_IDENTITIES:
        entries = [r for r in rules if rule_matches_anthropic_identity(r, ident)]
        if not has_entry(entries, "127.0.0.1", PORT_STR, "block"):
            issues.append(f"{ident} missing explicit 127.0.0.1:{PORT_STR} block rule")
        if not has_entry(entries, "*", "*", "block"):
            issues.append(f"{ident} missing *:* block rule")
        if any(e["action"] == "allow" for e in entries):
            issues.append(f"{ident} must not have any allow rule")

    # 3. Two block-only directory fallbacks (MUST end with /* per LuLu Rule.m)
    app_dir_wildcard = CLAUDE_APP_DIR_PREFIX + "/*"
    app_dir_entries = [
        r for r in rules
        if r["outerBucket"] == app_dir_wildcard
        and (r["path"] == app_dir_wildcard or (not r["path"] and r["key"] == app_dir_wildcard))
    ]
    if not has_entry(app_dir_entries, "*", "*", "block"):
        issues.append("/Applications/Claude.app/* missing *:* block fallback (must end with /*)")

    cli_dir_suffix_wildcard = CLAUDE_CODE_DIR_SUFFIX + "/*"
    cli_dir_entries = [
        r for r in rules
        if r["outerBucket"].endswith(cli_dir_suffix_wildcard)
        and (
            r["path"].endswith(cli_dir_suffix_wildcard)
            or (not r["path"] and r["key"].endswith(cli_dir_suffix_wildcard))
        )
    ]
    if not has_entry(cli_dir_entries, "*", "*", "block"):
        issues.append("Claude/claude-code/* missing *:* block fallback (must end with /*)")

    # 4. Reject ANY active directory Allow rule whose prefix overlaps (parent or subdirectory) protected Claude paths.
    claude_code_prefixes = {r["outerBucket"][:-1] for r in cli_dir_entries if r["outerBucket"].endswith("/*")}
    home_cc_prefix = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Claude", "claude-code") + "/"
    claude_code_prefixes.add(home_cc_prefix)

    for r in rules:
        if r["action"] != "allow":
            continue
        for candidate_dir in (r["outerBucket"], r["path"]):
            if candidate_dir and directory_prefix_overlaps_protected_claude(candidate_dir, claude_code_prefixes):
                issues.append("conflicting directory allow rule overlaps protected Claude path")
                break

    if not issues:
        add_check(
            "lulu_rules",
            "pass",
            "All 5 Anthropic PBC (Q6L2SF6YDW) Developer ID rules and 2 block-only directory fallbacks verified with no conflicting allows",
            {"decodedRuleCount": len(rules)},
        )
    else:
        add_check(
            "lulu_rules",
            "fail",
            "LuLu rules policy mismatch: " + "; ".join(issues),
            {"decodedRuleCount": len(rules), "issueCount": len(issues)},
        )


def run_curl(args):
    # -q MUST be the first argument to ignore ~/.curlrc; --noproxy '' prevents NO_PROXY bypass.
    cmd = [
        CURL_CMD,
        "-q",
        "--silent",
        "--show-error",
        "--noproxy",
        "",
        "--proxy",
        EXPECTED_PROXY,
        "--max-time",
        "8",
    ] + args
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        return proc.returncode, proc.stdout
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""


def check_live_probes():
    if OFFLINE:
        add_check("probe_claude_trace", "skip", "Skipped in --offline mode")
        add_check("probe_anthropic_api", "skip", "Skipped in --offline mode")
        add_check("probe_siftscience", "skip", "Skipped in --offline mode")
        return

    # 1. claude.ai/cdn-cgi/trace (strictly validate allowlisted fields; never echo raw output or stderr)
    rc, out = run_curl(["https://claude.ai/cdn-cgi/trace"])
    if rc != 0:
        add_check(
            "probe_claude_trace",
            "fail",
            f"Proxy probe to claude.ai/cdn-cgi/trace failed (curl exit {rc})",
            {"errorCategory": "proxy_probe_failed", "returncode": rc},
        )
    else:
        kv = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip()
        loc = kv.get("loc", "")
        warp = kv.get("warp", "")
        tls = kv.get("tls", "")
        loc_ok = bool(LOC_RE.match(loc))
        warp_val = warp if WARP_RE.match(warp) else "unknown"
        tls_val = tls if TLS_RE.match(tls) else "unknown"
        if loc_ok:
            add_check(
                "probe_claude_trace",
                "pass",
                f"claude.ai trace reachable via dedicated proxy (loc={loc}, warp={warp_val}, tls={tls_val})",
                {"loc": loc, "warp": warp_val, "tls": tls_val, "ipRedacted": True},
            )
        else:
            add_check(
                "probe_claude_trace",
                "fail",
                "claude.ai trace response failed format validation",
                {"errorCategory": "invalid_trace_response"},
            )

    # 2. api.anthropic.com/v1/models (expect HTTP 401 without credentials)
    rc, out = run_curl(["-o", os.devnull, "-w", "%{http_code}", "https://api.anthropic.com/v1/models"])
    code = out.strip()
    if rc == 0 and code == "401":
        add_check(
            "probe_anthropic_api",
            "pass",
            "api.anthropic.com/v1/models returned HTTP 401 via dedicated proxy",
            {"httpCode": 401},
        )
    else:
        safe_code = int(code) if HTTP_CODE_RE.match(code) else None
        add_check(
            "probe_anthropic_api",
            "fail",
            f"api.anthropic.com/v1/models expected HTTP 401 via dedicated proxy (got {safe_code if safe_code is not None else 'non-http'}, curl exit {rc})",
            {"errorCategory": "unexpected_status_or_probe_error", "httpCode": safe_code, "returncode": rc},
        )

    # 3. siftscience.com (expect HTTP 200, 301, or 302)
    rc, out = run_curl(["-o", os.devnull, "-w", "%{http_code}", "https://siftscience.com"])
    code = out.strip()
    if rc == 0 and code in ("200", "301", "302"):
        add_check(
            "probe_siftscience",
            "pass",
            f"siftscience.com returned HTTP {code} via dedicated proxy",
            {"httpCode": int(code)},
        )
    else:
        safe_code = int(code) if HTTP_CODE_RE.match(code) else None
        add_check(
            "probe_siftscience",
            "fail",
            f"siftscience.com expected HTTP 200/301/302 via dedicated proxy (got {safe_code if safe_code is not None else 'non-http'}, curl exit {rc})",
            {"errorCategory": "unexpected_status_or_probe_error", "httpCode": safe_code, "returncode": rc},
        )


check_software()
check_listener()
check_settings()
check_lulu_preferences()
check_lulu_rules()
check_live_probes()

counts = {"pass": 0, "warn": 0, "unverified": 0, "fail": 0, "skip": 0}
for item in checks:
    counts[item["status"]] += 1

if counts["fail"] > 0:
    overall = "fail"
    exit_code = 1
elif counts["unverified"] > 0:
    overall = "unverified"
    exit_code = 3
else:
    overall = "pass"
    exit_code = 0

report = {
    "schemaVersion": 1,
    "port": PORT,
    "offline": OFFLINE,
    "overall": overall,
    "counts": counts,
    "checks": checks,
}

if JSON_OUTPUT:
    print(json.dumps(report, separators=(",", ":")))
else:
    print(f"claude-ip-shield audit (port={PORT}, offline={str(OFFLINE).lower()})")
    for item in checks:
        tag = item["status"].upper().ljust(10)
        print(f"  [{tag}] {item['id']}: {item['summary']}")
    print(
        f"Overall: {overall.upper()} "
        f"(pass={counts['pass']} warn={counts['warn']} unverified={counts['unverified']} "
        f"fail={counts['fail']} skip={counts['skip']})"
    )

sys.exit(exit_code)
PY

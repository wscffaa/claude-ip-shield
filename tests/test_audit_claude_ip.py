import json
import os
import plistlib
import re
import stat
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = REPO_ROOT / "skills" / "claude-ip-shield"
AUDIT_SCRIPT = SKILL_ROOT / "scripts" / "audit_claude_ip.sh"
TEMPLATES_DIR = SKILL_ROOT / "templates"

ANTHROPIC_LEAF_AUTHORITY = "Developer ID Application: Anthropic, PBC (Q6L2SF6YDW)"
ALLOW_PROXY_IDENTITIES = [
    "com.anthropic.claudefordesktop",
    "com.anthropic.claudefordesktop.helper",
    "com.anthropic.claude-code",
]
BLOCK_ALL_IDENTITIES = [
    "ShipIt",
    "chrome_crashpad_handler",
]


def dev_id_key(signing_id: str) -> str:
    return f"{signing_id}:{ANTHROPIC_LEAF_AUTHORITY}"


def make_executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def build_nskeyed_lulu_rules(rule_specs, xml_uids=False):
    """Build a genuine NSKeyedArchiver object graph matching LuLu v4.6.0 {outerBucket: {rules: [Rule, ...]}} persistence."""
    objects = ["$null"]

    def intern(obj):
        idx = len(objects)
        objects.append(obj)
        return {"CF$UID": idx} if xml_uids else plistlib.UID(idx)

    rule_cls_uid = intern({"$classname": "Rule", "$classes": ["Rule", "NSObject"]})
    dict_cls_uid = intern({"$classname": "NSMutableDictionary", "$classes": ["NSMutableDictionary", "NSDictionary", "NSObject"]})
    arr_cls_uid = intern({"$classname": "NSMutableArray", "$classes": ["NSMutableArray", "NSArray", "NSObject"]})
    rules_key_uid = intern("rules")

    by_key = {}
    for spec in rule_specs:
        group_key = spec.get("groupKey", spec["key"])
        by_key.setdefault(group_key, []).append(spec)

    top_keys = []
    top_vals = []
    for group_key, entries in by_key.items():
        top_keys.append(intern(group_key))
        rule_uids = []
        for spec in entries:
            key_uid = intern(spec["key"])
            addr_uid = intern(spec.get("endpointAddr", "*"))
            port_uid = intern(spec.get("endpointPort", "*"))
            rule_obj = {
                "$class": rule_cls_uid,
                "key": key_uid,
                "endpointAddr": addr_uid,
                "endpointPort": port_uid,
                "action": 1 if spec["action"] == "allow" else 0,
                "disabled": bool(spec.get("disabled", False)),
            }
            if "path" in spec:
                rule_obj["path"] = intern(spec["path"])
            if "signatureIdentifier" in spec:
                rule_obj["signatureIdentifier"] = intern(spec["signatureIdentifier"])
            if "signatureAuthorities" in spec:
                auth_uids = [intern(a) for a in spec["signatureAuthorities"]]
                rule_obj["signatureAuthorities"] = intern({"$class": arr_cls_uid, "NS.objects": auth_uids})
            rule_uids.append(intern(rule_obj))
        rules_arr_uid = intern({"$class": arr_cls_uid, "NS.objects": rule_uids})
        bucket_dict_uid = intern({"$class": dict_cls_uid, "NS.keys": [rules_key_uid], "NS.objects": [rules_arr_uid]})
        top_vals.append(bucket_dict_uid)

    root_uid = intern({"$class": dict_cls_uid, "NS.keys": top_keys, "NS.objects": top_vals})
    return {
        "$version": 100000,
        "$archiver": "NSKeyedArchiver",
        "$top": {"root": root_uid},
        "$objects": objects,
    }


def default_valid_lulu_rule_specs(home_dir: Path, port: int = 17896):
    port_s = str(port)
    specs = []
    for ident in ALLOW_PROXY_IDENTITIES:
        full_key = dev_id_key(ident)
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "127.0.0.1",
            "endpointPort": port_s,
            "action": "allow",
        })
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "*",
            "endpointPort": "*",
            "action": "block",
        })
    for ident in BLOCK_ALL_IDENTITIES:
        full_key = dev_id_key(ident)
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "127.0.0.1",
            "endpointPort": port_s,
            "action": "block",
        })
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "*",
            "endpointPort": "*",
            "action": "block",
        })
    specs.append({
        "key": "/Applications/Claude.app/*",
        "path": "/Applications/Claude.app/*",
        "endpointAddr": "*",
        "endpointPort": "*",
        "action": "block",
    })
    cc_wildcard = f"{home_dir}/Library/Application Support/Claude/claude-code/*"
    specs.append({
        "key": cc_wildcard,
        "path": cc_wildcard,
        "endpointAddr": "*",
        "endpointPort": "*",
        "action": "block",
    })
    return specs


class AuditFixtureEnv:
    """Isolated temp fixture tree so tests never touch host macOS configs."""

    def __init__(self, tmp_dir: Path, port: int = 17896, netstat_style: str = "macos"):
        self.root = tmp_dir
        self.port = port
        self.apps_dir = tmp_dir / "Applications"
        self.bin_dir = tmp_dir / "bin"
        self.lulu_dir = tmp_dir / "LuLu"
        self.apps_dir.mkdir()
        self.bin_dir.mkdir()
        self.lulu_dir.mkdir()

        for app in ("Clash Party.app", "LuLu.app", "Claude.app"):
            (self.apps_dir / app).mkdir()

        make_executable(self.bin_dir / "claude", "#!/usr/bin/env sh\necho claude-stub\n")
        make_executable(self.bin_dir / "brew", "#!/usr/bin/env sh\necho brew-stub\n")

        self.settings_path = tmp_dir / "settings.json"
        self.write_settings()

        self.lulu_plist_path = self.lulu_dir / "preferences.plist"
        self.write_lulu_plist()

        self.lulu_rules_path = self.lulu_dir / "rules.plist"
        self.write_lulu_rules(default_valid_lulu_rule_specs(self.root, self.port))

        self.netstat_stub = self.bin_dir / "netstat-stub"
        self.set_listener_state(listening=True, style=netstat_style)

        self.curl_stub = self.bin_dir / "curl-stub"
        self.set_curl_ok()

    def write_settings(self, extra_env=None, override_env=None):
        env_obj = {
            "HTTP_PROXY": f"http://127.0.0.1:{self.port}",
            "HTTPS_PROXY": f"http://127.0.0.1:{self.port}",
            "http_proxy": f"http://127.0.0.1:{self.port}",
            "https_proxy": f"http://127.0.0.1:{self.port}",
            "NO_PROXY": "localhost,127.0.0.1,::1",
            "no_proxy": "localhost,127.0.0.1,::1",
        }
        if extra_env:
            env_obj.update(extra_env)
        if override_env is not None:
            env_obj = override_env
        self.settings_path.write_text(json.dumps({"env": env_obj}), encoding="utf-8")

    def write_lulu_plist(
        self,
        disabled=False,
        passive_mode=True,
        passive_action=0,
        passive_rules=0,
        allow_localhost=False,
        include_allow_localhost=True,
        use_allow_list=False,
        allow_list_path=None,
        current_profile=None,
        path=None,
    ):
        payload = {
            "disabled": disabled,
            "passiveMode": passive_mode,
            "passiveModeAction": passive_action,
            "passiveModeRules": passive_rules,
            "useAllowList": use_allow_list,
        }
        if include_allow_localhost:
            payload["allowLocalHost"] = allow_localhost
        if allow_list_path is not None:
            payload["allowList"] = allow_list_path
        if current_profile is not None:
            payload["currentProfile"] = current_profile
        target = path or self.lulu_plist_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            plistlib.dump(payload, fh, fmt=plistlib.FMT_XML)

    def write_lulu_rules(self, rule_specs, fmt=plistlib.FMT_BINARY, path=None):
        archive = build_nskeyed_lulu_rules(rule_specs, xml_uids=(fmt == plistlib.FMT_XML))
        target = path or self.lulu_rules_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            plistlib.dump(archive, fh, fmt=fmt)

    def set_listener_state(self, listening: bool, style: str = "macos"):
        if not listening:
            body = "#!/usr/bin/env sh\nprintf 'tcp4 0 0 127.0.0.1.8080 *.* LISTEN\\n'\n"
        elif style == "linux":
            body = f"#!/usr/bin/env sh\nprintf 'tcp 0 0 127.0.0.1:{self.port} 0.0.0.0:* LISTEN\\n'\n"
        else:
            body = f"#!/usr/bin/env sh\nprintf 'tcp4 0 0 127.0.0.1.{self.port} *.* LISTEN\\n'\n"
        make_executable(self.netstat_stub, body)

    def set_curl_ok(self):
        script = f"""#!/usr/bin/env python3
import sys

argv = sys.argv[1:]
if not argv or argv[0] != "-q":
    sys.stderr.write("missing -q as first arg\\n")
    sys.exit(91)
if "--noproxy" not in argv or argv[argv.index("--noproxy") + 1] != "":
    sys.stderr.write("missing --noproxy ''\\n")
    sys.exit(92)
if "--proxy" not in argv or argv[argv.index("--proxy") + 1] != "http://127.0.0.1:{self.port}":
    sys.stderr.write("missing expected --proxy\\n")
    sys.exit(93)

url = argv[-1]
if "claude.ai/cdn-cgi/trace" in url:
    sys.stdout.write("fl=123f45\\nh=claude.ai\\nip=198.51.100.42\\nloc=US\\ntls=TLSv1.3\\nwarp=off\\n")
elif "api.anthropic.com/v1/models" in url:
    sys.stdout.write("401")
elif "siftscience.com" in url:
    sys.stdout.write("301")
else:
    sys.exit(22)
"""
        make_executable(self.curl_stub, script)

    def env(self, extra_env=None):
        merged = os.environ.copy()
        merged["PATH"] = f"{self.bin_dir}:{merged.get('PATH', '')}"
        merged["AUDIT_APPS_DIR"] = str(self.apps_dir)
        merged["AUDIT_NETSTAT_CMD"] = str(self.netstat_stub)
        merged["AUDIT_CURL_CMD"] = str(self.curl_stub)
        if extra_env:
            merged.update(extra_env)
        return merged

    def run_audit(self, *extra_args, pass_lulu_rules=True, lulu_plist_override=None, lulu_rules_override=None, extra_env=None):
        cmd = [
            str(AUDIT_SCRIPT),
            "--port",
            str(self.port),
            "--settings",
            str(self.settings_path),
            "--lulu-plist",
            str(lulu_plist_override or self.lulu_plist_path),
        ]
        if pass_lulu_rules:
            cmd.extend(["--lulu-rules", str(lulu_rules_override or self.lulu_rules_path)])
        cmd.extend(extra_args)
        return subprocess.run(cmd, env=self.env(extra_env), capture_output=True, text=True, check=False)


class TestAuditClaudeIp(unittest.TestCase):
    def test_no_tracked_python_bytecode(self):
        if (REPO_ROOT / ".git").exists():
            proc = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "ls-files"],
                capture_output=True,
                text=True,
                check=True,
            )
            tracked = proc.stdout.splitlines()
            bytecode = [p for p in tracked if "__pycache__" in p or p.endswith((".pyc", ".pyo", ".pyd"))]
            self.assertEqual(bytecode, [], f"Tracked Python bytecode found: {bytecode}")
        else:
            bytecode = [
                str(p.relative_to(REPO_ROOT))
                for p in REPO_ROOT.rglob("*")
                if p.name == "__pycache__" or p.suffix in (".pyc", ".pyo", ".pyd")
            ]
            self.assertEqual(bytecode, [], f"Python bytecode found in exported tree: {bytecode}")

    def test_happy_path_offline_and_online_with_curl_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            curl_home = Path(tmp) / "curlhome"
            curl_home.mkdir()
            (curl_home / ".curlrc").write_text("header = \"X-Leak: bad\"\n", encoding="utf-8")

            res_off = fx.run_audit("--offline", "--json")
            self.assertEqual(res_off.returncode, 0, res_off.stderr + res_off.stdout)
            data_off = json.loads(res_off.stdout)
            self.assertEqual(data_off["schemaVersion"], 1)
            self.assertEqual(data_off["overall"], "pass")
            self.assertTrue(data_off["offline"])
            self.assertEqual(data_off["counts"]["fail"], 0)
            self.assertEqual(data_off["counts"]["unverified"], 0)
            self.assertEqual(data_off["counts"]["skip"], 3)

            res_on = fx.run_audit(
                "--json",
                extra_env={"NO_PROXY": "*", "no_proxy": "*", "CURL_HOME": str(curl_home)},
            )
            self.assertEqual(res_on.returncode, 0, res_on.stderr + res_on.stdout)
            data_on = json.loads(res_on.stdout)
            self.assertEqual(data_on["overall"], "pass")
            self.assertEqual(data_on["counts"]["fail"], 0)
            self.assertEqual(data_on["counts"]["skip"], 0)
            self.assertNotIn("198.51.100.42", res_on.stdout)

            make_executable(fx.curl_stub, "#!/usr/bin/env sh\nexit 7\n")
            res_down = fx.run_audit("--json")
            self.assertEqual(res_down.returncode, 1)
            self.assertEqual(json.loads(res_down.stdout)["overall"], "fail")

    def test_secret_profile_and_diagnostic_sanitization(self):
        secret_api = "sk-ant-test-DO-NOT-LEAK-99887766"
        secret_proxy_pass = "TOPSECRET_PROXY_PASS_774411"
        secret_host = "corp-secret-host.internal"
        secret_stderr = "CURL_STDERR_SECRET_TOKEN_XYZ"
        secret_trace = "TRACE_BODY_SECRET_TOKEN_ABC"
        secret_profile = "SECRET_PROFILE_MARKER_999"

        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            fx.write_settings(
                extra_env={
                    "ANTHROPIC_API_KEY": secret_api,
                    "HTTPS_PROXY": f"http://user:{secret_proxy_pass}@127.0.0.1:{fx.port}",
                    "NO_PROXY": f"localhost,127.0.0.1,::1,{secret_host}",
                }
            )
            make_executable(
                fx.curl_stub,
                f"#!/usr/bin/env sh\n"
                f"printf '%s\\n' '{secret_stderr}' >&2\n"
                f"printf 'loc={secret_trace}\\n'\n"
                f"exit 0\n",
            )

            for extra in ((), ("--json",)):
                res = fx.run_audit(*extra)
                self.assertEqual(res.returncode, 1)
                combined = res.stdout + res.stderr
                for forbidden in (secret_api, secret_proxy_pass, secret_host, secret_stderr, secret_trace):
                    self.assertNotIn(forbidden, combined)

            # N1: currentProfile marker must NEVER leak across (a) loaded, (b) missing, (c) corrupted profile prefs
            fx.write_settings()
            fx.set_curl_ok()

            # (a) Loaded active profile
            fx.write_lulu_plist(current_profile=secret_profile)
            prof_dir = fx.lulu_dir / secret_profile
            fx.write_lulu_plist(path=prof_dir / "preferences.plist")
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port), path=prof_dir / "rules.plist")
            for extra in (("--offline",), ("--offline", "--json")):
                res = fx.run_audit(*extra, pass_lulu_rules=False)
                self.assertEqual(res.returncode, 0, res.stdout)
                self.assertNotIn(secret_profile, res.stdout + res.stderr)

            # (b) Missing active profile preferences.plist -> unverified (exit 3), zero leak
            (prof_dir / "preferences.plist").unlink()
            for extra in (("--offline",), ("--offline", "--json")):
                res = fx.run_audit(*extra, pass_lulu_rules=False)
                self.assertEqual(res.returncode, 3, res.stdout)
                self.assertNotIn(secret_profile, res.stdout + res.stderr)

            # (c) Corrupted active profile preferences.plist -> fail (exit 1), zero leak
            (prof_dir / "preferences.plist").write_text("not a plist", encoding="utf-8")
            for extra in (("--offline",), ("--offline", "--json")):
                res = fx.run_audit(*extra, pass_lulu_rules=False)
                self.assertEqual(res.returncode, 1, res.stdout)
                self.assertNotIn(secret_profile, res.stdout + res.stderr)

    def test_no_proxy_bypasses_whitespace_and_port_qualified_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # Wildcard bypass must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1,::1,*"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Anthropic domain bypass (including port-qualified) must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1,::1,.anthropic.com"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1,::1,anthropic.com:443"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Missing IPv6 ::1 must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # B4-Nit: Port-qualified loopback ONLY must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost:1,127.0.0.1:1,[::1]:1"})
            res_ported = fx.run_audit("--offline", "--json")
            self.assertEqual(res_ported.returncode, 1)
            self.assertIn("missing unported IPv4/IPv6 loopback", res_ported.stdout)

            # Space-separated unported loopback must PASS
            fx.write_settings(extra_env={"NO_PROXY": "localhost 127.0.0.1 ::1", "no_proxy": "localhost 127.0.0.1 [::1]"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 0)

    def test_settings_missing_malformed_and_invalid_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            fx.settings_path.write_bytes(b"\xff\xfe\x00\x01")
            res_utf8 = fx.run_audit("--offline", "--json")
            self.assertEqual(res_utf8.returncode, 1)
            self.assertNotIn("Traceback", res_utf8.stderr + res_utf8.stdout)
            self.assertEqual(json.loads(res_utf8.stdout)["overall"], "fail")

            fx.settings_path.write_text("{bad json", encoding="utf-8")
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            fx.settings_path.unlink()
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

    def test_linux_netstat_format_and_listener_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp), netstat_style="linux")
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 0)

            fx.set_listener_state(listening=False)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

    def test_lulu_native_devid_conflicts_global_allowlist_and_static_json_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. XML NSKeyedArchiver with authentic Developer ID keys -> PASS
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port), fmt=plistlib.FMT_XML)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 0)

            # 2. Static reference JSON passed to --lulu-rules or --lulu-plist -> MUST FAIL (B6)
            ref_json = TEMPLATES_DIR / "lulu-rules.template.json"
            self.assertEqual(fx.run_audit("--offline", "--json", lulu_rules_override=ref_json).returncode, 1)
            self.assertEqual(fx.run_audit("--offline", "--json", lulu_plist_override=ref_json).returncode, 1)

            # 3. Bare unverified signing IDs (without Q6L2SF6YDW authority) -> MUST FAIL (B6)
            bare_specs = [
                {"key": ident, "endpointAddr": "127.0.0.1", "endpointPort": str(fx.port), "action": "allow"}
                for ident in ALLOW_PROXY_IDENTITIES
            ]
            fx.write_lulu_rules(bare_specs)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 4. Decoy string-only XML and binary plists -> MUST FAIL
            decoy = {"notes": [dev_id_key(i) for i in ALLOW_PROXY_IDENTITIES + BLOCK_ALL_IDENTITIES]}
            for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
                with open(fx.lulu_rules_path, "wb") as fh:
                    plistlib.dump(decoy, fh, fmt=fmt)
                self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Restore valid native rules
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port))

            # 5. B8 vector 1: Extra external endpoint Allow on protected identity -> MUST FAIL
            extra_external_allow = default_valid_lulu_rule_specs(fx.root, fx.port) + [{
                "key": dev_id_key("com.anthropic.claude-code"),
                "signatureIdentifier": "com.anthropic.claude-code",
                "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                "endpointAddr": "api.example.com",
                "endpointPort": "443",
                "action": "allow",
            }]
            fx.write_lulu_rules(extra_external_allow)
            res_ext = fx.run_audit("--offline", "--json")
            self.assertEqual(res_ext.returncode, 1)
            self.assertIn("conflicting allow rule outside", res_ext.stdout)

            # 6. B8 vector 2: Native global bucket "*" (NO synthetic isGlobal key!) -> MUST FAIL
            global_allow = default_valid_lulu_rule_specs(fx.root, fx.port) + [{
                "groupKey": "*",
                "key": "*",
                "path": "*",
                "endpointAddr": "api.example.com",
                "endpointPort": "443",
                "action": "allow",
            }]
            fx.write_lulu_rules(global_allow)
            res_glob = fx.run_audit("--offline", "--json")
            self.assertEqual(res_glob.returncode, 1)
            self.assertIn("conflicting active global allow", res_glob.stdout)

            # 6b. B8 vector 2b: Subdirectory Allow inside /Applications/Claude.app/Contents/Frameworks/* -> MUST FAIL
            subdir_allow = default_valid_lulu_rule_specs(fx.root, fx.port) + [{
                "groupKey": "/Applications/Claude.app/Contents/Frameworks/*",
                "key": "/Applications/Claude.app/Contents/Frameworks/*",
                "path": "/Applications/Claude.app/Contents/Frameworks/*",
                "endpointAddr": "api.example.com",
                "endpointPort": "443",
                "action": "allow",
            }]
            fx.write_lulu_rules(subdir_allow)
            res_sub = fx.run_audit("--offline", "--json")
            self.assertEqual(res_sub.returncode, 1)
            self.assertIn("conflicting directory allow", res_sub.stdout)

            # 6c. B6: Claude Code rules placed under an unrelated outer bucket -> MUST FAIL
            misplaced_bucket = [
                {**s, "groupKey": "com.example.unrelated:Developer ID Application: Example"}
                if s["key"] == dev_id_key("com.anthropic.claude-code")
                else s
                for s in default_valid_lulu_rule_specs(fx.root, fx.port)
            ]
            fx.write_lulu_rules(misplaced_bucket)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 6d. B6: Directory fallback missing trailing /* -> MUST FAIL
            no_wildcard_dir = [
                {**s, "groupKey": "/Applications/Claude.app", "key": "/Applications/Claude.app", "path": "/Applications/Claude.app"}
                if s["key"] == "/Applications/Claude.app/*"
                else s
                for s in default_valid_lulu_rule_specs(fx.root, fx.port)
            ]
            fx.write_lulu_rules(no_wildcard_dir)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Restore valid rules
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port))

            # 7. B8 vector 3: useAllowList=True in LuLu preferences -> MUST FAIL
            fx.write_lulu_plist(use_allow_list=True, allow_list_path=str(fx.lulu_dir / "allowlist.txt"))
            res_al = fx.run_audit("--offline", "--json")
            self.assertEqual(res_al.returncode, 1)
            self.assertIn("global_allowlist_enabled", res_al.stdout)

            # 8. Disabled LuLu (bool True AND Objective-C non-zero int 2) / allowLocalHost=True / unset -> FAIL
            fx.write_lulu_plist(disabled=True)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_lulu_plist(disabled=2)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_lulu_plist(allow_localhost=True)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_lulu_plist(include_allow_localhost=False)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 8b. B6: Active profile preferences.plist omits passiveMode while root has passiveMode=True -> MUST FAIL
            fx.write_lulu_plist(current_profile="minimal")
            prof_minimal_dir = fx.lulu_dir / "minimal"
            prof_minimal_dir.mkdir(parents=True, exist_ok=True)
            with open(prof_minimal_dir / "preferences.plist", "wb") as fh:
                plistlib.dump({"useAllowList": False}, fh, fmt=plistlib.FMT_XML)
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port), path=prof_minimal_dir / "rules.plist")
            self.assertEqual(fx.run_audit("--offline", "--json", pass_lulu_rules=False).returncode, 1)

            # Restore clean default prefs
            fx.write_lulu_plist()

            # 9. Directory fallback with 127.0.0.1:17896 allow -> MUST FAIL
            bad_dir_specs = default_valid_lulu_rule_specs(fx.root, fx.port) + [
                {"key": "/Applications/Claude.app/*", "endpointAddr": "127.0.0.1", "endpointPort": str(fx.port), "action": "allow", "isDirectory": True}
            ]
            fx.write_lulu_rules(bad_dir_specs)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 10. Missing / unreadable rules file -> overall == "unverified" (exit 3)
            fx.lulu_rules_path.unlink()
            res_missing = fx.run_audit("--offline", "--json")
            self.assertEqual(res_missing.returncode, 3, res_missing.stdout)
            self.assertEqual(json.loads(res_missing.stdout)["overall"], "unverified")

            if hasattr(os, "geteuid") and os.geteuid() != 0:
                fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port))
                fx.lulu_rules_path.chmod(0)
                try:
                    res_unreadable = fx.run_audit("--offline", "--json")
                    self.assertEqual(res_unreadable.returncode, 3, res_unreadable.stdout)
                    self.assertEqual(json.loads(res_unreadable.stdout)["overall"], "unverified")
                finally:
                    fx.lulu_rules_path.chmod(0o600)

    def test_invalid_cli_arguments_exit_2(self):
        for bad_args in (
            ["--port", "abc"],
            ["--port", "08"],
            ["--port", "0017896"],
            ["--port", "0"],
            ["--port", "99999"],
            ["--port", "999999999999999999999"],
            ["--unknown-flag"],
            ["--port"],
        ):
            res = subprocess.run([str(AUDIT_SCRIPT), *bad_args], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 2, f"Expected exit 2 for {bad_args}, got {res.returncode}: {res.stderr}")

    def test_templates_clash_party_deepmerge_js_validation_and_lulu_spec(self):
        # 1. YAML template: +key prepend deepMerge, empty-fallback: REJECT, multiline no-DIRECT
        yaml_text = (TEMPLATES_DIR / "clash-party-override.yaml").read_text(encoding="utf-8")
        self.assertIn("+listeners:", yaml_text)
        self.assertIn("+proxy-groups:", yaml_text)
        self.assertIn("+rules:", yaml_text)
        self.assertIn("empty-fallback: REJECT", yaml_text)
        self.assertNotIn("prepend-rules:", yaml_text)
        self.assertIsNone(
            re.search(r"^\s*-\s*DIRECT\s*$", yaml_text, re.MULTILINE),
            "Fail-closed YAML template must never include DIRECT",
        )

        sections = {}
        current_key = None
        for raw_line in yaml_text.splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if not raw_line.startswith(" ") and stripped.endswith(":"):
                current_key = stripped[:-1]
                sections[current_key] = []
            elif current_key == "+rules" and stripped.startswith("- "):
                sections[current_key].append(stripped[2:].strip())

        merged_rules = sections["+rules"] + ["MATCH,DefaultProxy"]
        self.assertEqual(merged_rules[0], "AND,((PROCESS-NAME,Claude),(NETWORK,UDP),(DST-PORT,443)),REJECT")
        self.assertEqual(merged_rules[-1], "MATCH,DefaultProxy")

        # 2. JS Override: placeholders, empty proxies without providers, with providers, unknown node, lockdown, idempotency
        js_path = TEMPLATES_DIR / "clash-party-override.js"
        syntax = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, check=False)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        node_script = f"""
const assert = require('assert');
const {{ main, CLAUDE_PORT }} = require({json.dumps(str(js_path))});

const sample = {{
  proxies: [{{ name: 'NodeA' }}, {{ name: 'NodeB' }}],
  listeners: [{{ name: 'other', type: 'mixed', port: 7890 }}],
  'proxy-groups': [{{ name: 'Proxy', type: 'select', proxies: ['NodeA'] }}],
  rules: ['MATCH,Proxy'],
}};

// Unreplaced placeholders MUST throw
assert.throws(() => main(sample), /unreplaced placeholder/i);

// Missing or empty static config.proxies MUST throw even when proxy-providers is present (P2-1-Nit)
assert.throws(
  () => main({{ rules: [] }}, {{ group: 'Claude-Shield', proxies: ['NodeA'] }}),
  /static config\\.proxies is missing or empty/i
);
assert.throws(
  () => main({{ proxies: [], rules: [] }}, {{ group: 'Claude-Shield', proxies: ['NodeA'] }}),
  /static config\\.proxies is missing or empty/i
);
assert.throws(
  () => main(
    {{ proxies: [], 'proxy-providers': {{ sub: {{ type: 'http' }} }}, rules: [] }},
    {{ group: 'Claude-Shield', proxies: ['UnknownProviderNode'] }}
  ),
  /static config\\.proxies is missing or empty/i
);

// Unknown proxy node MUST throw when config.proxies is populated
assert.throws(
  () => main(sample, {{ group: 'Claude-Shield', proxies: ['NonExistentNode'] }}),
  /not found in config\\.proxies/i
);

// Explicit lockdown mode (empty array) works even without proxies
const locked = main({{ rules: [] }}, {{ group: 'Claude-Shield', proxies: [] }});
assert.deepStrictEqual(locked['proxy-groups'][0].proxies, ['REJECT']);
assert.strictEqual(locked['proxy-groups'][0]['empty-fallback'], 'REJECT');

// Valid config is idempotent
const once = main(sample, {{ group: 'Claude-Shield', proxies: ['NodeA', 'DIRECT', 'NodeB', 'NodeA'] }});
const twice = main(once, {{ group: 'Claude-Shield', proxies: ['NodeA', 'DIRECT', 'NodeB', 'NodeA'] }});
assert.deepStrictEqual(twice, once);
assert.strictEqual(twice.listeners.find(l => l.name === 'claude-only').port, CLAUDE_PORT);
assert.deepStrictEqual(twice['proxy-groups'].find(g => g.name === 'Claude-Shield').proxies, ['NodeA', 'NodeB', 'REJECT']);
"""
        run_js = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
        self.assertEqual(run_js.returncode, 0, run_js.stderr)

        # 3. lulu-rules.template.json
        lulu_tpl = json.loads((TEMPLATES_DIR / "lulu-rules.template.json").read_text(encoding="utf-8"))
        self.assertEqual(lulu_tpl["purpose"], "reference-rule-spec-and-audit-baseline")
        self.assertIs(lulu_tpl["preferences"]["allowLocalHost"], False)
        rules_by_key = {entry["key"]: entry["entries"] for entry in lulu_tpl["rules"]}
        for ident in ALLOW_PROXY_IDENTITIES + BLOCK_ALL_IDENTITIES:
            self.assertIn(ident, rules_by_key)
        for dir_key in ("/Applications/Claude.app/*", "<HOME>/Library/Application Support/Claude/claude-code/*"):
            self.assertTrue(all(e["action"] == "block" for e in rules_by_key[dir_key]))

    def test_no_untested_client_recommendations_in_skill_and_docs(self):
        forbidden_client = re.compile("clash" + r"[\s_-]*" + "verge", re.IGNORECASE)
        stale_name = re.compile("claude-" + "egress-shield|audit_claude_" + r"egress\.sh")
        public_paths = list(SKILL_ROOT.rglob("*")) + [
            REPO_ROOT / "README.md",
            REPO_ROOT / "README.zh.md",
        ]
        for path in public_paths:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertIsNone(
                forbidden_client.search(text),
                f"Unexpected untested client reference in {path.relative_to(REPO_ROOT)}",
            )
            self.assertIsNone(
                stale_name.search(text),
                f"Stale pre-rebrand identifier in public file {path.relative_to(REPO_ROOT)}",
            )

    def test_social_preview_png_dimensions(self):
        png_path = REPO_ROOT / ".github" / "social-preview.png"
        self.assertTrue(png_path.is_file(), "Missing .github/social-preview.png")
        header = png_path.read_bytes()[:24]
        self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n", "Not a valid PNG signature")
        width, height = struct.unpack(">II", header[16:24])
        self.assertEqual((width, height), (1280, 640), f"Expected 1280x640, got {width}x{height}")

    def test_flagship_visual_assets_present_and_non_empty(self):
        assets_dir = REPO_ROOT / ".github" / "assets"
        for name in (
            "hero-dark.svg",
            "hero-light.svg",
            "architecture-dark.svg",
            "architecture-light.svg",
            "audit-demo.gif",
        ):
            asset = assets_dir / name
            self.assertTrue(asset.is_file(), f"Missing visual asset: .github/assets/{name}")
            self.assertGreater(asset.stat().st_size, 0, f"Empty visual asset: .github/assets/{name}")
        gif_header = (assets_dir / "audit-demo.gif").read_bytes()[:6]
        self.assertIn(gif_header, (b"GIF87a", b"GIF89a"), "audit-demo.gif missing valid GIF header")


if __name__ == "__main__":
    unittest.main()

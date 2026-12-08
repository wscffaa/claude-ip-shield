<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg" />
    <img alt="claude-ip-shield — macOS Only 4-Layer Fail-Closed IP Shield" src=".github/assets/hero-dark.svg" width="780" />
  </picture>

  <p><strong>仅支持 macOS（macOS Only）</strong>的 Claude Desktop 与 Claude Code CLI 四层 fail-closed 防 IP 泄露护盾。</p>

  <p>
    <a href="https://github.com/wscffaa/claude-ip-shield/actions/workflows/test-skill.yml"><img alt="CI" src="https://github.com/wscffaa/claude-ip-shield/actions/workflows/test-skill.yml/badge.svg" /></a>
    <a href="https://github.com/wscffaa/claude-ip-shield/releases"><img alt="Release" src="https://img.shields.io/github/v/release/wscffaa/claude-ip-shield?style=flat-square&color=10B981&label=release" /></a>
    <img alt="Platform: macOS Only" src="https://img.shields.io/badge/platform-macOS%20Only-111827?style=flat-square&logo=apple&logoColor=white" />
    <img alt="Stack: Clash Party + LuLu v4.6+" src="https://img.shields.io/badge/stack-Clash%20Party%20%2B%20LuLu%20v4.6%2B-0EA5E9?style=flat-square" />
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-38BDF8?style=flat-square" /></a>
  </p>

  <p>
    <a href="#快速开始">快速开始</a> ·
    <a href="#只读审计演示">审计演示</a> ·
    <a href="#四层-fail-closed-防护架构">四层架构</a> ·
    <a href="#同类工具对比">工具对比</a> ·
    <a href="#官方软件与校验">官方软件</a> ·
    <a href="#常见问题安全与排错">常见问题</a>
  </p>
</div>

# claude-ip-shield

[English](README.md) | 中文

> [!IMPORTANT]
>
> **仅支持 macOS（macOS Only）· 仅限 Clash Party · Fail-Closed（`REJECT` 兜底，绝不 `DIRECT`）。** 本 Skill 仅基于 **Clash Party** 与 **LuLu 防火墙（v4.6.0+ 被动模式）** 加固 Claude Desktop 与 Claude Code CLI，不包含未经实测的代理客户端或 Proxifier。

## 为什么挂了住宅 IP + TUN 还会漏直连？

- 将 Clash Party 切到 Direct 或 Global 模式时，Claude 流量可能直接走本地宽带出口。
- 上游住宅节点掉线时，若代理组未以 `REJECT` 兜底，流量会静默回退到直连。
- Chromium/Electron 的 QUIC（UDP/443）以及后台辅助程序（`ShipIt`、`chrome_crashpad_handler`）会绕过 Shell 代理变量。
- 开机或唤醒冷启动窗口期，若缺少系统级 Network Extension 逐签名防火墙规则，Claude 可能先于代理规则发起直连。

## 快速开始

### 方式一：跨宿主 Agent Skill（`skills.sh`）

支持 Claude Code、Codex、Antigravity、Cursor 与 OpenCode：

```sh
npx skills add wscffaa/claude-ip-shield
```

### 方式二：Claude Code 原生插件市场

在 Claude Code 中直接安装：

```text
/plugin marketplace add wscffaa/claude-ip-shield
/plugin install ip-shield@claude-ip-shield
```

### 方式三：30 秒只读审计

修改任何宿主配置前先运行内置只读审计脚本（零写入；绝不打印 API Key、代理凭据、`NO_PROXY` 主机名、活动 profile 名称、原始 `curl` stderr 或用户 IP）：

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

## 只读审计演示

<div align="center">
  <img alt="claude-ip-shield read-only terminal audit demo" src=".github/assets/audit-demo.gif" width="820" />
</div>

退出码语义：`0` = 全部核验通过，`1` = 存在失败项，`2` = CLI 参数无效，`3` = 未发现失败但 root 权限的 LuLu 文件处于 `unverified`（请在 LuLu 界面人工核验）。

<details>
<summary>查看脱敏文本输出样例与 <code>--json</code> 格式说明</summary>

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

传入 `--json` 可输出紧凑结构化 JSON（`schemaVersion: 1`，仅含严格脱敏的布尔值、计数与枚举，绝不包含原始代理 URL、凭据或 profile 名称）。

</details>

## 四层 Fail-Closed 防护架构

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg" />
    <img alt="Four-layer fail-closed architecture for claude-ip-shield" src=".github/assets/architecture-dark.svg" width="880" />
  </picture>
</div>

| 层级 | 组件 | 强制 Fail-Closed 契约 |
|---|---|---|
| 第 1 层 | Clash Party（`clash-party-override.js` / `+listeners`、`+proxy-groups`、`+rules` YAML） | 专用 `127.0.0.1:17896`（`udp: false`）直连以 `REJECT` 结尾的 `fallback` 组（`empty-fallback: REJECT`，绝不 `DIRECT`）；阻断 Claude UDP/443（QUIC），路由 Claude 进程、6 个 Anthropic 域名与 STUN 端口（`3478`、`19302`） |
| 第 2 层 | `~/.claude/settings.json` | 将 `HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy` 锁定为 `http://127.0.0.1:17896`，`NO_PROXY`/`no_proxy` 包含不带端口的 IPv4/IPv6 回环（`localhost,127.0.0.1,::1`）且禁止 `*` 与 Anthropic 域名豁免 |
| 第 3 层 | LuLu v4.6.0+ 被动模式 | `disabled=false`、`passiveMode=true`、`passiveModeAction=0`、`passiveModeRules=0`、`allowLocalHost=false`、`useAllowList=false`；3 个签名（`com.anthropic.claudefordesktop`、`com.anthropic.claudefordesktop.helper`、`com.anthropic.claude-code`）仅允许 `127.0.0.1:17896`；`ShipIt`、`chrome_crashpad_handler` 与 2 条目录兜底纯阻断 `*:*` |
| 第 4 层 | 只读审计与浏览器校验 | `audit_claude_ip.sh` 原生解码 `NSKeyedArchiver` plist、执行隔离的 `curl -q --noproxy ''` 探针，并搭配 `https://ip.net.coffee/claude/` 复检 |

## 同类工具对比

| 工具 | 适用范围 | 核心定位 | 能否搭配使用？ |
|---|---|---|---|
| `claude-ip-shield`（本仓库） | 仅 macOS（Desktop + CLI） | 端到端 Agent Skill 与 Claude Code 插件：引导安装、四层 fail-closed 加固、只读审计与回滚 | 核心护盾 |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + 基础 Windows | 本地只读体检仪与离线 HTML 报告（27 项关联域名与 IP 检查、WebRTC、LuLu 核验） | 强烈推荐搭配：加固后用它复检出口 |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI Hook | 仅在 Claude Code CLI 会话启动与提示词提交时查 IP | 可选叠加：不管理 Clash Party 或系统防火墙规则 |

## 官方软件与校验

仅在获得用户明确确认后安装缺失软件：

| 软件 | Homebrew Cask | 官方链接 |
|---|---|---|
| Clash Party（原 Mihomo Party） | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu 防火墙（Objective-See，v4.6.0+） | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| Claude Desktop | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

真实浏览器出口检测：[ip.net.coffee/claude/](https://ip.net.coffee/claude/)（核验住宅 IP、Trust Score、DNS、WebRTC UDP 与 IPv6）。可选第三方 CLI 诊断：`npx claude-leak-check`（[Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)）。

> [!TIP]
>
> **为何不推荐 Proxifier？** Proxifier 与 Clash Party TUN 模式存在冲突，引入冗余流量拦截与付费许可成本；免费开源的 LuLu v4.6.0+ 被动模式可与 TUN 模式和平共存，按进程干净地执行系统级 Network Extension 规则。

## 常见问题、安全与排错

<details>
<summary>安全护栏与逐层独立回滚</summary>

所有 Agent 工作流均先执行只读 `audit_claude_ip.sh`，任何写入前必须先备份目标文件、展示精确 diff 并获得用户明确确认；LuLu 的 macOS Network Extension 授权始终由用户在“系统设置”中人工点击。每一层均可独立回滚，详见 [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md) 与 [skills/claude-ip-shield/references/architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md)。

</details>

<details>
<summary>macOS 常见诊断差异（<code>lsof</code> root 权限与 <code>.0</code> 结尾 Fake-IP 路由）</summary>

Clash Party TUN 以 `root` 身份运行 `mihomo`，非 root `lsof` 无法看到端口 `17896`，请改用 `netstat -an -p tcp | grep 17896`（`audit_claude_ip.sh` 与 `claude-leak-check` `0.1.3`/`0.2.0` 均采用 `netstat`）。在 macOS 上，`route -n get 198.18.4.0` 与 `route -n get 198.18.4.1`（命中 `utun`）存在判别差异；请结合 `netstat -rn` 与 Clash Party 实时连接日志确认 TUN 路由，并另用 `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace` 独立验证专用代理链路。

</details>

## 社区、安全与许可

- 请查阅 [SECURITY.md](SECURITY.md)（私密漏洞报告）、[CHANGELOG.md](CHANGELOG.md)（版本变更）、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)（社区行为准则）与 [CONTRIBUTING.md](https://github.com/wscffaa/claude-ip-shield/blob/main/CONTRIBUTING.md)（贡献指南）。
- 本项目基于 [MIT License](LICENSE) 开源。本仓库仅提供通用配置模板与只读审计工具；使用者须自行遵守相关服务条款与本地网络策略。

# claude-ip-shield

[English](README.md) | 中文

![claude-ip-shield — macOS Only 4-Layer Fail-Closed IP Shield](.github/social-preview.png)

![Platform: macOS Only](https://img.shields.io/badge/platform-macOS%20Only-10B981?style=flat-square) ![License: MIT](https://img.shields.io/badge/license-MIT-38BDF8?style=flat-square) ![Stack: Clash Party + LuLu v4.6+](https://img.shields.io/badge/stack-Clash%20Party%20%2B%20LuLu%20v4.6%2B-0EA5E9?style=flat-square) ![Cross-Host Agent Skill](https://img.shields.io/badge/skills.sh-Agent%20Skill-64748B?style=flat-square)

**仅支持 macOS（macOS Only）。** 面向 **Claude Desktop** 与 **Claude Code CLI** 的四层 fail-closed 防 IP 泄露护盾，基于 **Clash Party** 与 **LuLu 防火墙（v4.6.0+ 被动模式）** 构建。

## 为什么挂了住宅 IP + TUN 还会漏直连？

即便配置了干净的住宅代理并开启 TUN 模式，macOS 宿主仍常因以下漏点暴露本地直连出口：误把 Clash Party 切到 Direct 或 Global 模式、上游节点掉线、Chromium 通过 QUIC（UDP/443）绕过 TCP 规则、后台辅助进程（`ShipIt`、`chrome_crashpad_handler`）无视 Shell 代理，或冷启动窗口期 Claude 先于代理规则连网。`claude-ip-shield` 将全部 Claude 流量锁定到专用回环端口（`127.0.0.1:17896`），后端绑定以 `REJECT` 兜底的代理组，并在系统层以 LuLu Network Extension 规则二次锁死。

## 一行命令安装

通过 `skills.sh` 将本跨宿主 Agent Skill 安装到 Claude Code、Codex、Antigravity、Cursor 或 OpenCode：

```sh
npx skills add wscffaa/claude-ip-shield
```

## 30 秒只读审计预览

修改任何配置前先运行内置只读审计脚本（对宿主机零写入，绝不打印 API Key、代理凭据、`NO_PROXY` 主机名、活动 profile 名称、原始 `curl` stderr 或用户 IP）：

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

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

退出码语义：`0` = 全部核验通过，`1` = 存在失败项，`2` = CLI 参数无效，`3` = 未发现失败但 root 权限的 LuLu 文件处于 `unverified`（请在 LuLu 界面人工核验）。追加 `--json` 可输出脱敏结构化 JSON。

## 同类工具对比

| 工具 | 适用范围 | 核心定位 | 能否搭配使用？ |
|---|---|---|---|
| `claude-ip-shield`（本仓库） | 仅 macOS（Desktop + CLI） | 端到端 Agent Skill：引导安装、四层 fail-closed 施工加固、只读审计与回滚 | 核心护盾 |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + 基础 Windows | 本地只读体检仪与离线 HTML 报告（27 项关联域名与 IP 检查、WebRTC、LuLu 核验） | 强烈推荐搭配：加固后用它复检出口 |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI Hook | 仅在 Claude Code CLI 会话启动与提示词提交时查 IP | 可选叠加：不管理 Clash Party 或系统防火墙规则 |

## 四层 Fail-Closed 防护架构

```mermaid
flowchart LR
  App["Claude Desktop / Claude Code CLI"] --> Env["Layer 2: ~/.claude/settings.json (127.0.0.1:17896)"]
  App --> AllowIDs["Layer 3a: LuLu Passive (3 Signed IDs -> 127.0.0.1:17896 only)"]
  Helpers["ShipIt / chrome_crashpad_handler"] --> BlockIDs["Layer 3b: LuLu Passive (2 Signed IDs + 2 Dirs -> Block *:*)"]
  Env --> Listener["Layer 1: Clash Party Listener (127.0.0.1:17896, udp=false)"]
  AllowIDs --> Listener
  Listener --> Group["Fallback Group (Clean Residential Nodes -> REJECT)"]
  Group -.->|"Verified by"| Audit["Layer 4: Fail-Closed Verification & Read-Only Audit"]
```

- 第 1 层（Clash Party）在 `127.0.0.1:17896`（`udp: false`）绑定专用 `mixed` 监听器并直连以 `REJECT` 结尾的 `fallback` 代理组（绝不包含 `DIRECT`），阻断 Claude 的 UDP/443（QUIC），并将 Claude 进程（`Claude`、`Claude Helper`、`claude`、`claude.exe` 及内置 CLI 路径）、Anthropic 6 个核心域名与 WebRTC STUN 端口（`3478`、`19302`）统一路由至该组。优先使用 `clash-party-override.js`（幂等去重 + 静态 `config.proxies` 校验），或使用 `+listeners`/`+proxy-groups`/`+rules` 前置合并语法与 `empty-fallback: REJECT` 的 `clash-party-override.yaml`。
- 第 2 层（`~/.claude/settings.json`）将 `HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy` 锁定为 `http://127.0.0.1:17896`，在 `NO_PROXY`/`no_proxy` 中包含不带端口的 IPv4/IPv6 本地回环（`localhost,127.0.0.1,::1`），并禁止通配符 `*` 或 Anthropic 域名豁免。
- 第 3 层（LuLu v4.6.0+ 被动模式）关闭 `allowLocalHost`（`allowLocalHost=false`）与全局放行名单（`useAllowList=false`），对非 Claude 应用保持静默放行（`passiveMode=true`、`passiveModeAction=0`、`passiveModeRules=0`），将 `com.anthropic.claudefordesktop`、`com.anthropic.claudefordesktop.helper` 与 `com.anthropic.claude-code` 限制在 `127.0.0.1:17896`（阻断 `*:*`），对 `ShipIt` 与 `chrome_crashpad_handler` 同时阻断 `127.0.0.1:17896` 与 `*:*`，并将两条目录兜底规则设为纯阻断（`*:*`）。
- 第 4 层（Fail-Closed 校验）确认所有配置节点不可用或 Clash Party 停止时请求直接失败，绝不回退到本地直连出口。

## 官方软件与校验链接

仅在获得用户明确确认后安装缺失软件：

| 软件 | Homebrew Cask | 官方链接 |
|---|---|---|
| Clash Party（原 Mihomo Party） | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu 防火墙（Objective-See，v4.6.0+） | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| Claude Desktop | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

- 真实浏览器出口检测：[ip.net.coffee/claude/](https://ip.net.coffee/claude/)（核验住宅 IP、Trust Score、DNS、WebRTC UDP 与 IPv6）。
- 可选第三方 CLI 诊断：`npx claude-leak-check`（[Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)）。

> **为何不推荐 Proxifier？** Proxifier 与 Clash Party TUN 模式存在冲突，引入冗余流量拦截与付费许可成本；而免费开源的 LuLu v4.6.0+ 被动模式可与 TUN 模式和平共存，按进程干净地执行套接字级规则。

## 安全护栏、回滚与 macOS 诊断说明

- 所有 Agent 工作流均先执行只读 `audit_claude_ip.sh`，任何写入前必须先备份目标文件、展示精确 diff 并获得用户明确确认；LuLu 的 macOS Network Extension 授权始终由用户在“系统设置”中人工点击。
- 每一层均可独立回滚，详见 [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)、[skills/claude-ip-shield/references/architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md) 与 [LICENSE](LICENSE)。
- Clash Party TUN 以 `root` 身份运行 `mihomo`，非 root `lsof` 无法看到端口 `17896`；请改用 `netstat -an -p tcp | grep 17896`（`audit_claude_ip.sh` 与 `claude-leak-check` `0.1.3`/`0.2.0` 均采用 `netstat`）。
- 在 macOS 上，`route -n get 198.18.4.0` 与 `route -n get 198.18.4.1`（命中 `utun`）对 `.0` 结尾 Fake-IP 存在判别差异；请结合 `netstat -rn` 与 Clash Party 实时连接日志核验 TUN 路由，另用 `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace` 独立验证专用代理链路，并在 `https://ip.net.coffee/claude/` 核验端到端浏览器出口。
- 本仓库仅提供通用配置模板与只读审计工具；使用者须自行遵守相关服务条款与本地网络策略。

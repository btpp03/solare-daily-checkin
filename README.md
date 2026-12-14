# solare-daily-checkin

Solare（`me.solare.cc`，免费 Pterodactyl 游戏服 + KVM VPS）**每日自动签到**，领当天 Sun 积分。

- 每天 **04:10 北京时间** 跑一次（`cron: 10 20 * * *` UTC）；真正定时靠 cron-job.org 外部腿（见下）
- 签到收益：day1 +5，连签递增（带加成，封顶约 8 Sun/天）；断签重置
- Sun 用途：商店永久扩容（+50% CPU 100、+1GB 内存 125、+5GB 硬盘 75、+1 实例位 150…），或买付费节点

## ⚠️ 平台 2026-12-14 起加的那道闸：action_check

直接 `POST /api/billing/daily` 会被 **403**

```json
{"error":"Please complete a quick security check to continue.","code":"action_check","purpose":"daily"}
```

官方前端 `guardedChange()` 的做法是：弹「快速安全检查」→ 解掉 → **重放同一个动作**。本仓库照抄了这条链路：

| 步骤 | 请求 | 备注 |
|---|---|---|
| 1 | `GET /api/auth/challenge?format=2&purpose=daily` | **`format=2` 必须带**，否则回 `409 refresh_check`（"Security check updated…"） |
| 2 | 离线算 PoW | `sha256(salt + ":" + n)` 前 `bits` 位为 0，`nonce` 发字符串 |
| 3 | 出验证码 token | `kind=hcaptcha` → NoneCap API；`kind=slider` → 本地 NCC 解（`slide_solver.py`）；`kind=turnstile` → 退出码 2 |
| 4 | `POST /api/auth/challenge {id, token\|x, nonce}` | 回 `{"ok":true}` 才算过 |
| 5 | 重放 `POST /api/billing/daily` | 这次不再 403 |

**先打动作、再取检查**（顺序不能反）；每次动作失败会发一张全新的检查票，不能复用。

## 需要的 secret

| Secret | 值 | 用途 |
|---|---|---|
| `SOLARE_LOGIN` | `btpp03@gmail.com` | 登录（用户名也行） |
| `SOLARE_PASSWORD` | 站点惯用密码 | 登录 |
| `NONE_CAP_KEY` | `nc_live_…`（NoneCap 账号 key） | 解 hCaptcha（没配就会在遇到 hCaptcha 时退出码 2，而不是刷红） |

hCaptcha 一次约 **11 credits / 5 秒**（NoneCap 两个号各 1300 credits ≈ 118 次）。

## 退出码语义（决定告警面）

- **0** 领到 / 已领 / 还没到时间 → 绿
- **1** 登录失败、接口 5xx、形状不对 → 红（真出问题）
- **2** 需要人工（遇到 Turnstile、或没配 `NONE_CAP_KEY`）→ 红，但日志里会写明"换方案"，别再重试

## 手动跑一次

```bash
export GH_TOKEN=<PAT>
gh workflow run checkin.yml -R btpp03/solare-daily-checkin
gh run watch -R btpp03/solare-daily-checkin
```

本地跑（不占当天名额，只验证安全检查链路）：

```bash
SOLARE_LOGIN=... SOLARE_PASSWORD=... NONE_CAP_KEY=nc_live_... \
  python3 solare_checkin.py --solve-only
```

## 定时怎么保证

GA 原生 `schedule` 在 btpp03 这个账号上基本不 fire，所以用 **cron-job.org 外部腿**每天打一次
`workflow_dispatch`（workflow 里也声明了 `repository_dispatch: types: [solare-checkin]`）：

```bash
curl -X POST "https://api.github.com/repos/btpp03/solare-daily-checkin/actions/workflows/checkin.yml/dispatches" \
  -H "Authorization: token <PAT>" -H "Accept: application/vnd.github+json" \
  -H "Content-Type: application/json" -d '{"ref":"main"}'
```

cron-job.org job 里填：URL = 上面这个接口，方法 POST，时区 `Asia/Shanghai`、每天 04:10，
headers（**字典形态**，数组形态会把 Authorization 吃掉）、body `{"ref":"main"}`。

## 相关

- 注册/建机全流程与坑：https://github.com/btpp03/solare-runbook
- 账号台账（私有）：`btpp03/agent-accounts`

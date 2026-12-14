# solare-daily-checkin

Solare（`me.solare.cc`，免费 Pterodactyl 游戏服 + KVM VPS）**每日自动签到**，领当天 Sun 积分。

- 每天 **04:10 北京时间** 跑一次（`cron: 10 20 * * *` UTC）
- 签到收益：第 1 天 +5 Sun，连签递增（带加成，封顶约 8 Sun/天）；断签重置
- Sun 用途：商店永久扩容（+50% CPU 100、+1GB 内存 125、+5GB 硬盘 75、+1 实例位 150…），
  或买付费节点（当前可买的 KVM VPS = LA 02，**200 Sun 不退**）

## 它做什么

1. `GET /api/session` 拿 CSRF（本站在非 GET 请求上强制 `X-CSRF-Token`，419 = 会话过期要重取）
2. `POST /api/auth/login {login, password}` 登录
3. `GET /api/overview` + `GET /api/billing` → 打印余额、连签、实例状态
4. `daily_ready=true` 就 `POST /api/billing/daily` 领分；没到时间就打印下次可领时间
5. 失败（登录不了 / 接口挂了）→ 退出码 1，Action 变红；"还没到时间"算正常 → 退出码 0

## 需要的 secret

| Secret | 值 |
|---|---|
| `SOLARE_LOGIN` | `btpp03@gmail.com`（用户名 `btpp03` 也行） |
| `SOLARE_PASSWORD` | 站点的惯用密码 |

## 手动跑一次

Actions → solare-checkin → Run workflow，或：

```bash
export GH_TOKEN=<PAT>
gh workflow run checkin.yml -R btpp03/solare-daily-checkin
gh run watch -R btpp03/solare-daily-checkin
```

## 定时怎么保证（重要）

GA 原生 `schedule` 在这个账号上基本不 fire，所以用 **cron-job.org 外部腿**每天打一次
`repository_dispatch`（workflow 里已经声明了 `types: [solare-checkin]`）：

```bash
curl -X POST "https://api.github.com/repos/btpp03/solare-daily-checkin/dispatches" \
  -H "Authorization: token <PAT>" -H "Accept: application/vnd.github+json" \
  -H "Content-Type: application/json" \
  -d '{"event_type":"solare-checkin"}'
```

cron-job.org 的 job 里填：URL = 上面这个接口，方法 POST，
Headers = `Authorization: token <PAT>` + `Accept: application/vnd.github+json` + `Content-Type: application/json`，
Body = `{"event_type":"solare-checkin"}`，时区 Asia/Shanghai，每天 04:10。

## 相关

- 注册/建机全流程与坑：https://github.com/btpp03/solare-runbook
- 账号台账（私有）：`btpp03/agent-accounts`

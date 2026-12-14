#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Solare（me.solare.cc）每日自动签到 —— 纯标准库，零依赖。

流程：GET /api/session 取 CSRF → POST /api/auth/login → GET /api/overview（看 daily_ready）
      → 领得到就 POST /api/billing/daily → 打印结果。

环境变量（放 GitHub Actions secret）：
  SOLARE_LOGIN     用户名或邮箱（btpp03@gmail.com）
  SOLARE_PASSWORD  登录密码

退出码：0 = 已领 / 还没到时间（都算健康）；1 = 登录或接口失败（真的出问题，让 Action 变红）。
"""
import datetime
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "https://me.solare.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BJ = datetime.timezone(datetime.timedelta(hours=8))


class Solare:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = None

    def req(self, method, path, body=None, retry_419=True):
        headers = {"Accept": "application/json", "User-Agent": UA}
        data = None
        if method != "GET":
            headers["X-CSRF-Token"] = self.csrf or ""
            headers["Origin"] = BASE
            headers["Referer"] = BASE + "/store"
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        rq = urllib.request.Request(BASE + "/api" + path, data=data,
                                    headers=headers, method=method)
        try:
            with self.opener.open(rq, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw)
            except Exception:
                payload = {"raw": raw[:200].decode("utf-8", "replace")}
            if e.code == 419 and retry_419:          # 会话过期：刷 CSRF 重放一次
                self.session()
                return self.req(method, path, body, retry_419=False)
            raise RuntimeError(f"HTTP {e.code} {payload.get('error') or payload}")

    def session(self):
        s = self.req("GET", "/session")
        self.csrf = s["csrf"]
        return s


def bj(epoch):
    return datetime.datetime.fromtimestamp(epoch, BJ).strftime("%Y-%m-%d %H:%M 北京")


def main():
    login = os.environ.get("SOLARE_LOGIN", "").strip()
    password = os.environ.get("SOLARE_PASSWORD", "")
    if not login or not password:
        print("缺少 secret：SOLARE_LOGIN / SOLARE_PASSWORD")
        return 1

    c = Solare()
    s = c.session()
    print(f"session ok · captcha={s['site']['captcha']} · registration_open={s['site']['registration_open']}")

    u = c.req("POST", "/auth/login", {"login": login, "password": password}).get("user")
    if not u:
        print("登录没回 user —— 大概率密码变了")
        return 1
    print(f"登录成功：{u['username']} (id {u['id']}) plan={u['plan']}/{u.get('plan_name')}")

    ov = c.req("GET", "/overview")
    d = c.req("GET", "/billing")
    daily, sun = d["daily"], d["sun"]
    print(f"余额 {sun} Sun · 连签 {daily['streak']} 天 · daily_ready={ov['daily_ready']} "
          f"· 实例 {len(ov['servers'])} 台 · 用量 {ov['usage']}")

    if not ov["daily_ready"]:
        print(f"今天还没到 / 已经领过 —— 下次可领 {bj(daily['next_at'])}（+{daily['amount']} Sun）")
        live = [f"{x['name']}={x.get('live', {}).get('state')}" for x in ov["servers"]]
        print("实例状态:", ", ".join(live) or "无")
        return 0

    r = c.req("POST", "/billing/daily")
    print(f"✅ 签到成功 +{r['claimed']['amount']} Sun · 连签 {r['claimed']['streak']} 天 "
          f"· 余额 {r['sun']} Sun · 下次 {bj(r['daily']['next_at'])}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"❌ 失败：{type(e).__name__}: {e}")
        sys.exit(1)

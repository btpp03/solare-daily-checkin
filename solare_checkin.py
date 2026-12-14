#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Solare（me.solare.cc）每日自动签到 —— 纯标准库 + 一个 hCaptcha solver。

平台 2026-12-14 起给敏感动作加了「安全检查」（action_check）：直接 POST 会被 403，
必须解掉当次的安全检查再重放同一个动作。本脚本实现的完整链路：

  1) GET  /api/session                     拿 CSRF
  2) POST /api/auth/login                  登录
  3) GET  /api/overview + /api/billing     读余额 / daily_ready
  4) POST /api/billing/daily               领分
       └─ 403 {code:"action_check", purpose:"daily"}
          → GET  /api/auth/challenge?format=2&purpose=daily   ← 必须带 format=2，否则 409 refresh_check
          → 离线算 PoW：sha256(salt + ":" + n) 前 bits 位为 0
          → kind=hcaptcha  → NoneCap API 出 token（env NONE_CAP_KEY）
            kind=slider    → 本地 NCC 模板匹配解拼图（slide_solver.py）
            kind=turnstile → 未接（需要真浏览器/别的 solver）→ 退出码 2
          → POST /api/auth/challenge {id, token|x, nonce}
          → 重放 POST /api/billing/daily

环境变量：
  SOLARE_LOGIN     用户名或邮箱
  SOLARE_PASSWORD  密码
  NONE_CAP_KEY     NoneCap API key（解 hCaptcha 用；缺了就在遇到 hCaptcha 时退出码 2）

退出码：0 领到/已领/未到时间 · 1 真失败 · 2 需要人工（Turnstile 或没配 solver key）
"""
import argparse
import datetime
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    from slide_solver import solve_slide, solve_pow, human_path
except Exception:                     # 缺文件也不该 import 崩，只在真用到时报错

    def solve_slide(*_a, **_k):
        raise Risk("缺 slide_solver.py，解不了滑块")

    def solve_pow(*_a, **_k):
        raise Risk("缺 slide_solver.py，算不了 PoW")

    def human_path(*_a, **_k):
        raise Risk("缺 slide_solver.py")

BASE = "https://me.solare.cc"
NONECAP = "https://api.nonecap.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BJ = datetime.timezone(datetime.timedelta(hours=8))


class ActionCheck(Exception):
    def __init__(self, purpose):
        super().__init__(f"action_check(purpose={purpose})")
        self.purpose = purpose


class Risk(Exception):
    """需要人工干预（Turnstile / 没有 solver key）→ 退出码 2"""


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
            with self.opener.open(rq, timeout=40) as resp:
                raw = resp.read()
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw)
            except Exception:
                payload = {"raw": raw[:200].decode("utf-8", "replace")}
            code = payload.get("code")
            if e.code == 419 and retry_419:
                self.session()
                return self.req(method, path, body, retry_419=False)
            if code == "action_check":
                raise ActionCheck(payload.get("purpose"))
            raise RuntimeError(f"HTTP {e.code} {payload.get('error') or payload}")

    def session(self):
        s = self.req("GET", "/session")
        self.csrf = s["csrf"]
        return s

    # ---------------------------------------------------------------- 安全检查
    def get_check(self, purpose):
        ch = self.req("GET", f"/auth/challenge?format=2&purpose={purpose}")
        if not isinstance(ch, dict) or not ch.get("id") or "pow" not in ch:
            raise RuntimeError(f"challenge 形状不对: {str(ch)[:200]}")
        return ch

    def submit_check(self, ch, token=None, x=None):
        body = {"id": ch["id"], "nonce": str(solve_pow(ch["pow"]["salt"], ch["pow"]["bits"]))}
        if token is not None:
            body["token"] = token
        else:
            body["x"] = x
            body["path"] = human_path(x)
        r = self.req("POST", "/auth/challenge", body)
        if r.get("ok") is not True:
            raise RuntimeError(f"提交安全检查失败: {str(r)[:200]}")
        return r

    def solve_check(self, purpose):
        ch = self.get_check(purpose)
        kind = ch.get("kind") or "slider"
        print(f"    安全检查 kind={kind} site={ch.get('site')}")
        if kind == "hcaptcha":
            key = os.environ.get("NONE_CAP_KEY", "").strip()
            if not key:
                raise Risk("碰到 hCaptcha 但没配 NONE_CAP_KEY")
            token = nonecap_solve(key, ch["site"], BASE + "/store")
            print(f"    NoneCap 出 token 长度 {len(token)}")
            return self.submit_check(ch, token=token)
        if kind == "turnstile":
            raise Risk("平台用的是 Turnstile —— 纯 HTTP 解不了，需要真浏览器/其它 solver")
        if kind in ("slider", "slide", "undefined", None) or kind is None:
            x = solve_slide(ch)
            print(f"    滑块离线解 x={x}")
            return self.submit_check(ch, x=x)
        raise Risk(f"未知的检查类型 {kind}")

    def guarded(self, method, path, body=None):
        """动作 → 遇 action_check 就解掉再重放（服务端要求先打动作再取检查）。"""
        try:
            return self.req(method, path, body)
        except ActionCheck as e:
            print(f"  {method} {path} → 403 action_check(purpose={e.purpose})，开始解安全检查")
            self.solve_check(e.purpose)
            print("  重放原动作…")
            return self.req(method, path, body)


def nonecap_solve(key, sitekey, url, timeout=180):
    body = json.dumps({"type": "hcaptcha", "sitekey": sitekey, "url": url}).encode()
    rq = urllib.request.Request(NONECAP + "/v1/solves?wait=90", data=body, method="POST",
                                headers={"Authorization": "Bearer " + key,
                                         "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            d = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise Risk(f"NoneCap HTTP {e.code}: {e.read()[:200].decode('utf-8', 'replace')}")
    if d.get("status") != "solved" or not d.get("token"):
        raise Risk(f"NoneCap 没解出来: {str(d)[:200]}")
    return d["token"]


def bj(epoch):
    return datetime.datetime.fromtimestamp(epoch, BJ).strftime("%Y-%m-%d %H:%M 北京")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solve-only", action="store_true",
                    help="只把安全检查解掉验证链路，不重放签到动作（省下当天名额）")
    a = ap.parse_args()

    login = os.environ.get("SOLARE_LOGIN", "").strip()
    password = os.environ.get("SOLARE_PASSWORD", "")
    if not login or not password:
        print("缺少 secret：SOLARE_LOGIN / SOLARE_PASSWORD")
        return 1

    c = Solare()
    s = c.session()
    print(f"session ok · captcha={s['site']['captcha']}")
    u = c.req("POST", "/auth/login", {"login": login, "password": password}).get("user")
    if not u:
        print("登录没回 user —— 密码大概率变了")
        return 1
    print(f"登录成功 {u['username']} (id {u['id']}) plan={u['plan']}")

    ov = c.req("GET", "/overview")
    d = c.req("GET", "/billing")
    daily, sun = d["daily"], d["sun"]
    print(f"余额 {sun} Sun · 连签 {daily['streak']} 天 · daily_ready={ov['daily_ready']} "
          f"· 实例 {len(ov['servers'])} 台 {ov['usage']}")

    if not ov["daily_ready"]:
        print(f"今天不用领（已领/未到点）—— 下次 {bj(daily['next_at'])}（+{daily['amount']} Sun）")
        return 0

    if a.solve_only:
        print("--solve-only：只验证安全检查链路")
        try:
            ch = c.get_check("daily")
            kind = ch.get("kind") or "slider"
            print(f"  kind={kind} site={ch.get('site')}")
            if kind == "hcaptcha":
                key = os.environ.get("NONE_CAP_KEY", "").strip()
                token = nonecap_solve(key, ch["site"], BASE + "/store")
                c.submit_check(ch, token=token)
                print("  ✅ 安全检查已通过（未重放签到）")
                return 0
            if kind == "turnstile":
                raise Risk("kind=turnstile，需要真浏览器")
            c.submit_check(ch, x=solve_slide(ch))
            print("  ✅ 滑块安全检查已通过（未重放签到）")
            return 0
        except Risk as e:
            print(f"⚠️ {e}")
            return 2

    r = c.guarded("POST", "/billing/daily", {})
    print(f"✅ 签到成功 +{r['claimed']['amount']} Sun · 连签 {r['claimed']['streak']} 天 "
          f"· 余额 {r['sun']} Sun · 下次 {bj(r['daily']['next_at'])}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Risk as e:
        print(f"⚠️ 需要人工/换方案：{e}")
        sys.exit(2)
    except Exception as e:
        print(f"❌ 失败：{type(e).__name__}: {e}")
        sys.exit(1)

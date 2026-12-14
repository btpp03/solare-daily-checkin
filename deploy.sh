#!/bin/bash
set -e
TOKEN=$(cat /root/.gh_tok)
API="https://api.github.com"
REPO="solare-daily-checkin"
# 1) 建公开仓
curl -s -X POST -H "Authorization: token $TOKEN" -H "Accept: application/vnd.github+json" "$API/user/repos" \
  -d '{"name":"solare-daily-checkin","description":"Solare (me.solare.cc) daily Sun check-in via GitHub Actions (external cron leg)","private":false,"has_issues":false,"has_wiki":false}' \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print('repo:', d.get('full_name') or d.get('message'), '|', d.get('visibility'))"
# 2) push
cd /root/solare/checkin
[ -d .git ] || git init -q -b main
git config user.email "btpp03@gmail.com"; git config user.name "btpp03"
git add -A
git -c commit.gpgsign=false commit -q -m "Solare daily check-in (2026-12-14)" || true
git remote remove origin 2>/dev/null || true
git remote add origin "https://x-access-token:$TOKEN@github.com/btpp03/$REPO.git"
git push -q -u origin main 2>&1 | sed "s|$TOKEN|<token>|g" | tail -2
echo "local  $(git rev-parse HEAD)"; echo "remote $(git ls-remote origin refs/heads/main | cut -c1-40)"
# 3) secrets（用 GH_TOKEN 让 gh 免登录）
export GH_TOKEN=$TOKEN
printf '%s' 'btpp03@gmail.com' | gh secret set SOLARE_LOGIN -R btpp03/$REPO
printf '%s' 'Hlm@0649' | gh secret set SOLARE_PASSWORD -R btpp03/$REPO
gh secret list -R btpp03/$REPO

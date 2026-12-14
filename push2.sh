#!/bin/bash
set -e
TOKEN=$(cat /root/.gh_tok)
cd /root/solare/checkin
git add -A
git -c commit.gpgsign=false commit -q -m "过 action_check：format=2 取检查 + NoneCap 解 hCaptcha（保留滑块离线解）" || true
git push -q origin main 2>&1 | sed "s|$TOKEN|<token>|g" | tail -2
echo "local  $(git rev-parse HEAD)"; echo "remote $(git ls-remote origin refs/heads/main | cut -c1-40)"
export GH_TOKEN=$TOKEN
printf '%s' 'nc_live_Lbf_m7hrkP1pqwLom6vAVrRhgJSjY5S7' | gh secret set NONE_CAP_KEY -R btpp03/solare-daily-checkin
gh secret list -R btpp03/solare-daily-checkin

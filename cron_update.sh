#!/bin/bash
# JPM Research → RSS → Kindle 定时任务脚本 (用于 cron)
# 每天早上 8:00 自动运行，增量更新并推送到 Kindle
#
# 安装方法:
#   crontab jpm-rss-kindle/cron.conf
#
# 或者手动添加到 crontab:
#   0 8 * * * /Users/ricky/WorkBuddy/20260416231737/jpm-rss-kindle/cron_update.sh >> /Users/ricky/WorkBuddy/20260416231737/jpm-rss-kindle/data/cron.log 2>&1

set -e
cd "$(dirname "$0")"

export PATH="/Users/ricky/.workbuddy/binaries/node/versions/22.12.0/bin:/usr/local/bin:/usr/bin:/bin"
export NODE_PATH="/Users/ricky/.workbuddy/binaries/node/workspace/node_modules"
export HOME="/Users/ricky"

# GitHub Pages 自动推送配置
# 设置环境变量 GITHUB_TOKEN（不要把 token 硬编码在这里！）
GITHUB_TOKEN="${GITHUB_TOKEN:?请设置环境变量 GITHUB_TOKEN}"
GITHUB_REPO="https://${GITHUB_TOKEN}@github.com/rickymao-apple/jpm-rss-kindle.git"

# 如果配置了 Kindle 邮箱，取消下面的注释并填入你的信息
# export KINDLE_EMAIL="yourname@kindle.com"
# export SENDER_EMAIL="your@gmail.com"
# export SENDER_PASSWORD="your-app-password"
# export SMTP_SERVER="smtp.gmail.com"
# export SMTP_PORT="587"

# 使用增量更新模式
python3 main.py --new-only --max 30 --send >> data/cron.log 2>&1

# 自动推送 RSS 到 GitHub Pages（直接在仓库内操作）
echo "[$(date)] Pushing RSS to GitHub Pages..." >> data/cron.log

git config user.email "ricky@jpm-rss"
git config user.name "Ricky"
git add data/jpm_research.xml
git diff --cached --quiet || \
  git commit -m "Auto update: $(date '+%Y-%m-%d %H:%M')" >> data/cron.log 2>&1
git push origin main >> data/cron.log 2>&1

echo "[$(date)] JPM RSS update completed. Feed: https://rickymao-apple.github.io/jpm-rss-kindle/data/jpm_research.xml" >> data/cron.log

#!/bin/bash
# JPM Research → RSS → Kindle 一键更新脚本
# 用法: ./update.sh [--send] [--full] [--max N]

set -e
cd "$(dirname "$0")"

export PATH="/Users/ricky/.workbuddy/binaries/node/versions/22.12.0/bin:$PATH"
export NODE_PATH="/Users/ricky/.workbuddy/binaries/node/workspace/node_modules"

python3 main.py "$@"

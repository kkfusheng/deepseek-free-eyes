#!/usr/bin/env bash
# 干净环境 0→1 验证脚本（Ubuntu 24.04，无 Python / 无 Node / 无 uv）
set -euo pipefail

echo "=== [0-1] 干净环境验证: Ubuntu 24.04 (无 Python/Node/uv) ==="
echo "== 0. 基础工具 (curl/ca-certificates/xz-utils) =="
apt-get update -qq >/dev/null 2>&1
apt-get install -y -qq curl ca-certificates xz-utils >/dev/null 2>&1

echo "== 1. 安装 uv =="
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
export PATH="$HOME/.local/bin:$PATH"
uv --version

echo "== 2. 安装 Node.js v22 LTS =="
curl -fsSL https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz -o /tmp/node.tar.xz
tar -xf /tmp/node.tar.xz -C /opt
export PATH="/opt/node-v22.14.0-linux-x64/bin:$PATH"
node --version && npm --version

echo "== 3. uv tool install deepseek-free-eyes =="
uv tool install /app

echo "== 4. npm install -g mineru-open-api =="
npm install -g mineru-open-api 2>&1 | tail -2

echo "== 5. 配置 GLM_API_KEY =="
export GLM_API_KEY="$GLM_API_KEY"
echo "key 长度: ${#GLM_API_KEY}"

echo "== 6. vision self-test =="
vision self-test

echo "== 全部完成 =="

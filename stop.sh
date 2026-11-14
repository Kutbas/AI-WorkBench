#!/usr/bin/env bash
# 停止本机开发进程（uvicorn/vite）。不影响生产容器 8720（停容器用 ./prod.sh down）。
set -euo pipefail

# --reload 参数是 dev 进程独有的精确特征（生产容器内进程对宿主不可见，不会误伤）
pkill -f "uvicorn app.main:app --reload" 2>/dev/null || true
# vite 以项目内 node_modules 路径启动，路径限定避免误杀其他项目的 Vite（如 MarkFlow）
pkill -f "ai-workbench/frontend/node_modules" 2>/dev/null || true
sleep 1
echo "✓ 开发进程已停止（生产容器 8720 不受影响）"

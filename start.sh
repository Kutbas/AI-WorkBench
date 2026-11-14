#!/usr/bin/env bash
# 本机开发一键启动（对齐 MarkFlow 模式）：宿主机进程 + 热重载，不构建容器
#   后端：uvicorn --reload（改 backend/app/*.py 自动重启）→ :8000
#   前端：Vite dev（HMR 改动即时生效）→ :5173 ← 浏览器访问入口
# 日志：/tmp/aiwb_backend.log、/tmp/aiwb_frontend.log
# 生产容器（8720）另见 ./prod.sh；停止开发进程用 ./stop.sh
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  cp .env.example .env
  echo "✗ 未找到 .env，已从 .env.example 生成一份。"
  echo "  请编辑 .env（本地开发可暂不设 ACCESS_TOKEN，免登录）后重新运行 ./start.sh"
  exit 1
fi

# ---------- 后端 ----------
if curl -sf http://localhost:8000/api/auth/status >/dev/null 2>&1; then
  echo "✓ 后端已在运行 (:8000)"
else
  echo "==> 启动后端 uvicorn --reload (:8000)"
  (cd backend && nohup uv run uvicorn app.main:app --reload --reload-dir app --port 8000 > /tmp/aiwb_backend.log 2>&1 &)
fi

# ---------- 前端 ----------
# 注意：Vite 只监听 localhost（IPv6），探测用 localhost 而非 127.0.0.1
if curl -sf -o /dev/null http://localhost:5173/ >/dev/null 2>&1; then
  echo "✓ 前端已在运行 (:5173)"
else
  echo "==> 启动前端 Vite dev (:5173)"
  (cd frontend && nohup npm run dev > /tmp/aiwb_frontend.log 2>&1 &)
fi

echo "==> 等待就绪"
for _ in $(seq 1 20); do
  BE_OK=$(curl -sf http://localhost:8000/api/auth/status >/dev/null 2>&1 && echo ok || echo no)
  FE_OK=$(curl -sf -o /dev/null http://localhost:5173/ >/dev/null 2>&1 && echo ok || echo no)
  if [ "$BE_OK" = ok ] && [ "$FE_OK" = ok ]; then
    echo ""
    echo "✓ 开发环境就绪: http://localhost:5173"
    echo "  改后端 .py 自动重启 / 改前端 HMR 即时生效；./stop.sh 停止（不影响 8720 生产容器）"
    exit 0
  fi
  printf "."
  sleep 2
done
echo ""
echo "✗ 等待超时，查看日志: /tmp/aiwb_backend.log /tmp/aiwb_frontend.log"
exit 1

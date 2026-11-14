#!/usr/bin/env bash
# 本机生产容器管理（构建 + 启动 + 健康检查），端口 8720。
# 日常开发迭代用 ./start.sh（进程级热重载，不构建容器）；本脚本仅用于
# 发布前验证生产模式、或大版本后更新本机生产容器。
# 用法：./prod.sh [up|down|status|logs]（默认 up）
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8720}"
NPM_REGISTRY="${NPM_REGISTRY:-https://registry.npmmirror.com}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
CMD="${1:-up}"

# 探测加 5s 超时：Docker Desktop 半就绪时 docker CLI 可能无限挂死（macOS 无 timeout，用 perl alarm）
docker_ready() {
  perl -e 'alarm 5; exec @ARGV' docker info >/dev/null 2>&1
}

ensure_docker_daemon() {
  if docker_ready; then
    return 0
  fi
  if [ "$(uname -s)" = "Darwin" ] && [ -d /Applications/Docker.app ]; then
    echo "==> Docker Desktop 未运行，正在启动…"
    open -a Docker || true
    for _ in $(seq 1 60); do
      if docker_ready; then
        echo "==> Docker daemon 已就绪"
        return 0
      fi
      printf "."
      sleep 2
    done
    echo ""
    echo "✗ 等待 Docker daemon 超时（120s），请手动打开 Docker Desktop 后重试"
    return 1
  fi
  echo "✗ Docker daemon 未运行：Linux 请执行 sudo systemctl start docker"
  return 1
}

wait_healthy() {
  echo "==> 等待服务就绪"
  for _ in $(seq 1 30); do
    if curl -sf "http://localhost:${PORT}/api/auth/status" >/dev/null 2>&1; then
      echo ""
      echo "✓ AI-WorkBench 生产容器已就绪: http://localhost:${PORT}"
      echo "  口令即 .env 中的 ACCESS_TOKEN；数据持久化在 ./data；停止用 ./prod.sh down"
      return 0
    fi
    printf "."
    sleep 2
  done
  echo ""
  echo "✗ 服务未能就绪，查看日志：./prod.sh logs"
  return 1
}

case "$CMD" in
  up)
    if [ ! -f .env ]; then
      cp .env.example .env
      echo "✗ 未找到 .env，已从 .env.example 生成一份，请填写后重新运行 ./prod.sh up"
      exit 1
    fi
    # 首次启动（无 config.json）时生产模式必须已在 .env 设口令
    if [ ! -f data/config.json ] && ! grep -qE '^ACCESS_TOKEN=..+' .env; then
      echo "✗ 生产模式要求访问口令：请在 .env 中设置 ACCESS_TOKEN 后重试"
      exit 1
    fi
    ensure_docker_daemon
    echo "==> 构建镜像（npm: ${NPM_REGISTRY} | pypi: ${PIP_INDEX_URL}）"
    docker compose build \
      --build-arg NPM_REGISTRY="$NPM_REGISTRY" \
      --build-arg PIP_INDEX_URL="$PIP_INDEX_URL"
    docker compose up -d
    wait_healthy
    ;;
  down)
    ensure_docker_daemon
    docker compose down
    echo "✓ 生产容器已停止（./data 数据保留）"
    ;;
  status)
    ensure_docker_daemon
    docker compose ps
    curl -s "http://localhost:${PORT}/api/auth/status" && echo
    ;;
  logs)
    ensure_docker_daemon
    docker compose logs -f --tail 100
    ;;
  *)
    echo "用法: $0 [up|down|status|logs]"
    exit 1
    ;;
esac

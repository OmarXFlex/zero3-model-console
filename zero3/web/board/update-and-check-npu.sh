#!/usr/bin/env bash
set -euo pipefail

assets=https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.3.0
stage='准备板端自检'
scratch=

finish() {
  local status=$?
  if [[ -n $scratch ]]; then rm -rf -- "$scratch" || true; fi
  if (( status != 0 )); then
    printf 'FAIL · %s失败（退出码 %d）。\n' "$stage" "$status" >&2
  fi
  exit "$status"
}
trap finish EXIT

if [[ $(id -u) != 0 ]]; then
  echo '请用 sudo bash 运行此脚本。' >&2
  exit 1
fi
scratch=$(mktemp -d /tmp/zero3-update-npu.XXXXXXXX)

stage='更新部署台'
echo '正在更新部署台…'
curl -fsSL --retry 3 "$assets/install.sh" -o "$scratch/install.sh"
ZERO_CONSOLE_REF="${ZERO_CONSOLE_REF:-refs/heads/main}" bash "$scratch/install.sh"
systemctl is-active zero3-model-console.service

stage='下载 NPU 示例'
echo '正在下载 NPU 自检示例…'
curl -fsSL --retry 3 "$assets/conv-demo-rk3566.zip" -o "$scratch/example.zip"
stage='解压 NPU 示例'
python3 -m zipfile -e "$scratch/example.zip" "$scratch"
chmod 0711 "$scratch"
chmod 0644 "$scratch/check.rknn" "$scratch/sample.npz"

stage='NPU 自检'
echo '正在运行板载 NPU 自检…'
cd /opt/zero3-model-console/current
runuser -u zero3-console -- ./venv/bin/python -m zero3.web.board.verify npu --fixtures "$scratch"
echo 'PASS · 部署台已更新，NPU 自检通过。'

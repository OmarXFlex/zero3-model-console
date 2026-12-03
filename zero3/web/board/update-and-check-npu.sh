#!/usr/bin/env bash
set -euo pipefail

revision=${ZERO_CONSOLE_REF:-refs/heads/main}
archive=https://codeload.github.com/OmarXFlex/zero3-model-console/tar.gz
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

stage='下载部署台和 NPU 示例'
echo '正在下载部署台源码和配套示例…'
curl -fsSL --retry 3 "$archive/$revision" -o "$scratch/source.tar.gz"
mkdir "$scratch/source"
tar --extract --gzip --file="$scratch/source.tar.gz" --directory="$scratch/source" --strip-components=1 --no-same-owner
rm -f -- "$scratch/source.tar.gz"

stage='更新部署台'
echo '正在更新部署台…'
bash "$scratch/source/zero3/web/install.sh"
systemctl is-active zero3-model-console.service

stage='解压 NPU 示例'
python3 -m zipfile -e "$scratch/source/docs/examples/conv-demo-rk3566.zip" "$scratch"
chmod 0711 "$scratch"
chmod 0644 "$scratch/check.rknn" "$scratch/sample.npz"

stage='NPU 自检'
echo '正在运行板载 NPU 自检…'
cd /opt/zero3-model-console/current
runuser -u zero3-console -- ./venv/bin/python -m zero3.web.board.verify npu --fixtures "$scratch"
echo 'PASS · 部署台已更新，NPU 自检通过。'

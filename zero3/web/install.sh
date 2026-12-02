#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  echo "用法：sudo bash install.sh [--runtime-only]"
  echo "默认安装管理台、推理运行时及两个本机转换镜像。--runtime-only 安装管理台和推理运行时。"
}
full=1
case "${1:-}" in
  "") ;;
  --runtime-only) full=0 ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { usage >&2; exit 2; }
[[ $(id -u) == 0 ]] || { echo "请用 sudo bash 运行安装脚本。" >&2; exit 1; }
[[ $(uname -s) == Linux && -d /run/systemd/system ]] || { echo "需要已启动 systemd 的 Debian / Ubuntu 或 Radxa OS。" >&2; exit 1; }
command -v apt-get >/dev/null || { echo "需要 Debian 系的软件源。" >&2; exit 1; }

prefix=/opt/zero3-model-console
state=/var/lib/zero3-model-console
config=/etc/zero3-model-console.env
account=zero3-console
unit=zero3-model-console.service
exec 9>/run/lock/zero3-model-console-install.lock
flock -n 9 || { echo "已有安装任务运行中。" >&2; exit 1; }
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

apt_updated=0
install_packages() {
  local pkg missing=()
  for pkg in "$@"; do
    if [[ $(dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null || true) != installed ]]; then
      missing+=("$pkg")
    fi
  done
  [[ ${#missing[@]} -gt 0 ]] || return 0
  if [[ $apt_updated == 0 ]]; then apt-get update; apt_updated=1; fi
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing[@]}"
}
install_packages ca-certificates curl python3 python3-venv libgomp1
python3 -c 'import sys; sys.exit(0 if (3,9) <= sys.version_info[:2] <= (3,12) else "此版本支持 Python 3.9–3.12。推荐使用 Debian 12 / Radxa OS Bookworm。")'

if [[ -f $here/board/verify.py && -f $here/api.py ]]; then
  module=$here
elif [[ -f $here/zero3/web/board/verify.py ]]; then
  module=$here/zero3/web
else
  revision=${ZERO_CONSOLE_REF:-refs/heads/main}
  archive_url=https://codeload.github.com/OmarXFlex/zero3-model-console/tar.gz
  curl --fail --show-error --location --retry 3 "$archive_url/$revision" -o "$scratch/source.tar.gz"
  mkdir "$scratch/source"
  tar -xzf "$scratch/source.tar.gz" --strip-components=1 -C "$scratch/source"
  module=$scratch/source/zero3/web
fi
[[ -f $module/board/verify.py && -f $module/board/zero3-model-console.service ]] || { echo "下载的安装源码不完整。" >&2; exit 1; }

getent passwd "$account" >/dev/null || useradd --system --user-group --home-dir "$state" --no-create-home --shell /usr/sbin/nologin "$account"
install -d -m 0755 "$prefix" "$prefix/releases" "$prefix/venvs"
install -d -o "$account" -g "$account" -m 0750 "$state" "$state/state" "$state/datasets"
for group in render video; do
  if getent group "$group" >/dev/null; then usermod -aG "$group" "$account"; fi
done
if [[ ! -e $config ]]; then
  (umask 077
    printf 'ZERO_WEB_PASSWORD=%s\n' "$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
    printf 'ZERO_WEB_HOME=%s/state\nZERO_DATASET_ROOT=%s/datasets\n' "$state" "$state"
  ) > "$scratch/console.env"
  install -o root -g root -m 0600 "$scratch/console.env" "$config"
fi

rk_board=0
if [[ -r /proc/device-tree/compatible ]] && tr '\0' '\n' </proc/device-tree/compatible | grep -Fxq rockchip,rk3566; then rk_board=1; fi
if [[ $rk_board == 1 ]] && apt-cache show rknpu2-rk356x >/dev/null 2>&1; then
  install_packages rknpu2-rk356x
  if apt-cache show python3-rknnlite2 >/dev/null 2>&1; then install_packages python3-rknnlite2; fi
fi
py_tag=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
dep_hash=$(cat "$module/requirements.txt" "$module/board/constraints.txt" | sha256sum | cut -c1-16)
venv=$prefix/venvs/py$py_tag-$dep_hash
if [[ ! -f $venv/.ready ]]; then
  python3 -m venv --system-site-packages "$venv"
  "$venv/bin/python" -m pip install --only-binary=:all: -c "$module/board/constraints.txt" -r "$module/requirements.txt"
  touch "$venv/.ready"
fi
if [[ $rk_board == 1 ]] && ! "$venv/bin/python" -c 'from rknnlite.api import RKNNLite'; then
  "$venv/bin/python" -m pip install --only-binary=:all: 'rknn-toolkit-lite2==2.3.2' 'numpy<2'
fi

code_hash=$(cd "$module" && find . -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-20)
release=$prefix/releases/$py_tag-$code_hash
if [[ ! -e $release ]]; then
  staging=$(mktemp -d "$prefix/releases/staging.XXXXXXXX")
  chmod 0755 "$staging"
  install -d "$staging/zero3/web"
  tar -C "$module" --exclude=__pycache__ --exclude='*.pyc' -cf - . | tar --no-same-owner -C "$staging/zero3/web" -xf -
  chmod -R a+rX,go-w "$staging/zero3"
  ln -s "$venv" "$staging/venv"
  mv -T "$staging" "$release"
fi
(cd "$release" && runuser -u "$account" -- "$venv/bin/python" -m zero3.web.board.verify cpu)
if [[ $full == 1 ]]; then
  if ! command -v docker >/dev/null; then install_packages docker.io; fi
  systemctl enable --now docker
  usermod -aG docker "$account"
  for stage in onnx rknn; do
    echo "正在准备 $stage 转换镜像，首次构建需要网络和磁盘空间。"
    docker build -f "$module/conversion/Dockerfile.$stage" -t "zero3-web-$stage:1" "$module/conversion"
  done
  (
    cd "$release"
    set -a
    . "$config"
    set +a
    runuser -u "$account" -- "$venv/bin/python" -m zero3.web.board.verify converters
  )
fi

previous=
if [[ -L $prefix/current ]]; then previous=$(readlink -f "$prefix/current"); fi
activate() {
  ln -sfn "$1" "$prefix/.next"
  mv -Tf "$prefix/.next" "$prefix/current"
}
activate "$release"
install -m 0644 "$module/board/$unit" "/etc/systemd/system/$unit"
systemctl daemon-reload
systemctl enable "$unit"
health() (
  cd "$prefix/current"
  set -a
  . "$config"
  set +a
  if [[ $full == 1 ]]; then
    "$venv/bin/python" -m zero3.web.board.verify http-full
  else
    "$venv/bin/python" -m zero3.web.board.verify http
  fi
)
if ! systemctl restart "$unit" || ! health; then
  if [[ -d $previous && $previous != "$release" ]]; then
    activate "$previous"
    systemctl restart "$unit"
  fi
  echo "管理台未通过启动检查。请运行 journalctl -u $unit -n 60。" >&2
  exit 1
fi
address=$(hostname -I | awk '{print $1}')
echo "管理台地址 http://${address:-127.0.0.1}:8765/，用户名 admin。"
echo "在板上执行 sudo grep '^ZERO_WEB_PASSWORD=' $config 查看登录密码。"
echo "数据集目录 $state/datasets"

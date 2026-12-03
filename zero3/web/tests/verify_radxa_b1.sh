#!/usr/bin/env bash
# Dedicated ARM64 CI runner. Boot the verified release's userspace against the
# runner kernel; conversions reach the same native Docker engine as the host job.
set -Eeuo pipefail
source_dir=${1:?checkout}
scratch=${2:?fresh scratch directory}
[[ $(uname -m) == aarch64 && $(id -u) == 0 && ! -e $scratch ]]
mkdir -p "$scratch"/{lower,upper,work,root}
cd "$scratch"
asset=radxa-zero3_bookworm_kde_b1.output_512.img.xz
curl -fLsS --retry 3 "https://github.com/radxa-build/radxa-zero3/releases/download/rsdk-b1/$asset" -o "$asset"
printf '%s  %s\n' 6f9f67df6f997bef41aac2cc568ebb4b7820216be1256a49ce472cb877684c08ad793ff726da3155a02f0eab60b2b2c9318168b3cf8fab81849ae91e8724f10d "$asset" | sha512sum -c -
xz -dc "$asset" | dd of=board.img conv=sparse status=none
disk=$(losetup --find --show --read-only --partscan board.img)
machine=zero3-b1-qa
cleanup() {
  machinectl terminate "$machine" >/dev/null 2>&1 || true
  systemctl stop "$machine.service" >/dev/null 2>&1 || true
  mountpoint -q root && umount root
  mountpoint -q lower && umount lower
  losetup -d "$disk"
}
trap cleanup EXIT
udevadm settle
partition="${disk}p3"
[[ $(blkid -s UUID -o value "$partition") == d3e135b3-8caf-4d6e-b97a-d1da670d91b7 ]]
mount -o ro,noload "$partition" lower
mount -t overlay overlay -o "lowerdir=$scratch/lower,upperdir=$scratch/upper,workdir=$scratch/work" root
grep -Fx VERSION_CODENAME=bookworm root/usr/lib/os-release
dpkg-query --admindir="$scratch/root/var/lib/dpkg" -W linux-image-radxa-zero3 python3-rknnlite2 rknpu2-rk356x

# Leave port 8765 available to the independent B1 service. Only its job data
# must have identical paths in both mount namespaces for Docker bind mounts.
systemctl stop zero3-model-console
shared=/var/tmp/zero3-b1-console-jobs
mkdir "$shared"
systemd-run --unit="$machine" --property=Delegate=yes /usr/bin/systemd-nspawn \
  --machine="$machine" --directory="$scratch/root" --boot --settings=no --link-journal=no \
  --resolv-conf=copy-host --bind-ro="$source_dir:/qa" --bind="$shared" \
  --bind-ro="$(command -v docker):/usr/local/bin/docker" --bind=/run/docker.sock \
  -- --unit=multi-user.target
for _ in {1..90}; do
  if systemctl -M "$machine" is-active dbus.service >/dev/null 2>&1; then break; fi
  sleep 1
done
guest() { systemd-run --machine="$machine" --wait --pipe --quiet --collect --working-directory=/qa "$@"; }
# The shared host socket can carry a different group ID from a native B1 socket.
guest bash -eu -c '
  group_id=$(stat -c %g /run/docker.sock)
  group=$(getent group "$group_id" | cut -d: -f1)
  if [[ -z $group ]]; then group=b1-qa-docker; groupadd -g "$group_id" "$group"; fi
  useradd --system --user-group --home-dir /var/lib/zero3-model-console --no-create-home --shell /usr/sbin/nologin zero3-console
  usermod -aG "$group" zero3-console
'
# The B1 userspace uses the runner kernel and has no RK3566 device. The wrapper
# must finish the installation and report that the separate hardware check failed.
if guest env "ZERO_CONSOLE_REF=${ZERO_CONSOLE_REF:-refs/heads/main}" \
  bash zero3/web/board/update-and-check-npu.sh 2>&1 | tee "$scratch/update-npu.log"; then
  echo 'Expected NPU self-check to fail without board hardware.' >&2
  exit 1
fi
grep -Fq '未找到可访问的 RK3566 RKNPU 设备' "$scratch/update-npu.log"
grep -Fq 'FAIL · NPU 自检失败（退出码 1）。' "$scratch/update-npu.log"
guest bash -eu -c '
  shared=$1
  chown zero3-console:zero3-console "$shared"
  sed -i "s|^ZERO_WEB_HOME=.*|ZERO_WEB_HOME=$shared|" /etc/zero3-model-console.env
  systemctl restart zero3-model-console
  cd /opt/zero3-model-console/current
  venv/bin/python -c "from rknnlite.api import RKNNLite"
  set -a
  . /etc/zero3-model-console.env
  set +a
  venv/bin/python -m zero3.web.board.verify http-full
  printf "B1_RESOURCE app_disk_bytes=%s venv_disk_bytes=%s\n" \
    "$(du -sB1 . | cut -f1)" "$(du -sB1 "$(readlink -f venv)" | cut -f1)"
  docker image inspect --format "B1_RESOURCE converter_image_bytes={{.Size}}" zero3-web-rknn:2
  venv/bin/python /qa/zero3/web/tests/verify_containers.py /tmp/b1-conversions --report-resources
' bash "$shared"
guest /opt/zero3-model-console/current/venv/bin/python -m unittest discover -s zero3/web/tests -v

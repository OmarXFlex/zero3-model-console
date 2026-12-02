# Sourced by install.sh after the application release and service account exist.
install_converter() (
  cd "$release"
  set -a
  . "$config"
  set +a
  if ! command -v docker >/dev/null; then install_packages docker.io; fi
  if systemctl cat docker.service >/dev/null 2>&1; then systemctl enable --now docker; fi
  docker info >/dev/null || { echo "需要可用的本机 Docker 引擎。" >&2; return 1; }
  if getent group docker >/dev/null; then usermod -aG docker "$account"; fi

  # Explicit stage overrides can still use preinstalled custom images.
  image=$("$venv/bin/python" -c 'from zero3.web.conversion.environment import DEFAULT_IMAGE, image_name
print(DEFAULT_IMAGE if DEFAULT_IMAGE in (image_name("onnx"), image_name("rknn")) else "")')
  if [[ -n $image ]]; then
    context=$module/conversion
    fingerprint=$(cd "$context" && sha256sum Dockerfile.rknn worker.py check_image.py | sha256sum | cut -d' ' -f1)
    platform=$(docker version --format '{{.Server.Os}}/{{.Server.Arch}}')
    label=org.zero3-model-console.converter-source
    installed=$(docker image inspect --format "{{.Os}}/{{.Architecture}} {{index .Config.Labels \"$label\"}}" "$image" 2>/dev/null || true)
    if [[ $installed == "$platform $fingerprint" ]]; then
      echo "复用本机转换镜像 $image"
    else
      echo "正在构建转换镜像 $image（ONNX 导出和 RKNN 编译）。"
      docker build --label "$label=$fingerprint" -t "$image" -f "$context/Dockerfile.rknn" "$context"
    fi
  fi
  runuser -u "$account" -- "$venv/bin/python" -m zero3.web.board.verify converters
)

"""Multipart file selection and validation of uploaded model illustrations."""

import xml.etree.ElementTree as ET

from .config import ServiceError


def uploaded_file(files, field):
    item = files.get(field)
    return item if item and item.filename else None


def validate_picture(path, suffix):
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ServiceError("图标或结构图超过 16 MiB。")
    data = path.read_bytes()
    if suffix == ".svg":
        if b"<!doctype" in data.lower() or b"<!entity" in data.lower():
            raise ServiceError("SVG 应为自包含的矢量图。")
        try:
            svg = ET.fromstring(data)
        except ET.ParseError as exc:
            raise ServiceError("SVG 文件格式无效。") from exc
        if svg.tag != "{http://www.w3.org/2000/svg}svg":
            raise ServiceError("请选择有效的 SVG 结构图。")
        return
    valid = {
        ".png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": data.startswith(b"\xff\xd8\xff"),
        ".jpeg": data.startswith(b"\xff\xd8\xff"),
        ".webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    }
    if not valid.get(suffix):
        raise ServiceError("图标格式应为 PNG、JPEG、WebP 或 SVG。")

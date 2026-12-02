"""Model versions, backend artifacts and version-specific diagrams."""

import json
import xml.etree.ElementTree as ET
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from .config import ServiceError, backend_name, required
from .edge_runtime import inspect_onnx, validate_io
from .storage import now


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


class Registry:
    def __init__(self, store):
        self.store = store

    def models(self, key=None):
        where = " WHERE m.id=?" if key else ""
        with self.store.connect() as db:
            db.execute("BEGIN")
            rows = db.execute(
                "SELECT m.*, f.icon FROM models m JOIN families f ON f.name=m.name"
                + where
                + " ORDER BY m.created DESC",
                (key,) if key else (),
            ).fetchall()
            result = []
            for row in rows:
                data = dict(row)
                mid = data["id"]
                parts = {
                    part["backend"]: json.loads(part["io"])
                    for part in db.execute(
                        "SELECT backend,io FROM artifacts WHERE model_id=? ORDER BY backend", (mid,)
                    )
                }
                icon, graph = data.pop("icon"), data.pop("graph")
                data.update(
                    backends=list(parts),
                    io=parts.get("cpu") or parts.get("npu"),
                    backend_io=parts,
                    icon_url=f"/api/models/{mid}/media/icon?v={icon}" if icon else None,
                    graph_url=f"/api/models/{mid}/media/graph?v={graph}" if graph else None,
                )
                result.append(data)
        return result

    def model(self, key):
        result = self.models(key)
        if not result:
            raise ServiceError("模型版本不存在。", 404)
        return result[0]

    def artifact(self, mid, backend):
        part = self.store.one(
            "SELECT object,io FROM artifacts WHERE model_id=? AND backend=?",
            (mid, backend),
            "该模型版本缺少所选后端的文件。",
        )
        return self.store.object_path(part["object"]), json.loads(part["io"])

    def picture(self, upload, kind, rollback):
        if not upload:
            return None
        suffix = Path(upload.filename).suffix.lower()
        allowed = (".svg",) if kind == "graph" else (".svg", ".png", ".jpg", ".jpeg", ".webp")
        if suffix not in allowed:
            raise ServiceError("结构图需要 SVG，图标支持 PNG、JPEG、WebP 或 SVG。")
        name = self.store.put(upload, suffix)
        rollback.callback(self.store.discard, name)
        validate_picture(self.store.object_path(name), suffix)
        return name

    def save(self, form, files, mid=None):
        editing = mid is not None
        if editing:
            current = self.model(mid)
            name, version = current["name"], current["version"]
        else:
            name, version = (
                required(form.get("name"), "模型名称"),
                required(form.get("version"), "模型版本", 64),
            )
        old_media = []
        with ExitStack() as rollback:
            icon = self.picture(uploaded_file(files, "icon"), "icon", rollback)
            graph = self.picture(uploaded_file(files, "graph"), "graph", rollback)
            artifact = uploaded_file(files, "artifact")
            if editing and not (icon or graph):
                raise ServiceError("请选择新的模型图标或结构图。")
            if not editing and not artifact:
                raise ServiceError("请选择模型文件。")
            if artifact:
                backend = backend_name(form.get("backend"))
                suffix = ".onnx" if backend == "cpu" else ".rknn"
                if not artifact.filename.lower().endswith(suffix):
                    raise ServiceError(f"{backend.upper()} 需要 {suffix} 文件。")
                obj = self.store.put(artifact, suffix)
                rollback.callback(self.store.discard, obj)
                if backend == "cpu":
                    io = inspect_onnx(self.store.object_path(obj))
                elif form.get("io"):
                    io = validate_io(json.loads(form["io"]))
                else:
                    io = None
            with self.store.connect(write=True) as db:
                record = db.execute(
                    "SELECT id,graph FROM models WHERE name=? AND version=?", (name, version)
                ).fetchone()
                if editing and (not record or record["id"] != mid):
                    raise ServiceError("该模型版本已被删除。", 404)
                mid = record["id"] if record else uuid4().hex
                family = db.execute("SELECT icon FROM families WHERE name=?", (name,)).fetchone()
                if not family:
                    db.execute("INSERT INTO families(name,icon) VALUES(?,?)", (name, icon))
                elif icon:
                    old_media.append(family["icon"])
                    db.execute("UPDATE families SET icon=? WHERE name=?", (icon, name))
                if not record:
                    db.execute(
                        "INSERT INTO models VALUES(?,?,?,?,?)", (mid, name, version, graph, now())
                    )
                elif graph:
                    old_media.append(record["graph"])
                    db.execute("UPDATE models SET graph=? WHERE id=?", (graph, mid))
                if artifact:
                    if db.execute(
                        "SELECT 1 FROM artifacts WHERE model_id=? AND backend=?", (mid, backend)
                    ).fetchone():
                        raise ServiceError(
                            "此版本已有该后端的文件，请新建版本或补充另一后端。", 409
                        )
                    if io is None:
                        cpu = db.execute(
                            "SELECT io FROM artifacts WHERE model_id=? AND backend='cpu'", (mid,)
                        ).fetchone()
                        if not cpu:
                            raise ServiceError("导入 RKNN 需要输入和输出张量信息。请选择源 ONNX 或按编译顺序手动定义张量。")
                        io = json.loads(cpu["io"])
                    db.execute(
                        "INSERT INTO artifacts VALUES(?,?,?,?)",
                        (mid, backend, obj, json.dumps(io, ensure_ascii=False)),
                    )
            rollback.pop_all()
        for old in old_media:
            self.store.discard(old)
        return self.model(mid)

    def media(self, mid, which):
        if which not in ("icon", "graph"):
            raise ServiceError("资源不存在。", 404)
        row = self.store.one(
            "SELECT f.icon,m.graph FROM models m JOIN families f ON f.name=m.name WHERE m.id=?",
            (mid,),
        )
        if not row[which]:
            raise ServiceError("尚未上传此文件。", 404)
        return self.store.object_path(row[which])

    def delete(self, mid):
        model = self.model(mid)
        with self.store.connect(write=True) as db:
            if db.execute("SELECT 1 FROM deployments WHERE model_id=?", (mid,)).fetchone():
                raise ServiceError("请先停止并移除引用此版本的部署实例。", 409)
            row = db.execute("SELECT name,graph FROM models WHERE id=?", (mid,)).fetchone()
            if not row:
                raise ServiceError("模型版本已删除。", 404)
            trash = [
                r[0] for r in db.execute("SELECT object FROM artifacts WHERE model_id=?", (mid,))
            ]
            trash.append(row["graph"])
            db.execute("DELETE FROM models WHERE id=?", (mid,))
            if not db.execute("SELECT 1 FROM models WHERE name=?", (row["name"],)).fetchone():
                trash.append(
                    db.execute("SELECT icon FROM families WHERE name=?", (row["name"],)).fetchone()[
                        0
                    ]
                )
                db.execute("DELETE FROM families WHERE name=?", (row["name"],))
        for name in trash:
            self.store.discard(name)
        return model

"""Validate report labels and stage browser-selected samples in private job storage."""

import json
from contextlib import ExitStack, contextmanager
from pathlib import PurePosixPath
from unicodedata import category

from werkzeug.exceptions import RequestEntityTooLarge

from .config import ServiceError

MAX_FILES = 1000
MAX_BYTES = 256 * 1024**2
# Reserve room for multipart headers and the optional JSON list of report labels.
FORM_OVERHEAD = 2 * 1024**2
STAGING_PREFIX = ".dataset-upload-"


def limit_message(max_files, max_bytes):
    return f"每批最多 {max_files} 个样本，文件合计最多 {max_bytes / 1024**2:g} MiB。请分批上传。"


def _sample_name(value):
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise ServiceError("样本名称必须是 1 至 1024 个字符的相对文件名。")
    if (
        "\\" in value
        or ":" in value
        or any(category(char) in {"Cc", "Cs"} for char in value)
        or any(part in {"", ".", ".."} or len(part) > 255 for part in value.split("/"))
    ):
        raise ServiceError("样本名称仅支持文件名或以 / 分隔的安全相对路径。")
    if PurePosixPath(value).suffix.lower() not in {".npy", ".npz"}:
        raise ServiceError("数据集样本仅支持 .npy 和 .npz 文件。")
    return value


def named_uploads(files, display_names, max_files, max_bytes):
    if not files:
        raise ServiceError("请从电脑选择至少一个 .npy 或 .npz 样本。")
    if len(files) > max_files:
        raise ServiceError(limit_message(max_files, max_bytes), 413)
    filenames = [_sample_name(file.filename) for file in files]
    if display_names is None:
        return list(zip(filenames, files))
    try:
        labels = json.loads(display_names)
    except (ValueError, RecursionError) as exc:
        raise ServiceError("样本相对名称需要是一个 JSON 数组。") from exc
    if not isinstance(labels, list) or len(labels) != len(files):
        raise ServiceError("每个上传文件都需要一个对应的相对名称。")
    for name, label in zip(filenames, labels):
        if _sample_name(label).rsplit("/", 1)[-1] != name.rsplit("/", 1)[-1]:
            raise ServiceError("样本相对名称的文件名须与上传文件一致。")
    return list(zip(labels, files))


@contextmanager
def read_form(request, max_files, max_bytes):
    body_limit = max_bytes + FORM_OVERHEAD
    request.max_content_length = min(request.max_content_length or body_limit, body_limit)
    request.max_form_parts = max_files + 1  # The optional display_names field is a part.
    parser = request.make_form_data_parser()
    parser.silent = False
    stream_factory = parser.stream_factory
    with ExitStack() as streams:
        # A rejected multipart request can stop before Flask receives any FileStorage objects.
        def open_stream(*args, **kwargs):
            return streams.enter_context(stream_factory(*args, **kwargs))

        parser.stream_factory = open_stream
        try:
            _, form, files = parser.parse(
                request.stream, request.mimetype, request.content_length, request.mimetype_params
            )
        except RequestEntityTooLarge as exc:
            raise ServiceError(limit_message(max_files, max_bytes), 413) from exc
        except ValueError as exc:
            raise ServiceError("上传表单不完整，请重新选择样本上传。") from exc
        if (
            set(files) - {"files"}
            or set(form) - {"display_names"}
            or len(form.getlist("display_names")) > 1
        ):
            raise ServiceError("请用 files 字段上传样本，可另附一个 display_names 相对名称列表。")
        yield named_uploads(files.getlist("files"), form.get("display_names"), max_files, max_bytes)


def stage_uploads(uploads, folder, max_files, max_bytes):
    """Only ordinal filenames are written. Original labels are for reporting."""
    remaining = max_bytes
    staged = []
    for index, (name, upload) in enumerate(uploads, 1):
        path = folder / f"{index:06}{PurePosixPath(name).suffix.lower()}"
        with path.open("xb") as target:
            while chunk := upload.stream.read(min(1024**2, remaining + 1)):
                if len(chunk) > remaining:
                    raise ServiceError(limit_message(max_files, max_bytes), 413)
                target.write(chunk)
                remaining -= len(chunk)
        staged.append((name, path))
    return staged

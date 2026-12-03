import argparse
import os
from contextlib import contextmanager

from waitress import serve

from .config import Settings


@contextmanager
def instance_lock(folder, role):
    """Runtime handles and job ownership belong to a single process per data dir."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / (role + ".lock")).open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise SystemExit("该数据目录已有服务在运行。") from exc
        yield


def main():
    parser = argparse.ArgumentParser(description="ZERO 3W 模型部署管理台")
    parser.add_argument("--agent", action="store_true", help="只启动板端推理代理")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int)
    parser.add_argument("--data-dir")
    parser.add_argument("--dataset-root", help="管理机允许读取数据集的根目录")
    args = parser.parse_args()
    settings = Settings.load(args.data_dir, args.dataset_root)
    if (
        not args.agent
        and args.host not in ("127.0.0.1", "localhost", "::1")
        and not settings.password
    ):
        parser.error("监听局域网地址时，请设置 ZERO_WEB_PASSWORD。")
    if not settings.dataset_root.is_dir() and not args.agent:
        parser.error("数据集根路径不是现有目录。")
    role = "agent" if args.agent else "manager"
    port = args.port or (8766 if args.agent else 8765)
    with instance_lock(settings.directory, role):
        if args.agent:
            from .agent import create_agent

            app = create_agent(settings)
        else:
            from .api import create_app

            app = create_app(settings)
        print(f"{role}  http://{args.host}:{port}", flush=True)
        try:
            serve(app, host=args.host, port=port, threads=8, max_request_body_size=1024**3)
        finally:
            if not args.agent:
                app.extensions["zero_tasks"].pool.shutdown()


if __name__ == "__main__":
    main()

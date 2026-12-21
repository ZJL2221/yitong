"""备份：PostgreSQL 全量导出 + 上传文件打包。

用法：
    uv run python scripts/backup.py            # 存到 backups/，保留最近 7 份
    uv run python scripts/backup.py --keep 14  # 改保留份数

数据库优先用本机 pg_dump；没装时退回 docker exec 到 yitong-db 容器。
导出是 pg_dump 自定义格式（-Fc），恢复时用 pg_restore：

    # 本机
    pg_restore -h 127.0.0.1 -U yitong -d yitong --clean backups/yitong-db-xxx.dump
    # 容器
    docker exec -i yitong-db pg_restore -U yitong -d yitong --clean < backups/yitong-db-xxx.dump
"""

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from yitong.config import settings

ROOT = Path(__file__).resolve().parent.parent


def _size(path: Path) -> str:
    return f"{path.stat().st_size / 1024 / 1024:.1f} MB"


def _dump_with_pg_dump(url, target: Path) -> str:
    """本机装了 pg_dump：直接连库导出，密码走 PGPASSWORD 环境变量。"""
    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password

    subprocess.run(
        [
            "pg_dump",
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--host",
            url.host or "127.0.0.1",
            "--port",
            str(url.port or 5432),
            "--username",
            url.username or "yitong",
            "--dbname",
            url.database or "yitong",
            "--file",
            str(target),
        ],
        check=True,
        env=env,
    )
    return "pg_dump"


def _dump_with_docker(url, target: Path, container: str) -> str:
    """本机没装 pg_dump：用容器里的 pg_dump，从 stdout 接住二进制内容。"""
    with target.open("wb") as out:
        subprocess.run(
            [
                "docker",
                "exec",
                "-e",
                f"PGPASSWORD={url.password or ''}",
                container,
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--username",
                url.username or "yitong",
                "--dbname",
                url.database or "yitong",
            ],
            check=True,
            stdout=out,
        )
    return f"docker exec {container} pg_dump"


def _find_db_container() -> str | None:
    """compose v1 的容器叫 yitong-db，v2 会带序号（yitong-db-1），两种都认。"""
    if shutil.which("docker") is None:
        return None
    result = subprocess.run(
        ["docker", "ps", "--filter", "name=yitong-db", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return names[0] if names else None


def _zip_dir(source: Path, target: Path) -> None:
    """把上传目录打成 zip；目录不存在时也留一个空包，方便按份管理。"""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        if not source.is_dir():
            return
        for path in sorted(source.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(source).as_posix())


def _prune(out_dir: Path, pattern: str, keep: int) -> None:
    """文件名带时间戳，按名字倒序只留最近 keep 份。"""
    for path in sorted(out_dir.glob(pattern), key=lambda item: item.name, reverse=True)[keep:]:
        path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="备份易通数据库与上传文件")
    parser.add_argument("--keep", type=int, default=7, help="保留最近几份（默认 7）")
    parser.add_argument("--out", default=str(ROOT / "backups"), help="备份输出目录")
    args = parser.parse_args()

    url = make_url(settings.database_url)
    if url.get_backend_name() != "postgresql":
        print(f"备份只支持 PostgreSQL，当前连接串是 {url.get_backend_name()}")
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dump_path = out_dir / f"yitong-db-{stamp}.dump"
    files_path = out_dir / f"yitong-files-{stamp}.zip"

    try:
        if shutil.which("pg_dump"):
            how = _dump_with_pg_dump(url, dump_path)
        elif (container := _find_db_container()) is not None:
            how = _dump_with_docker(url, dump_path, container)
        else:
            print("找不到 pg_dump，也没有运行中的 yitong-db 容器。")
            print("先启动数据库：docker compose -f docker-compose.db.yml up -d")
            return 1
    except subprocess.CalledProcessError as exc:
        dump_path.unlink(missing_ok=True)
        print(f"数据库导出失败：{exc}")
        return 1

    upload_root = Path(settings.upload_dir)
    if not upload_root.is_absolute():
        upload_root = ROOT / upload_root
    _zip_dir(upload_root, files_path)

    # 数据库和文件按同一时间戳成对保留，避免只剩半个备份
    for pattern in ("yitong-db-*.dump", "yitong-files-*.zip"):
        _prune(out_dir, pattern, args.keep)

    print(f"数据库：{dump_path}（{_size(dump_path)}，{how}）")
    print(f"上传文件：{files_path}（{_size(files_path)}）")
    print(f"保留最近 {args.keep} 份，目录：{out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

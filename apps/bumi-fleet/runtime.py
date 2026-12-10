"""Protect a data store from duplicate services and preserve pre-upgrade data."""
from datetime import datetime, timezone, timedelta
from contextlib import closing
from pathlib import Path
import os
import sqlite3
from product import PRODUCT_VERSION


class DataDirectoryLock:
    def __init__(self, db_path):
        self.file = None
        path = Path(db_path).with_suffix('.lock')
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open('a+b')
        if handle.seek(0, 2) == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise RuntimeError('该数据目录已有服务运行。请关闭原启动窗口或开发预览后再启动。') from None
        self.file = handle

    def close(self):
        if self.file is not None:
            self.file.close()  # OS releases the byte-range/flock lock, including after a crash.
            self.file = None


def protect_existing_database(db_path):
    path = Path(db_path)
    if not path.exists() or path.stat().st_size == 0:
        return
    backup_dir = path.parent / 'startup-backups'
    day = datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d')
    target = backup_dir / f'{path.stem}-before-start-{day}-v{PRODUCT_VERSION}.sqlite3'
    # Read-only connection cannot silently recreate a missing or damaged database.
    source = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        if source.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise RuntimeError('数据完整性检查失败，已停止启动并保留原文件。请从备份恢复。')
        if target.exists():
            return
        backup_dir.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.pending')
        try:
            with closing(sqlite3.connect(temporary)) as destination:
                source.backup(destination)
                if destination.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise RuntimeError('启动备份校验失败，已停止启动。')
            temporary.replace(target)
        finally:
            if temporary.exists():
                temporary.unlink()
    except sqlite3.DatabaseError:
        raise RuntimeError('无法读取本地数据库，已停止启动并保留原文件。请检查磁盘或使用有效备份。') from None
    finally:
        source.close()

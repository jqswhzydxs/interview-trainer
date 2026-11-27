"""Read-only, explicit allowlist. Never accept a filesystem path from an HTTP body."""

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from backend.config import ROOT

EXCLUDED = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    "dist",
    "backups",
    "backup",
    "artifacts",
    "_verification",
    "_shots",
    ".pytest_cache",
    "tmp",
    "temp",
    "tests",
    "test",
    "screenshots",
    "output",
    ".agents",
    ".codex",
}


class SyncError(ValueError):
    pass


def sha(value):
    return hashlib.sha256(
        value.encode() if isinstance(value, str) else value
    ).hexdigest()


@dataclass(frozen=True)
class SyncSettings:
    notes_root: Path
    config_path: Path

    @classmethod
    def default(cls):
        config = Path(os.getenv("NOTES_SYNC_CONFIG", "importer/notes.json"))
        if not config.is_absolute():
            config = ROOT / config
        return cls(
            Path(os.getenv("NOTES_ROOT", str(ROOT.parent / "examples/notes"))).resolve(),
            config.resolve(),
        )

    def entries(self):
        data = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        entries = data.get("files", [])
        if not entries or len({e["key"] for e in entries}) != len(entries):
            raise SyncError("同步配置必须登记唯一 key 的 Markdown 文件")
        seen = set()
        for entry in entries:
            path = self.safe_path(entry["path"])
            if path in seen:
                raise SyncError("同步配置包含重复路径")
            seen.add(path)
            for alias in entry.get("aliases", []):
                self.safe_path(alias)
            if entry.get("frequency_file"):
                self.safe_path(entry["frequency_file"])
                if entry["frequency_file"] not in {
                    name for e in entries for name in [e["path"], *e.get("aliases", [])]
                }:
                    raise SyncError("频率依据必须登记在同步文件清单中")
            if entry.get("role") not in (
                "questions",
                "frequency",
                "resume_index",
                "resume",
            ):
                raise SyncError("同步文件 role 无效")
        return entries

    def safe_path(self, relative):
        relative = str(relative).replace("\\", "/")
        value = Path(relative)
        if (
            value.is_absolute()
            or ".." in value.parts
            or ":" in relative
            or value.suffix.lower() != ".md"
        ):
            raise SyncError("不允许的笔记路径：" + relative)
        if any(part.lower() in EXCLUDED for part in value.parts) or tuple(
            part.casefold() for part in value.parts[:2]
        ) == (
            "随机刷题",
            "app",
        ):
            raise SyncError("同步路径指向被排除的目录：" + relative)
        candidate = self.notes_root / value
        if not candidate.resolve().is_relative_to(self.notes_root.resolve()):
            raise SyncError("笔记路径越过允许目录：" + relative)
        for parent in [candidate, *candidate.parents]:
            if parent == self.notes_root.parent:
                break
            reparse = parent.exists() and bool(getattr(parent.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
            if reparse or parent.is_symlink() or (
                hasattr(parent, "is_junction") and parent.is_junction()
            ):
                raise SyncError("同步不读取符号链接或目录联接：" + relative)
            if parent == self.notes_root:
                break
        return candidate

    def read_manifest(self, progress=None):
        entries = self.entries()
        result = []
        for i, entry in enumerate(entries):
            path = self.safe_path(entry["path"])
            if path.exists():
                if not path.is_file():
                    raise SyncError("配置的笔记不是普通文件")
                stat = path.stat()
                content = path.read_bytes()
                if path.resolve() != self.safe_path(entry["path"]).resolve():
                    raise SyncError("笔记路径在读取时发生变化")
                result.append(
                    dict(
                        entry,
                        size=len(content),
                        mtime_ns=str(stat.st_mtime_ns),
                        sha256=sha(content),
                        text=content.decode("utf-8-sig"),
                        exists=True,
                    )
                )
            else:
                result.append(
                    dict(entry, size=0, mtime_ns="0", sha256="", text="", exists=False)
                )
            if progress:
                progress(i + 1, len(entries), entry["path"])
        return result

    def fingerprint(self):
        return sha(json.dumps(self.entries(), ensure_ascii=False, sort_keys=True))

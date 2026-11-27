"""Validate ZIPs in memory without ever extracting attacker-controlled paths."""

import io
import posixpath
import stat
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_FILES = 500
MAX_TOTAL = 100 * 1024 * 1024
MAX_SINGLE = 20 * 1024 * 1024
EXTENSIONS = {".md", ".png", ".jpg", ".jpeg", ".gif", ".webp"}


@dataclass
class Package:
    files: dict
    markdowns: list

    def image(self, document, reference):
        from backend.images.markdown import reference_key

        value = reference_key(reference)
        if value.startswith(("/", "\\")) or ":" in value or "\x00" in value:
            raise ValueError("ZIP 图片必须使用包内相对路径")
        path = posixpath.normpath(posixpath.join(posixpath.dirname(document), value))
        if path == ".." or path.startswith("../"):
            raise ValueError("图片路径越过 ZIP 根目录")
        if path not in self.files:
            raise FileNotFoundError("ZIP 中缺少图片：" + path)
        return self.files[path]


def read_package(data):
    if not 0 < len(data) <= MAX_ZIP_BYTES:
        raise ValueError("ZIP 必须非空且不超过 50 MB")
    files, total, seen = {}, 0, set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > MAX_FILES:
                raise ValueError("ZIP 最多包含 500 个文件和目录")
            for info in z.infolist():
                name = info.filename
                # Older Chinese ZIP tools use CP936 names without the UTF-8 flag.
                if not info.flag_bits & 0x800:
                    try:
                        name = name.encode("cp437").decode("gb18030")
                    except (UnicodeError, LookupError):
                        pass
                path = PurePosixPath(name)
                mode = info.external_attr >> 16
                if (
                    not name
                    or "\\" in name
                    or "\x00" in name
                    or ":" in name
                    or path.is_absolute()
                    or any(p in (".", "..") for p in name.rstrip("/").split("/"))
                    or stat.S_ISLNK(mode)
                    or stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)
                    or info.flag_bits & 1
                ):
                    raise ValueError("ZIP 含非法路径、符号链接或加密文件：" + name)
                key = path.as_posix()
                if key.casefold() in seen:
                    raise ValueError("ZIP 存在重复或大小写冲突路径：" + name)
                seen.add(key.casefold())
                if info.is_dir():
                    continue
                if path.suffix.lower() not in EXTENSIONS:
                    raise ValueError(
                        "ZIP 只支持 Markdown 与 PNG/JPEG/GIF/WebP：" + name
                    )
                limit = 2_000_000 if path.suffix.lower() == ".md" else MAX_SINGLE
                total += info.file_size
                if info.file_size > limit or total > MAX_TOTAL:
                    raise ValueError("ZIP 超过单文件限制或解压总量 100 MB")
                with z.open(info) as stream:
                    content = stream.read(limit + 1)
                    if len(content) > limit or len(content) != info.file_size:
                        raise ValueError("ZIP 解压大小无效")
                if path.suffix.lower() == ".md":
                    try:
                        if "\x00" in content.decode("utf-8-sig"):
                            raise ValueError("Markdown 包含 NUL 字符")
                    except UnicodeError:
                        raise ValueError("Markdown 必须使用 UTF-8：" + name) from None
                else:
                    from backend.images.storage import inspect_image

                    inspect_image(content)
                files[key] = content
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as e:
        raise ValueError("无效或损坏的 ZIP：" + str(e)) from e
    markdowns = sorted(n for n in files if n.lower().endswith(".md"))
    if not markdowns:
        raise ValueError("ZIP 中没有 Markdown 文件")
    return Package(files, markdowns)

"""Only this adapter knows where image bytes live. Keys are never browser paths."""

import io
import os
import re
import tempfile
import warnings
from pathlib import Path

from PIL import Image

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000
FORMATS = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "GIF": ("image/gif", "gif"),
    "WEBP": ("image/webp", "webp"),
}
KEY = re.compile(r"^[a-f0-9]{2}/[a-f0-9]{64}\.(png|jpg|gif|webp)$")


def inspect_image(data):
    if not 0 < len(data) <= MAX_IMAGE_BYTES:
        raise ValueError("图片为空或超过 20 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=list(FORMATS)) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise ValueError("图片像素超过 4000 万")
                mime, ext = FORMATS[im.format]
                width, height = im.size
                im.verify()
            with Image.open(io.BytesIO(data), formats=list(FORMATS)) as im:
                im.load()
        return mime, ext, width, height
    except (
        OSError,
        SyntaxError,
        KeyError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as e:
        raise ValueError("文件不是有效的 PNG/JPEG/GIF/WebP 图片，或图片已损坏") from e


class LocalImageStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def path(self, key):
        if not KEY.fullmatch(key):
            raise ValueError("无效图片存储键")
        path = self.root / key
        if not path.resolve().is_relative_to(self.root):
            raise ValueError("图片路径越界")
        for p in (self.root, path.parent, path):
            if p.is_symlink() or (
                p.exists() and getattr(p.lstat(), "st_file_attributes", 0) & 0x400
            ):
                raise ValueError("图片存储不允许符号链接或目录联接")
        return path

    def put(self, key, data):
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_bytes() == data:
            return
        fd, name = tempfile.mkstemp(dir=target.parent, prefix=".pending-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)

    def read(self, key):
        return self.path(key).read_bytes()

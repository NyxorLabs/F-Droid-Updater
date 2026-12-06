"""Managed repository icon upload, independent of signing credentials."""
from email.parser import BytesHeaderParser
from io import BytesIO
import os
from pathlib import Path
import re
import tempfile

from PIL import Image

from .branding import repository_icon
from .repository import RepositoryError

MAX_ICON = 2 * 1024 * 1024
MAX_ICON_FORM = MAX_ICON + 16384
ICON_NAME = "repo-icon.png"


def icon_bytes(directory):
    path = Path(directory) / ICON_NAME
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise RepositoryError("Invalid stored repository icon")
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_ICON + 1)
    except FileNotFoundError:
        stream = BytesIO()
        repository_icon(stream)
        return stream.getvalue()
    if not 0 < len(data) <= MAX_ICON or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RepositoryError("Invalid stored repository icon")
    return data


def sanitize_icon(payload):
    if not 0 < len(payload) <= MAX_ICON:
        raise RepositoryError("Repository icon must be a PNG file up to 2 MiB")
    try:
        with Image.open(BytesIO(payload), formats=["PNG"]) as source:
            if source.format != "PNG" or not all(16 <= n <= 1024 for n in source.size):
                raise RepositoryError("Repository icon must be a PNG, 16 to 1024 pixels per side")
            if getattr(source, "n_frames", 1) != 1:
                raise RepositoryError("Animated repository icons are unsupported")
            source.load()
            image = source.convert("RGBA")
            image.thumbnail((512, 512), Image.Resampling.LANCZOS)
            image.info.clear()
            stream = BytesIO()
            image.save(stream, format="PNG")
            return stream.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise RepositoryError("Invalid repository PNG icon") from None


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_icon(directory, payload):
    directory = Path(directory)
    path = directory / ICON_NAME
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise RepositoryError("Invalid stored repository icon")
    data = sanitize_icon(payload)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".repo-icon-", delete=False) as handle:
            tmp = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        sync_directory(directory)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def reset_icon(directory):
    directory = Path(directory)
    path = directory / ICON_NAME
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise RepositoryError("Invalid stored repository icon")
    path.unlink(missing_ok=True)
    sync_directory(directory)


def parse_icon_form(content_type, raw):
    """Bounded browser multipart: exactly CSRF and one file, no MIME nesting."""
    match = re.fullmatch(r'multipart/form-data\s*;\s*boundary=(?:"([A-Za-z0-9_-]{1,70})"|([A-Za-z0-9_-]{1,70}))',
                         content_type, re.IGNORECASE)
    if not match or not 0 < len(raw) <= MAX_ICON_FORM:
        raise ValueError("Invalid form")
    delimiter = b"--" + (match.group(1) or match.group(2)).encode("ascii")
    if not raw.startswith(delimiter + b"\r\n"):
        raise ValueError("Invalid form")
    parts = raw[len(delimiter)+2:].split(b"\r\n" + delimiter, 3)
    if len(parts) != 3 or parts[-1] not in (b"--", b"--\r\n") or not parts[1].startswith(b"\r\n"):
        raise ValueError("Invalid form")
    fields = {}
    for part in (parts[0], parts[1][2:]):
        header, separator, body = part.partition(b"\r\n\r\n")
        if not separator or len(header) > 4096:
            raise ValueError("Invalid form")
        message = BytesHeaderParser().parsebytes(header + b"\r\n\r\n")
        if message.defects or any(k.lower() not in ("content-disposition", "content-type") for k in message.keys()):
            raise ValueError("Invalid form")
        if len(message.get_all("Content-Disposition", [])) != 1 or len(message.get_all("Content-Type", [])) > 1:
            raise ValueError("Invalid form")
        if message.get_content_disposition() != "form-data":
            raise ValueError("Invalid form")
        name = message.get_param("name", header="content-disposition")
        if name not in ("csrf", "icon") or name in fields:
            raise ValueError("Invalid form")
        if name == "csrf" and (message.get_filename() is not None or len(body) > 128):
            raise ValueError("Invalid form")
        if name == "icon" and message.get_filename() is None:
            raise ValueError("Invalid form")
        fields[name] = body
    if set(fields) != {"csrf", "icon"}:
        raise ValueError("Invalid form")
    return fields["csrf"], fields["icon"]

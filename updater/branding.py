"""Optional owner-controlled branding; no key, URL or APK policy changes."""
from pathlib import Path
import re
import shutil

from PIL import Image, ImageDraw

from .repository import RepositoryError, read_object
from .staging import sha256_file


def repository_icon(destination, source=None):
    if source is None:
        image = Image.new("RGB", (96, 96), (35, 91, 135))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((24, 16, 72, 80), radius=9, fill="white")
        draw.rectangle((30, 25, 66, 65), fill=(35, 91, 135))
        draw.ellipse((45, 70, 51, 76), fill=(35, 91, 135))
        image.save(destination, format="PNG")
        return
    source = Path(source)
    if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size <= 2 * 1024 * 1024:
        raise RepositoryError("Repository icon must be a regular PNG file up to 2 MiB")
    try:
        with Image.open(source) as image:
            if image.format != "PNG" or not all(16 <= n <= 1024 for n in image.size):
                raise RepositoryError("Repository icon must be a PNG, 16 to 1024 pixels per side")
            if getattr(image, "n_frames", 1) != 1:
                raise RepositoryError("Animated repository icons are unsupported")
            image.load()
            clean = image.convert("RGBA")
            clean.info.clear()
            clean.save(destination, format="PNG")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise RepositoryError("Invalid repository PNG icon") from None


def load_branding(secrets):
    path = secrets / "branding.json"
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 8192:
        raise RepositoryError("Invalid branding.json file")
    data = read_object(path)
    if not {"name", "description"} <= set(data) or set(data) - {"name", "description", "icon"}:
        raise RepositoryError("Branding requires name, description and optional icon")
    for field, limit in (("name", 100), ("description", 1000)):
        value = data[field]
        if (not isinstance(value, str) or not value.strip() or len(value) > limit
                or any(ord(c) < 32 and not (field == "description" and c == "\n") for c in value)):
            raise RepositoryError("Invalid branding " + field)
        data[field] = value.strip()
    if "icon" in data and data["icon"] != "repo-icon.png":
        raise RepositoryError("Branding icon must be repo-icon.png")
    return data


def prepare_branding(source, secrets, legacy, work, branding):
    """Prepare a sanitized icon from the override, or preserve the baseline icon."""
    name = legacy.get("icon")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.png", name):
        raise RepositoryError("Invalid legacy icon")
    destination = work / "icon.png"
    if branding and "icon" in branding:
        repository_icon(destination, secrets / "repo-icon.png")
    else:
        path = source / "repo" / "icons" / name
        if path.is_symlink() or not path.is_file():
            raise RepositoryError("Invalid baseline repository icon")
        shutil.copyfile(path, destination)
    if branding:
        legacy = dict(legacy, name=branding["name"], description=branding["description"])
    return legacy


def branding_matches(repo, signed, desired, icon):
    if signed.get("name") != desired["name"] or signed.get("description") != desired["description"]:
        return False
    name = signed.get("icon")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.png", name):
        return False
    path = repo / "icons" / name
    return (not path.is_symlink() and path.is_file()
            and sha256_file(path) == sha256_file(icon))

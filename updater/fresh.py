"""Explicit, isolated bootstrap of a new signed baseline (never a migration reset)."""
import os
from pathlib import Path
import secrets as random
import shutil
import tempfile
from urllib.parse import urlsplit

from PIL import Image, ImageDraw

from .apk import atomic_json
from .github import GitHub
from .migration import audit, export_public, generate, safe_copy_tree
from .migrated import select_update
from .repository import RepositoryError, create_key, key_fingerprint, locked, valid_url
from .staging import sha256_file, stage
from .upstream import required, verify_release, MAX_KEY


DEFAULT_DESCRIPTION = "Original developer-signed Android APKs."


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


def fresh_init(root, url, name, apps, client=None, *, description=DEFAULT_DESCRIPTION, icon=None):
    if not valid_url(url) or urlsplit(url).path not in ("/repo", "/fdroid/repo"):
        raise RepositoryError("Fresh repository URL must be HTTPS with /repo or /fdroid/repo")
    if not isinstance(name, str) or not name.strip() or len(name) > 100 or any(ord(c) < 32 for c in name):
        raise RepositoryError("Repository name must contain 1 to 100 printable characters")
    if (not isinstance(description, str) or not description.strip() or len(description) > 1000
            or any(ord(c) < 32 and c != "\n" for c in description)):
        raise RepositoryError("Repository description must contain 1 to 100 printable characters")
    if not apps or any(not app.signer_sha256 for app in apps):
        raise RepositoryError("All initial apps require independently trusted Android signer pins")
    if any(required(app) and not app.gpg_fingerprint for app in apps):
        raise RepositoryError("Required upstream GPG fingerprint missing")
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise RepositoryError("Create a dedicated bootstrap directory first")
    root = root.resolve()
    with locked(root):
        if any(p.name not in (".lock", "upstream", "repo-icon.png") for p in root.iterdir()):
            raise RepositoryError("Bootstrap directory is not empty; refusing to replace existing data")
        upstream = root / "upstream"
        if upstream.is_symlink() or (upstream.exists() and not upstream.is_dir()):
            raise RepositoryError("Unsafe upstream public key directory")
        with tempfile.TemporaryDirectory(prefix=".fresh-", dir=root) as tmp:
            work = Path(tmp)
            result = work / "initialized"
            result.mkdir(mode=0o700)
            secret_dir = result / "secrets"
            secret_dir.mkdir(mode=0o700)
            (secret_dir / "upstream").mkdir(mode=0o700)
            for app in apps:
                if required(app):
                    path = upstream / (app.id + ".asc")
                    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_KEY:
                        raise RepositoryError("Missing or unsafe trusted upstream public key")
                    shutil.copyfile(path, secret_dir / "upstream" / path.name)
            build = work / "build"
            build.mkdir()
            repo = build / "repo"
            repo.mkdir()
            (build / "metadata").mkdir()
            repository_icon(build / "icon.png", icon)
            expected = {}
            github = client or GitHub(token=os.environ.get("GITHUB_TOKEN") or None)
            for app in apps:
                asset = github.latest(app)
                path, digest, _ = stage(work / "staging", app, asset, github)
                verify_release(app, asset, path, digest, github, secret_dir / "upstream")
                record, _ = select_update(app, {}, asset, path, digest)
                target = repo / record[0]
                if target.exists():
                    raise RepositoryError("APK filename collision")
                shutil.copyfile(path, target)
                if sha256_file(target) != digest or target.stat().st_size != record[2]:
                    raise RepositoryError("APK changed while preparing fresh baseline")
                expected[app.id] = {digest: record}
            # Create a new repository signing identity only after every APK is verified.
            alias = "fdroid"
            password = random.token_urlsafe(32)
            key = create_key(secret_dir, alias, password, subject="CN=F-Droid Repository")
            fingerprint = key_fingerprint(secret_dir, key, alias, password)
            key.rename(secret_dir / "repo.keystore")
            atomic_json(secret_dir / "migration.json", {
                "fingerprint": fingerprint, "repo_url": url, "alias": alias,
                "store_password": password, "key_password": password})
            generate(build, secret_dir, {
                "name": name.strip(), "description": description.strip()}, expected)
            legacy = result / "legacy"
            legacy.mkdir(mode=0o700)
            export_public(repo, legacy / "repo", expected)
            safe_copy_tree(build / "metadata", legacy / "metadata")
            with tempfile.TemporaryDirectory(prefix="fresh-audit-", dir=work) as auditdir:
                report, actual, _ = audit(legacy, secret_dir, apps, Path(auditdir), require_pins=True)
            if actual != expected:
                raise RepositoryError("Fresh signed baseline differs from verified APKs")
            # Single rename commits both the baseline and its matching private key.
            result.rename(root / "initialized")
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            return {"status": "initialized", "repo_url": url, "fingerprint": fingerprint,
                    "connection": url + "?fingerprint=" + fingerprint,
                    "applications": report["applications"]}

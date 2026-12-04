"""Single-container HTTP service. Only explicitly published files are served."""
import mimetypes
import os
from pathlib import Path
import re
import stat

from .admin import Admin, MAX_BODY
from .migration import APK_NAME, IMAGE_SUFFIX, LEGACY_HELPERS, PUBLIC_INDEX

ASSETS = {"/": "index.html", "/assets/favicon.svg": "favicon.svg",
          "/assets/repository.css": "repository.css", "/assets/repository.js": "repository.js"}
PUBLIC_CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")
SNAPSHOT = re.compile(r"candidate-[0-9a-f]{32}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
CHUNK = 128 * 1024


def layout(data, repository=None):
    """Default to one persistent volume; allow a separate mount for bulk data."""
    data = Path(data)
    if data.is_symlink() or not data.is_dir():
        raise ValueError("Data storage must be a real directory")
    data = data.resolve()
    repo = Path(repository) if repository is not None else data / "repository"
    if not repo.is_absolute() or repo.is_symlink():
        raise ValueError("Invalid repository storage path")
    repo = repo.resolve()
    if repo != data / "repository" and (repo == data or repo.is_relative_to(data) or data.is_relative_to(repo)):
        raise ValueError("Repository storage overlaps application data")
    if repository is not None and not repo.is_dir():
        raise ValueError("Explicit repository storage is missing")
    repo.mkdir(mode=0o700, exist_ok=True)
    paths = {"config": data / "config", "bootstrap": data / "bootstrap", "state": data / "state",
             "public": repo / "public", "staging": repo / "staging", "work": repo / "work",
             "baseline": repo / "baseline"}
    for key, path in paths.items():
        if path.is_symlink():
            raise ValueError("Unsafe storage directory: " + key)
        path.mkdir(mode=0o700, exist_ok=True)
        if not path.is_dir() or not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise ValueError("Storage directory is not writable: " + key)
    return paths


def allowed(parts):
    if not parts or any(not PART.fullmatch(p) for p in parts):
        return False
    if len(parts) == 1:
        return parts[0] in PUBLIC_INDEX | LEGACY_HELPERS or bool(re.fullmatch(APK_NAME, parts[0]))
    if parts[0] == "diff":
        return len(parts) == 2 and parts[-1].endswith(".json")
    if re.fullmatch(r"icons(?:-[0-9]+)?", parts[0]):
        return len(parts) == 2 and Path(parts[-1]).suffix.lower() in IMAGE_SUFFIX
    return (len(parts) >= 2 and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", parts[0]))
            and Path(parts[-1]).suffix.lower() in IMAGE_SUFFIX)


def open_regular(root_fd, parts):
    """Open relative to a pinned directory, never follow filesystem symlinks."""
    directory = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            child = os.open(part, DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise FileNotFoundError("Not a regular file")
            return os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
    finally:
        os.close(directory)


def published_file(public, parts):
    if not allowed(parts):
        raise FileNotFoundError()
    root = os.open(public, DIRECTORY)
    try:
        target = os.readlink("current", dir_fd=root).split("/")
        if len(target) != 2 or target[0] != "snapshots" or not SNAPSHOT.fullmatch(target[1]):
            raise FileNotFoundError()
        snapshots = os.open("snapshots", DIRECTORY, dir_fd=root)
        try:
            snapshot = os.open(target[1], DIRECTORY, dir_fd=snapshots)
            try:
                return open_regular(snapshot, parts)
            finally:
                os.close(snapshot)
        finally:
            os.close(snapshots)
    finally:
        os.close(root)


class FileBody:
    def __init__(self, file, remaining):
        self.file, self.remaining = file, remaining

    def __iter__(self):
        return self

    def __next__(self):
        if self.remaining <= 0:
            self.close()
            raise StopIteration
        data = self.file.read(min(CHUNK, self.remaining))
        if not data:
            self.close()
            raise StopIteration
        self.remaining -= len(data)
        return data

    def close(self):
        self.file.close()


def byte_range(value, size):
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value)
    if not match or size == 0:
        raise ValueError()
    left, right = match.groups()
    if not left:
        if not right or int(right) <= 0:
            raise ValueError()
        return max(0, size - int(right)), size - 1
    start = int(left)
    end = min(int(right), size - 1) if right else size - 1
    if start >= size or end < start:
        raise ValueError()
    return start, end


class WebApp:
    def __init__(self, admin, public, assets):
        self.admin, self.public, self.assets = admin, Path(public), Path(assets)

    def simple(self, start, status, body="", extra=(), head=False):
        data = body.encode()
        start(status, [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(data))),
                       ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")] + list(extra))
        return [] if head else [data]

    def file_response(self, environ, start, file, name, public=False):
        try:
            size = os.fstat(file.fileno()).st_size
            first, last = 0, size - 1
            status = "200 OK"
            headers = [("Accept-Ranges", "bytes"), ("Cache-Control", "no-cache"),
                       ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")]
            suffix = Path(name).suffix.lower()
            content_type = {".apk": "application/vnd.android.package-archive", ".jar": "application/java-archive",
                            ".js": "application/javascript", ".html": "text/html; charset=utf-8",
                            ".svg": "image/svg+xml"}.get(suffix, mimetypes.guess_type(name)[0] or "application/octet-stream")
            headers.append(("Content-Type", content_type))
            if suffix == ".html":
                headers.append(("Content-Security-Policy", PUBLIC_CSP))
            # Do not honor conditional ranges without an entity validator.
            value = environ.get("HTTP_RANGE") if public and not environ.get("HTTP_IF_RANGE") else None
            if value:
                try:
                    first, last = byte_range(value, size)
                except ValueError:
                    file.close()
                    return self.simple(start, "416 Range Not Satisfiable", extra=[("Content-Range", f"bytes */{size}")],
                                       head=environ.get("REQUEST_METHOD") == "HEAD")
                status = "206 Partial Content"
                headers.append(("Content-Range", f"bytes {first}-{last}/{size}"))
            length = max(0, last - first + 1)
            headers.append(("Content-Length", str(length)))
            file.seek(first)
            start(status, headers)
            if environ.get("REQUEST_METHOD") == "HEAD":
                file.close()
                return []
            return FileBody(file, length)
        except BaseException:
            file.close()
            raise

    def __call__(self, environ, start):
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD", "")
        if path == "/admin":
            return self.simple(start, "302 Found", extra=[("Location", "/admin/")], head=method == "HEAD")
        if path.startswith("/admin/"):
            return self.admin(environ, start)
        if method not in ("GET", "HEAD"):
            return self.simple(start, "405 Method Not Allowed", extra=[("Allow", "GET, HEAD")])
        head = method == "HEAD"
        if path == "/health":
            return self.simple(start, "200 OK", "ok\n", head=head)
        if path == "/fdroid/":
            return self.simple(start, "302 Found", extra=[("Location", "/")], head=head)
        if path == "/favicon.ico":
            try:
                published_file(self.public, ["icons", "icon.png"]).close()
                location = "/fdroid/repo/icons/icon.png"
            except OSError:
                location = "/assets/favicon.svg"
            return self.simple(start, "302 Found", extra=[("Location", location)], head=head)
        try:
            if path in ASSETS:
                root = os.open(self.assets, DIRECTORY)
                try:
                    file = open_regular(root, [ASSETS[path]])
                finally:
                    os.close(root)
                return self.file_response(environ, start, file, ASSETS[path])
            for prefix in ("/fdroid/repo/", "/repo/"):
                if path.startswith(prefix):
                    parts = path[len(prefix):].split("/")
                    file = published_file(self.public, parts)
                    return self.file_response(environ, start, file, parts[-1], public=True)
        except (OSError, ValueError):
            pass
        return self.simple(start, "404 Not Found", "Not found", head=head)


def run_web():
    from waitress import serve
    from .managed import Worker
    from .install import service_lock
    import threading
    paths = layout(os.environ.get("FDROID_DATA_DIR", "/data"), os.environ.get("FDROID_REPOSITORY_DIR") or None)
    admin = Admin(paths["config"], paths["bootstrap"], os.environ.get("FDROID_ADMIN_USER", "admin"),
                  os.environ.get("FDROID_ADMIN_PASSWORD", ""), work=paths["work"])
    app = WebApp(admin, paths["public"], Path(__file__).resolve().parents[1] / "web")
    with service_lock(paths["bootstrap"]):
        worker = Worker(admin, paths)
        admin.worker = worker
        thread = threading.Thread(target=worker.serve, name="fdroid-updates", daemon=True)
        thread.start()
        try:
            serve(app, host="0.0.0.0", port=8080, threads=8, channel_timeout=60,
                  max_request_body_size=MAX_BODY, expose_tracebacks=False)
        finally:
            worker.stop.set()
            worker.wake.set()
            thread.join(timeout=10)

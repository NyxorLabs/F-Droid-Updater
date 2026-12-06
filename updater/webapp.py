"""Single-container HTTP service. Only explicitly published files are served."""
import mimetypes
import os
from pathlib import Path
import re
import stat
import tempfile

from .admin import Admin, MAX_BODY
from .repo_icon import MAX_ICON_FORM
from .migration import APK_NAME, IMAGE_SUFFIX, LEGACY_HELPERS, PUBLIC_INDEX

ASSETS = {"/": "index.html", "/assets/favicon.svg": "favicon.svg",
          "/assets/repository.css": "repository.css", "/assets/repository.js": "repository.js"}
PUBLIC_CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")
SNAPSHOT = re.compile(r"candidate-[0-9a-f]{32}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
CHUNK = 128 * 1024
PUBLIC_PORT = 8080


def admin_port(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}", value):
        raise ValueError("FDROID_ADMIN_PORT must be empty or a port from 1024 to 65535")
    port = int(value)
    if not 1024 <= port <= 65535 or port == PUBLIC_PORT:
        raise ValueError("FDROID_ADMIN_PORT must be a nonprivileged port distinct from 8080")
    return port


def storage_directory(path, *, create=False):
    """Report the failing path and effective UID/GID, without changing permissions."""
    path = Path(path)
    try:
        if path.is_symlink():
            raise ValueError(f"Unsafe storage symlink: {path}")
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        if not path.is_dir():
            raise ValueError(f"Storage directory is missing: {path}")
        if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise PermissionError()
        # Detect read-only mounts and ACL restrictions, not just mode bits.
        with tempfile.NamedTemporaryFile(dir=path, prefix=".access-check-"):
            pass
    except OSError as exc:
        reason = "permission denied or read-only storage" if isinstance(exc, PermissionError) or exc.errno == 30 else f"I/O error (errno {exc.errno})"
        raise ValueError(f"Storage {path}: {reason}; running as UID {os.geteuid()} GID {os.getegid()}. "
                         "Grant this user write access to the mounted dataset in TrueNAS or Docker.") from None


def mount_entries(mountinfo):
    for line in mountinfo.splitlines():
        fields = line.split()
        if len(fields) < 7 or "-" not in fields:
            continue
        separator = fields.index("-")
        if separator + 1 >= len(fields):
            continue
        target = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4]))
        yield target, fields[separator + 1]


def default_data_root(default=Path("/data"), temporary=Path("/tmp"), mountinfo=None):
    """Fallback only for empty, unmounted image storage; never mask a broken volume."""
    default = Path(default)
    try:
        storage_directory(default)
        return default
    except ValueError as original:
        try:
            if mountinfo is None:
                mountinfo = Path("/proc/self/mountinfo").read_text()
            entries = list(mount_entries(mountinfo))
            if not any(target == Path("/") for target, _ in entries):
                raise original
            if any(target != Path("/") and (target == default or
                   target.is_relative_to(default) or default.is_relative_to(target))
                   for target, _ in entries):
                raise original
            # The pristine image contains only an empty repository directory.
            # Do not silently hide existing state if the user changes UID.
            if default.is_symlink() or set(p.name for p in default.iterdir()) - {"repository"}:
                raise original
            repository = default / "repository"
            if repository.exists() and (repository.is_symlink() or any(repository.iterdir())):
                raise original
        except OSError:
            raise original from None
        fallback = Path(temporary) / f"fdroid-updater-data-{os.geteuid()}-{os.getegid()}"
        if fallback.is_symlink():
            raise ValueError("Unsafe temporary data directory")
        fallback.mkdir(mode=0o700, exist_ok=True)
        info = fallback.stat()
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("Temporary data directory must belong to the running UID and have mode 0700")
        storage_directory(fallback)
        print(f"WARNING: using temporary data directory {fallback}; mount /data for persistent settings and keys.", flush=True)
        return fallback


def persistent_mount(path, mountinfo=None):
    """Recognize bind mounts, named volumes and separately mounted ancestors."""
    if mountinfo is None:
        try:
            mountinfo = Path("/proc/self/mountinfo").read_text()
        except OSError:
            return None
    path = Path(path).resolve()
    matches = [(target, kind) for target, kind in mount_entries(mountinfo)
               if path == target or path.is_relative_to(target)]
    if not matches:
        return None
    target, kind = max(matches, key=lambda entry: len(entry[0].parts))
    return target != Path("/") and kind not in ("tmpfs", "ramfs")


def layout(data, repository=None):
    """Default to one persistent volume; allow a separate mount for bulk data."""
    data = Path(data)
    storage_directory(data)
    data = data.resolve()
    repo = Path(repository) if repository is not None else data / "repository"
    if not repo.is_absolute() or repo.is_symlink():
        raise ValueError("Invalid repository storage path")
    repo = repo.resolve()
    if repo != data / "repository" and (repo == data or repo.is_relative_to(data) or data.is_relative_to(repo)):
        raise ValueError("Repository storage overlaps application data")
    if repository is not None and not repo.is_dir():
        raise ValueError("Explicit repository storage is missing")
    storage_directory(repo, create=True)
    paths = {"config": data / "config", "bootstrap": data / "bootstrap", "state": data / "state",
             "public": repo / "public", "staging": repo / "staging", "work": repo / "work",
             "baseline": repo / "baseline"}
    for key, path in paths.items():
        storage_directory(path, create=True)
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
        if path == "/admin" or path.startswith("/admin/"):
            if self.admin is None:
                return self.simple(start, "404 Not Found", "Not found", head=method == "HEAD")
            if path == "/admin":
                return self.simple(start, "302 Found", extra=[("Location", "/admin/")], head=method == "HEAD")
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


class AdminApp:
    """The private listener has no access to the public file-serving application."""
    def __init__(self, admin):
        self.admin = admin

    def __call__(self, environ, start):
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD", "")
        if path.startswith("/admin/"):
            return self.admin(environ, start)
        if path in ("/", "/admin") and method in ("GET", "HEAD"):
            status, body, extra = "302 Found", b"", [("Location", "/admin/")]
        elif path == "/health" and method in ("GET", "HEAD"):
            status, body, extra = "200 OK", b"ok\n", []
        else:
            status, body, extra = "404 Not Found", b"Not found", []
        start(status, [("Content-Type", "text/plain; charset=utf-8"),
                       ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                       ("X-Content-Type-Options", "nosniff")] + extra)
        return [] if method == "HEAD" else [body]


def run_web():
    from waitress import create_server
    from .managed import Worker
    from .install import service_lock
    import signal
    import threading

    port = admin_port(os.environ.get("FDROID_ADMIN_PORT"))
    explicit_data = os.environ.get("FDROID_DATA_DIR")
    explicit_repository = os.environ.get("FDROID_REPOSITORY_DIR") or None
    # Explicit paths must never fall back silently, even when they are unwritable.
    data = explicit_data if explicit_data is not None else ("/data" if explicit_repository else default_data_root())
    paths = layout(data, explicit_repository)
    print(f"Storage ready; UID={os.geteuid()} GID={os.getegid()}", flush=True)
    for root in (Path(data).resolve(), paths["public"].parent):
        if persistent_mount(root) is False:
            print(f"WARNING: {root} has no detected persistent mount; data may be lost on container replacement.", flush=True)
    admin = Admin(paths["config"], paths["bootstrap"], os.environ.get("FDROID_ADMIN_USER", "admin"),
                  os.environ.get("FDROID_ADMIN_PASSWORD", ""), work=paths["work"])
    admin.isolated = port is not None
    app = WebApp(admin if port is None else None, paths["public"], Path(__file__).resolve().parents[1] / "web")
    with service_lock(paths["bootstrap"]):
        worker = Worker(admin, paths)
        admin.worker = worker
        servers = []
        # Bind every listener before starting the update worker or serving HTTP.
        def listener(application, number, threads):
            return create_server(application, host="0.0.0.0", port=number, threads=threads,
                                 channel_timeout=60, max_request_body_size=MAX_ICON_FORM if (port is None or number == port) else MAX_BODY,
                                 expose_tracebacks=False)
        threads = []
        stopped = threading.Event()
        errors = []
        def serve(server):
            try:
                server.run()
                if not stopped.is_set():
                    errors.append("HTTP listener stopped unexpectedly")
            except Exception:
                errors.append("HTTP listener failed")
            finally:
                stopped.set()
        def shutdown(signum, frame):
            stopped.set()
        previous = {}
        try:
            servers.append(listener(app, PUBLIC_PORT, 8))
            if port is not None:
                servers.append(listener(AdminApp(admin), port, 4))
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous[sig] = signal.signal(sig, shutdown)
            thread = threading.Thread(target=worker.serve, name="fdroid-updates", daemon=True)
            threads.append(thread)
            thread.start()
            for index, server in enumerate(servers):
                thread = threading.Thread(target=serve, args=(server,), name=f"fdroid-http-{index}", daemon=True)
                threads.append(thread)
                thread.start()
            print("HTTP public port 8080; admin " + (f"port {port}" if port is not None else "shared /admin/"), flush=True)
            stopped.wait()
            if errors:
                raise RuntimeError(errors[0])
        finally:
            stopped.set()
            worker.stop.set()
            worker.wake.set()
            for server in servers:
                server.close()
                server.task_dispatcher.shutdown(cancel_pending=True, timeout=1)
            for thread in threads:
                thread.join(timeout=3)
            for sig, handler in previous.items():
                signal.signal(sig, handler)

"""Serial test-only update cycles, persistent status and graceful scheduling."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import threading
import time

from .apk import atomic_json, verify_staged, VerificationError
from .config import ConfigError, load_config
from .github import GitHub, TransferError
from .repository import RepositoryError, load_test, publish_test, prune_test
from .selection import SelectionError
from .staging import stage


class SchedulerError(RuntimeError):
    """Unsafe scheduler settings or already running."""


def emit(event, **details):
    print(json.dumps(dict(timestamp=int(time.time()), event=event, **details),
                     ensure_ascii=True, sort_keys=True), flush=True)


def read_status(root):
    try:
        value = json.loads((Path(root) / "status.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def healthy(state, now=None):
    now = time.time() if now is None else now
    success, interval = state.get("last_success_at"), state.get("interval")
    if (type(success) is not int or type(interval) is not int
            or not 300 <= interval <= 604800):
        return False
    return (state.get("status") in ("success", "running")
            and 0 <= now - success <= 2 * interval + 1800)


def paths_safe(root, staging, state):
    resolved = [Path(p).resolve() for p in (root, staging, state)]
    for i, first in enumerate(resolved):
        for other in resolved[i + 1:]:
            if first == other or first.is_relative_to(other) or other.is_relative_to(first):
                raise SchedulerError("Test, staging and scheduler state directories must be separate")
    return resolved


@contextmanager
def cycle_lock(state):
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / ".cycle.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SchedulerError("Another update cycle is running") from None
        yield


def run_cycle(config, root, staging, state, interval=21600, auto_prune=False,
              stop=None, client=None):
    if type(interval) is not int or not 300 <= interval <= 604800:
        raise SchedulerError("Interval must be 300 to 604800 seconds")
    root, staging, state = paths_safe(root, staging, state)
    stop = stop or threading.Event()
    with cycle_lock(state):
        old = read_status(state)
        last_success = old.get("last_success_at")
        report = {"status": "running", "started_at": int(time.time()),
                  "last_success_at": last_success if type(last_success) is int else None,
                  "interval": interval, "applications": {}, "publication": "not_attempted",
                  "cleanup": "not_attempted"}
        def save():
            atomic_json(state / "status.json", report)

        def finish(status, reason=None):
            report["status"] = status
            report["finished_at"] = int(time.time())
            if reason:
                report["error"] = reason
            if status == "success":
                report["last_success_at"] = report["finished_at"]
            save()
            emit("cycle_finished", status=status, publication=report["publication"],
                 cleanup=report["cleanup"], reason=reason)
            return status == "success"

        save()
        emit("cycle_started", interval=interval, auto_prune=auto_prune)
        try:
            # Never auto-create keys, and require all pins before network access.
            load_test(root)
            apps = load_config(Path(config))
            if any(not app.signer_sha256 for app in apps):
                raise SchedulerError("All configured apps require independently trusted signer pins")
            github = client or GitHub(token=os.environ.get("GITHUB_TOKEN") or None)
            for app in apps:
                if stop.is_set():
                    return finish("stopped", "Shutdown requested")
                try:
                    asset = github.latest(app)
                    path, digest, reused = stage(staging, app, asset, github)
                    info = verify_staged(staging, app, asset, path, digest)
                    report["applications"][app.id] = {
                        "status": "accepted", "tag": asset.tag,
                        "version_code": info.version_code, "reused": reused}
                    emit("apk_accepted", app=app.id, version_code=info.version_code, reused=reused)
                except (SelectionError, TransferError, VerificationError, OSError) as exc:
                    # Do not log raw OSError details (paths or environment may be private).
                    reason = "I/O error" if isinstance(exc, OSError) else str(exc)
                    report["applications"][app.id] = {"status": "failed", "error": reason}
                    emit("app_failed", app=app.id, reason=reason)
                save()
            if any(v["status"] != "accepted" for v in report["applications"].values()):
                return finish("failed", "At least one application failed; publication skipped")
            if stop.is_set():
                return finish("stopped", "Shutdown requested")
            before = (root / "current").readlink() if (root / "current").is_symlink() else None
            current = publish_test(root, staging, apps, skip_unchanged=True)
            report["publication"] = "unchanged" if current.readlink() == before else "published"
            save()
            if auto_prune and not stop.is_set():
                report["cleanup"] = "running"
                save()
                plan = prune_test(root, staging, apps, apply=True)
                report["cleanup"] = "completed"
                report["removed_directories"] = len(plan)
            else:
                report["cleanup"] = "disabled" if not auto_prune else "skipped_shutdown"
            return finish("success")
        except (ConfigError, SchedulerError, RepositoryError, VerificationError, OSError) as exc:
            if report["cleanup"] == "running":
                report["cleanup"] = "failed"
            reason = "I/O error" if isinstance(exc, OSError) else str(exc)
            return finish("failed", reason)
        except Exception as exc:
            # Keep diagnostics bounded and do not expose credentials in arbitrary exceptions.
            if report["cleanup"] == "running":
                report["cleanup"] = "failed"
            return finish("failed", f"Unexpected {type(exc).__name__}")


def serve(config, root, staging, state, interval=21600, auto_prune=False):
    return serve_loop(lambda stop: run_cycle(config, root, staging, state, interval,
                                             auto_prune, stop), interval)


def serve_loop(cycle, interval, *, initial_delay=0):
    stop = threading.Event()

    def request_stop(signum, frame):
        stop.set()

    old_handlers = {sig: signal.signal(sig, request_stop)
                    for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        if initial_delay:
            emit("next_cycle", delay_seconds=initial_delay)
            stop.wait(initial_delay)
        while not stop.is_set():
            try:
                success = cycle(stop=stop)
            except (SchedulerError, OSError) as exc:
                emit("cycle_unavailable", reason=("I/O error" if isinstance(exc, OSError) else str(exc)))
                success = False
            delay = interval if success else min(interval, 3600)
            if not stop.is_set():
                emit("next_cycle", delay_seconds=delay)
                stop.wait(delay)
        emit("scheduler_stopped")
        return 0
    finally:
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)

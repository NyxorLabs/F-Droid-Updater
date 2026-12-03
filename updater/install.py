"""Explicit initial installation: never automatically replace keys or published state."""
from contextlib import contextmanager
from functools import partial
import fcntl
import os
from pathlib import Path

from .config import load_config
from .fresh import fresh_init, DEFAULT_DESCRIPTION
from .migration import disjoint, prepare
from .migrated import check_migrated, run_migrated_cycle
from .repository import RepositoryError
from .scheduler import emit, serve_loop


def fresh_install(config, root, private, public, staging, state, url, name,
                  interval=21600, *, description=DEFAULT_DESCRIPTION, icon=None, client=None):
    root, private, public, staging, state = disjoint(root, private, public, staging, state)
    for path in (private, public, staging, state):
        if not path.is_dir() or any(path.iterdir()):
            raise RepositoryError("Fresh install requires empty dedicated repository volumes")
    apps = load_config(config)
    if icon is None and ((root / "repo-icon.png").exists() or (root / "repo-icon.png").is_symlink()):
        icon = root / "repo-icon.png"
    fresh_init(root, url, name, apps, client, description=description, icon=icon)
    source = root / "initialized/legacy"
    secrets = root / "initialized/secrets"
    # If preparation or the cycle fails, keep the generated identity. Do not retry
    # fresh-install; recover explicitly using the existing signed baseline.
    prepare(source, secrets, private, public, apps)
    if not run_migrated_cycle(config, source, secrets, private, public, staging, state,
                              interval=interval, client=client):
        raise RepositoryError("Initial update failed; preserve initialized key and inspect status")
    result = check_migrated(source, secrets, private, public, apps)
    return dict(result, status="installed",
                connection=url + "?fingerprint=" + result["fingerprint"])


def ensure_installed(config, root, private, public, staging, state, url, name,
                     interval=21600, *, description=DEFAULT_DESCRIPTION, icon=None, client=None):
    """Create a fresh identity once; verify rather than reset an existing one."""
    root, private, public, staging, state = map(Path, (root, private, public, staging, state))
    if any(p.is_symlink() or not p.is_dir() for p in (root, private, public, staging, state)):
        raise RepositoryError("Create separate real storage directories before starting")
    root, private, public, staging, state = disjoint(root, private, public, staging, state)
    initialized = root / "initialized"
    if initialized.is_symlink():
        raise RepositoryError("Unsafe initialized directory")
    if not initialized.exists():
        # Existing data without its original identity must never be treated as new.
        return fresh_install(config, root, private, public, staging, state, url, name,
                             interval, description=description, icon=icon, client=client)
    source, secrets = initialized / "legacy", initialized / "secrets"
    if (not initialized.is_dir() or any(p.is_symlink() or not p.is_dir() for p in (source, secrets))):
        raise RepositoryError("Incomplete initialized repository; preserve data and recover explicitly")
    result = check_migrated(source, secrets, private, public, load_config(Path(config)))
    if url != result["repo_url"]:
        raise RepositoryError("Configured repository URL differs from initialized identity")
    return result


@contextmanager
def service_lock(root):
    """Only one automatic service may own a bootstrap directory."""
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise RepositoryError("Create a dedicated bootstrap directory first")
    fd = os.open(root / ".service.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RepositoryError("Another updater service owns this repository") from None
        yield


def serve_installed(config, root, private, public, staging, state, url, name,
                    interval=21600, *, description=DEFAULT_DESCRIPTION, icon=None,
                    auto_prune=False):
    """Normal fresh deployment entrypoint: initialize once and schedule updates."""
    with service_lock(root):
        result = ensure_installed(config, root, private, public, staging, state, url, name,
                                  interval, description=description, icon=icon)
        emit("repository_ready", status=result["status"], fingerprint=result["fingerprint"])
        source, secrets = Path(root) / "initialized/legacy", Path(root) / "initialized/secrets"
        cycle = partial(run_migrated_cycle, config, source, secrets, private, public, staging,
                        state, interval, auto_prune=auto_prune)
        # fresh_install already completed and verified the first cycle.
        return serve_loop(cycle, interval, initial_delay=interval if result["status"] == "installed" else 0)

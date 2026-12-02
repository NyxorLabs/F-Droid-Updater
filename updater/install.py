"""Explicit initial installation: never automatically replace keys or published state."""
from pathlib import Path

from .config import load_config
from .fresh import fresh_init, DEFAULT_DESCRIPTION
from .migration import disjoint, prepare
from .migrated import check_migrated, run_migrated_cycle
from .repository import RepositoryError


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

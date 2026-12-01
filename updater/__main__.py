"""Discover, stage and verify APKs; build isolated test indexes."""
import argparse
import os
from pathlib import Path
import sys

from .apk import VerificationError, inspect_apk, verify_staged
from .config import ConfigError, load_config
from .github import GitHub, TransferError
from .repository import DEFAULT_URL, RepositoryError, init_test, publish_test, prune_test
from .scheduler import SchedulerError, run_cycle, serve, read_status, healthy
from .selection import SelectionError
from .staging import stage

VERSION = Path(__file__).resolve().parents[1] / "VERSION"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION.read_text().strip())
    parser.add_argument("--config", type=Path, default=Path("/config/apps.yml"))
    parser.add_argument("--staging", type=Path, default=Path("/staging"))
    parser.add_argument("--test-root", type=Path, default=Path("/fdroid-test"))
    parser.add_argument("--test-url", default=DEFAULT_URL)
    parser.add_argument("--apply", action="store_true", help="Apply prune-test; otherwise dry run")
    parser.add_argument("--state", type=Path, default=Path("/state"))
    parser.add_argument("--interval", type=int, default=21600, help="Seconds between completed cycles")
    parser.add_argument("--auto-prune", action="store_true", help="Opt in to guarded test-only cleanup")
    parser.add_argument("command", choices=["validate", "discover", "stage", "inspect", "verify", "init-test", "publish-test", "prune-test", "cycle-test", "serve-test", "status", "health"])
    args = parser.parse_args(argv)
    if args.apply and args.command != "prune-test":
        parser.error("--apply is only valid for prune-test")
    if args.auto_prune and args.command not in ("cycle-test", "serve-test"):
        parser.error("--auto-prune is only valid for cycle-test or serve-test")
    if not 300 <= args.interval <= 604800:
        parser.error("--interval must be 300 to 604800 seconds")
    if args.command in ("status", "health"):
        import json
        state = read_status(args.state)
        if args.command == "status":
            print(json.dumps(state, indent=2, sort_keys=True))
            return 0 if state else 1
        return 0 if healthy(state) else 1
    if args.command in ("cycle-test", "serve-test"):
        try:
            if args.command == "cycle-test":
                return 0 if run_cycle(args.config, args.test_root, args.staging, args.state,
                                      args.interval, args.auto_prune) else 1
            return serve(args.config, args.test_root, args.staging, args.state,
                         args.interval, args.auto_prune)
        except (SchedulerError, OSError) as exc:
            print(f"Scheduler: {exc}", file=sys.stderr)
            return 1
    try:
        apps = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if args.command == "validate":
        print(f"Validated {len(apps)} application(s). No downloads or repository changes.")
        for app in apps:
            print(f"{app.id}: {app.repository}")
        return 0
    if args.command in ("init-test", "publish-test", "prune-test"):
        try:
            if args.command == "init-test":
                fingerprint = init_test(args.test_root, args.test_url)
                print(f"TEST repository signing fingerprint: {fingerprint}")
            elif args.command == "prune-test":
                plan = prune_test(args.test_root, args.staging, apps, apply=args.apply)
                print(f"{'Removed' if args.apply else 'Would remove'} {len(plan)} managed directories")
                for kind, path in plan:
                    print(f"  {kind}: {path}")
            else:
                path = publish_test(args.test_root, args.staging, apps)
                print(f"Signed TEST snapshot: {path} (not served by nginx)")
            return 0
        except (RepositoryError, VerificationError, OSError) as exc:
            print(f"Test repository: {exc}", file=sys.stderr)
            return 1
    client = GitHub(token=os.environ.get("GITHUB_TOKEN") or None)
    failed = False
    for app in apps:
        try:
            asset = client.latest(app)
            print(f"{app.id}: {asset.tag} | {asset.name} | {asset.size} bytes")
            if args.command in ("stage", "inspect", "verify"):
                path, digest, reused = stage(args.staging, app, asset, client)
                status = "reused" if reused else "staged"
                integrity = "upstream SHA-256 matched" if asset.digest else "local SHA-256 only"
                print(f"  {status}: {digest} ({integrity}; APK signature NOT verified)")
                if args.command == "inspect":
                    info = inspect_apk(path)
                    print(f"  {info.package} version={info.version_name} code={info.version_code}")
                    print(f"  Observed signer SHA-256: {info.signer_sha256} (NOT trusted automatically)")
                elif args.command == "verify":
                    info = verify_staged(args.staging, app, asset, path, digest)
                    print(f"  Accepted: {info.package} versionCode={info.version_code}; not published")
        except (SelectionError, TransferError, VerificationError, OSError) as exc:
            failed = True
            print(f"{app.id}: {exc}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

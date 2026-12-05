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
from .migration import audit, prepare, disjoint
from .migrated import run_migrated_cycle, check_migrated
from .cleanup import prune_migrated
from .scheduler import serve_loop
from .selection import SelectionError
from .staging import stage
from .upstream import verify_release

VERSION = Path(__file__).resolve().parents[1] / "VERSION"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION.read_text().strip())
    parser.add_argument("--config", type=Path, default=Path("/config/apps.yml"))
    parser.add_argument("--app", help="Select one configured app for discovery, staging or inspection")
    parser.add_argument("--staging", type=Path, default=Path("/staging"))
    parser.add_argument("--test-root", type=Path, default=Path("/fdroid-test"))
    parser.add_argument("--test-url", default=DEFAULT_URL)
    parser.add_argument("--apply", action="store_true", help="Apply prune-test; otherwise dry run")
    parser.add_argument("--state", type=Path, default=Path("/state"))
    parser.add_argument("--interval", type=int, default=21600, help="Seconds between completed cycles")
    parser.add_argument("--auto-prune", action="store_true", help="Opt in to guarded cleanup after a successful cycle")
    parser.add_argument("--fresh-root", type=Path, default=Path("/bootstrap"))
    parser.add_argument("--repo-url", help="New public HTTPS repository URL for fresh-init")
    parser.add_argument("--repo-name", default="F-Droid", help="Name for fresh-init")
    parser.add_argument("--repo-description", help="Description for fresh-init")
    parser.add_argument("--repo-icon", type=Path, help="PNG icon readable inside the bootstrap container")
    parser.add_argument("--legacy", type=Path, default=Path("/legacy"))
    parser.add_argument("--migration-secrets", type=Path, default=Path("/migration-secrets"))
    parser.add_argument("--migration-private", type=Path, default=Path("/migration-private"))
    parser.add_argument("--migration-public", type=Path, default=Path("/migration-public"))
    parser.add_argument("command", choices=["validate", "discover", "stage", "inspect", "verify", "init-test", "publish-test", "prune-test", "cycle-test", "serve-test", "status", "health", "migration-audit", "migration-prepare", "migration-cycle", "migration-serve", "migration-prune", "migration-check", "fresh-init", "fresh-install", "serve", "admin", "web"])
    args = parser.parse_args(argv)
    if args.app and args.command not in ("discover", "stage", "inspect", "verify"):
        parser.error("--app is only valid for discover, stage, inspect or verify")
    if args.apply and args.command not in ("prune-test", "migration-prune"):
        parser.error("--apply is only valid for prune-test or migration-prune")
    if args.auto_prune and args.command not in ("cycle-test", "serve-test", "migration-cycle", "migration-serve", "serve"):
        parser.error("--auto-prune requires a scheduler command")
    if not 300 <= args.interval <= 604800:
        parser.error("--interval must be 300 to 604800 seconds")
    if args.command == "web":
        from .webapp import run_web
        try:
            run_web()
            return 0
        except (ValueError, RepositoryError, OSError) as exc:
            if isinstance(exc, OSError):
                print(f"Web startup: I/O error (errno {exc.errno}); UID={os.geteuid()} GID={os.getegid()}. "
                      "Check storage permissions and listener ports.", file=sys.stderr)
            else:
                print(f"Web startup: {exc}", file=sys.stderr)
            return 1
    if args.command == "admin":
        from .admin import run_admin
        try:
            run_admin(args.config.parent, args.fresh_root)
            return 0
        except (ValueError, RepositoryError, OSError) as exc:
            print(f"Management startup: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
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
    if args.command in ("migration-cycle", "migration-serve"):
        from functools import partial
        cycle = partial(run_migrated_cycle, args.config, args.legacy, args.migration_secrets,
                        args.migration_private, args.migration_public, args.staging,
                        args.state, args.interval, auto_prune=args.auto_prune)
        try:
            if args.command == "migration-cycle":
                return 0 if cycle() else 1
            return serve_loop(cycle, args.interval)
        except (RepositoryError, SchedulerError, OSError) as exc:
            print(f"Preview scheduler: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
    try:
        apps = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if args.command == "serve":
        from .fresh import DEFAULT_DESCRIPTION
        from .install import serve_installed
        if not args.repo_url:
            parser.error("serve requires --repo-url")
        try:
            return serve_installed(
                args.config, args.fresh_root, args.migration_private, args.migration_public,
                args.staging, args.state, args.repo_url, args.repo_name, args.interval,
                description=(args.repo_description if args.repo_description is not None
                             else DEFAULT_DESCRIPTION), icon=args.repo_icon, auto_prune=args.auto_prune)
        except (ConfigError, RepositoryError, VerificationError, SelectionError, TransferError,
                SchedulerError, OSError) as exc:
            print(f"Repository startup: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
    if args.command == "fresh-install":
        import json
        from .fresh import DEFAULT_DESCRIPTION
        from .install import fresh_install
        if not args.repo_url:
            parser.error("fresh-install requires --repo-url")
        try:
            print(json.dumps(fresh_install(
                args.config, args.fresh_root, args.migration_private, args.migration_public,
                args.staging, args.state, args.repo_url, args.repo_name, args.interval,
                description=(args.repo_description if args.repo_description is not None
                             else DEFAULT_DESCRIPTION), icon=args.repo_icon), indent=2, sort_keys=True))
            return 0
        except (ConfigError, RepositoryError, VerificationError, SelectionError, TransferError,
                SchedulerError, OSError) as exc:
            print(f"Fresh install: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
    if args.command == "fresh-init":
        import json
        from .fresh import fresh_init, DEFAULT_DESCRIPTION
        if not args.repo_url:
            parser.error("fresh-init requires --repo-url")
        try:
            print(json.dumps(fresh_init(args.fresh_root, args.repo_url, args.repo_name, apps,
                                       description=(args.repo_description if args.repo_description is not None
                                                    else DEFAULT_DESCRIPTION), icon=args.repo_icon),
                             indent=2, sort_keys=True))
            return 0
        except (RepositoryError, VerificationError, SelectionError, TransferError, OSError) as exc:
            print(f"Fresh init: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
    if args.command == "migration-check":
        import json
        try:
            report = check_migrated(args.legacy, args.migration_secrets,
                                    args.migration_private, args.migration_public, apps)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0
        except (RepositoryError, VerificationError, OSError, TypeError, IndexError) as exc:
            print(f"Recovery check: {exc if isinstance(exc, (RepositoryError, VerificationError)) else 'Invalid data or I/O error'}", file=sys.stderr)
            return 1
    if args.command == "migration-prune":
        import json
        try:
            plan = prune_migrated(args.legacy, args.migration_secrets, args.migration_private,
                                  args.migration_public, args.staging, apps, apply=args.apply)
            print(json.dumps({"applied": args.apply, "directories": plan}, indent=2))
            return 0
        except (RepositoryError, VerificationError, OSError) as exc:
            print(f"Cleanup: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
    if args.command in ("migration-audit", "migration-prepare"):
        import json
        import tempfile
        try:
            if args.command == "migration-audit":
                source, secrets, private, public = disjoint(args.legacy, args.migration_secrets,
                    args.migration_private, args.migration_public)
                with tempfile.TemporaryDirectory() as tmp:
                    report, _, _ = audit(source, secrets, apps, Path(tmp))
            else:
                report = prepare(args.legacy, args.migration_secrets, args.migration_private,
                                 args.migration_public, apps)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0
        except (RepositoryError, VerificationError, OSError) as exc:
            print(f"Migration: {exc if not isinstance(exc, OSError) else 'I/O error'}", file=sys.stderr)
            return 1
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
    if args.app:
        apps = tuple(app for app in apps if app.id == args.app)
        if not apps:
            print("Unknown configured application ID", file=sys.stderr)
            return 2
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
                    verify_release(app, asset, path, digest, client, args.migration_secrets / "upstream")
                    info = verify_staged(args.staging, app, asset, path, digest)
                    print(f"  Accepted: {info.package} versionCode={info.version_code}; not published")
        except (SelectionError, TransferError, VerificationError, OSError) as exc:
            failed = True
            print(f"{app.id}: {exc}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

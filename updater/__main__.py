"""Discover, stage and verify APKs; build isolated test indexes."""
import argparse
import os
from pathlib import Path
import sys

from .apk import VerificationError, inspect_apk, verify_staged
from .config import ConfigError, load_config
from .github import GitHub, TransferError
from .repository import DEFAULT_URL, RepositoryError, init_test, publish_test, prune_test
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
    parser.add_argument("command", choices=["validate", "discover", "stage", "inspect", "verify", "init-test", "publish-test", "prune-test"])
    args = parser.parse_args(argv)
    if args.apply and args.command != "prune-test":
        parser.error("--apply is only valid for prune-test")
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

"""Alpha.1: validate configuration without network or repository writes."""
import argparse
from pathlib import Path
import sys

from .config import ConfigError, load_config

VERSION = Path(__file__).resolve().parents[1] / "VERSION"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION.read_text().strip())
    parser.add_argument("--config", type=Path, default=Path("/config/apps.yml"))
    parser.add_argument("command", choices=["validate"])
    args = parser.parse_args(argv)
    try:
        apps = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    print(f"Validated {len(apps)} application(s). No downloads or repository changes.")
    for app in apps:
        print(f"{app.id}: {app.repository}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

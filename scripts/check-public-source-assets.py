"""Verify anonymous access to every published source-release asset."""
import json
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO = "NyxorLabs/F-Droid-Updater"


def check_asset(asset, tag):
    name = asset["name"]
    size = asset["size"]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or not isinstance(size, int) or size <= 0:
        raise ValueError("Invalid asset metadata")
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    if asset.get("browser_download_url") != url:
        raise ValueError(f"Unexpected download URL for {name}")
    # No token, cookie, or Authorization header; standard HTTPS verification.
    for attempt in range(4):
        try:
            request = Request(url, headers={"Range": "bytes=0-0", "Accept-Encoding": "identity",
                                            "User-Agent": "FDroid-Updater-source-verification"})
            with urlopen(request, timeout=30) as response:
                if response.status == 206:
                    if response.headers.get("Content-Range") != f"bytes 0-0/{size}":
                        raise ValueError(f"Incorrect public asset range: {name}")
                elif response.status == 200:
                    # Some hosts ignore Range. Read only one byte and close.
                    if response.headers.get("Content-Length") != str(size):
                        raise ValueError(f"Incorrect public asset size: {name}")
                else:
                    raise ValueError(f"Unexpected public asset status: {name}")
                if len(response.read(1)) != 1:
                    raise ValueError(f"Empty public asset: {name}")
            print(f"Anonymous access verified: {name} ({size} bytes)", flush=True)
            return
        except HTTPError as exc:
            code = exc.code
            exc.close()
            if code not in (403, 404, 408, 429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError(f"Public download failed for {name}: HTTP {code}") from None
        except (URLError, TimeoutError, OSError):
            if attempt == 3:
                raise RuntimeError(f"Public download transport failed for {name}") from None
        time.sleep(2 ** attempt)


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: check-public-source-assets.py METADATA TAG")
    tag = sys.argv[2]
    if not re.fullmatch(r"sources-v[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[0-9]+(?:\.[0-9]+)*)?", tag):
        raise SystemExit("Invalid source release tag")
    metadata = json.loads(Path(sys.argv[1]).read_text())
    if metadata.get("tag_name") != tag or metadata.get("draft") is not False:
        raise SystemExit("Expected published source release")
    for asset in metadata["assets"]:
        check_asset(asset, tag)


if __name__ == "__main__":
    main()

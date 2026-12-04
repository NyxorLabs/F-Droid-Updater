"""Bounded CI registry retries; never retry an ambiguous push without inspection."""
import argparse
import os
import re
import subprocess
import sys
import time

DELAYS = (5, 15)
PERMANENT = re.compile(r"unauthorized|authentication required|denied|forbidden|(?:HTTP |status(?: code)?[: ]+)(?:401|403|429)\b|too many requests|toomanyrequests|certificate|x509", re.I)
TRANSIENT = re.compile(r"\bEOF\b|connection reset|connection refused|broken pipe|timed? out|timeout|temporary failure|temporarily unavailable|unexpected end of file|(?:HTTP |status(?: code)?[: ]+|response: )(?:502|503|504)\b|(?:502 Bad Gateway|503 Service Unavailable|504 Gateway Timeout)", re.I)


def transient(error):
    return not PERMANENT.search(error) and bool(TRANSIENT.search(error))


def run_docker(*args, attempts=3, stdin=None, check=True):
    for attempt in range(attempts):
        try:
            result = subprocess.run(["docker", *args], input=stdin, text=True,
                                    capture_output=True, timeout=600, check=False)
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess(["docker", *args], 124, "", "operation timed out")
        if result.returncode == 0:
            return result
        if not transient(result.stderr) or attempt + 1 == attempts:
            break
        # Do not log raw registry errors: redirected URLs may include credentials.
        print(f"Docker {args[0]}: temporary registry failure, retry {attempt+2}/{attempts}", file=sys.stderr, flush=True)
        time.sleep(DELAYS[attempt])
    if check:
        reason = "temporary registry failure" if transient(result.stderr) else "non-retryable failure"
        raise RuntimeError(f"Docker {args[0]}: {reason} (exit {result.returncode})")
    return result


def exists(image):
    result = run_docker("manifest", "inspect", image, check=False)
    if result.returncode == 0:
        return True
    error = result.stderr.lower()
    if not PERMANENT.search(error) and not transient(error) and (
            "manifest unknown" in error or "name unknown" in error or
            "no such manifest" in error or f"{image.lower()}: not found" in error):
        return False
    raise RuntimeError("Cannot establish remote version-tag state")


def verify(image, expected_id):
    run_docker("pull", image)
    actual = run_docker("image", "inspect", image, "--format", "{{.Id}}").stdout.strip()
    if actual != expected_id:
        raise ValueError("Existing remote version differs from tested image ID; refusing overwrite")


def publish_version(image, expected_id):
    if not re.fullmatch(r"ghcr\.io/nyxorlabs/f-droid-updater:[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[0-9]+(?:\.[0-9]+)*)?", image):
        raise ValueError("Expected explicit F-Droid Updater version tag")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_id):
        raise ValueError("Expected tested image ID")
    local = run_docker("image", "inspect", image, "--format", "{{.Id}}").stdout.strip()
    if local != expected_id:
        raise ValueError("Local image differs from tested image ID")
    for attempt in range(3):
        if exists(image):
            print("Version tag already exists; verifying it without overwriting.")
            verify(image, expected_id)
            return
        result = run_docker("push", image, attempts=1, check=False)
        if result.returncode == 0:
            verify(image, expected_id)
            return
        if not transient(result.stderr):
            raise RuntimeError("Version push failed without a retryable network error")
        if attempt < 2:
            print("Version push interrupted; checking remote state before another attempt.", flush=True)
            time.sleep(DELAYS[attempt])
    # Last interrupted push might actually have committed the manifest.
    if exists(image):
        verify(image, expected_id)
        return
    raise RuntimeError("Version push exhausted retry budget; tag not confirmed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("login")
    publish = sub.add_parser("publish")
    publish.add_argument("image")
    publish.add_argument("expected_id")
    args = parser.parse_args()
    if args.action == "login":
        # Token is never passed in arguments or echoed in diagnostics.
        token = os.environ.get("GHCR_TOKEN")
        if not token:
            raise ValueError("Missing GHCR_TOKEN")
        run_docker("login", "ghcr.io", "-u", os.environ["GITHUB_ACTOR"],
                   "--password-stdin", stdin=token + "\n")
        print("GHCR login succeeded")
    else:
        publish_version(args.image, args.expected_id)


if __name__ == "__main__":
    main()

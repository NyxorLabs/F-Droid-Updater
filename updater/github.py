"""GitHub release discovery and bounded HTTPS transfers."""
from dataclasses import dataclass, replace
import http.client
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .selection import select_asset, release_matches
from .config import TAG_PATTERN, validate_release_policy

MAX_APK_BYTES = 2 * 1024**3
MAX_JSON_BYTES = 8 * 1024**2
CHUNK = 1024 * 1024


class TransferError(RuntimeError):
    """Safe diagnostic without URLs, response bodies or credentials."""


def allowed_url(url, hosts):
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and parts.hostname in hosts
                and parts.port in (None, 443) and parts.username is None
                and parts.password is None and not parts.fragment)
    except (ValueError, TypeError):
        return False


class SafeRedirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl, self.hosts):
            raise TransferError("Rejected redirect outside approved HTTPS hosts")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            redirected.remove_header("Authorization")
            redirected.remove_header("Cookie")
        return redirected


@dataclass(frozen=True)
class Asset:
    id: int
    name: str
    size: int
    digest: str | None
    url: str
    tag: str
    repository: str


class GitHub:
    def __init__(self, token=None, timeout=30, attempts=3, sleep=time.sleep,
                 api_opener=None, download_opener=None):
        self.token = token
        self.timeout = timeout
        self.attempts = attempts
        self.sleep = sleep
        self.api = api_opener or build_opener(SafeRedirect({"api.github.com"}))
        self.downloads = download_opener or build_opener(SafeRedirect({
            "github.com", "release-assets.githubusercontent.com",
            "objects.githubusercontent.com", "github-releases.githubusercontent.com"
        }))

    def retry(self, action):
        for attempt in range(self.attempts):
            delay = 2 ** attempt
            try:
                return action()
            except HTTPError as exc:
                code = exc.code
                limited = code == 429 or (code == 403 and (
                    exc.headers.get("X-RateLimit-Remaining") == "0"
                    or exc.headers.get("Retry-After") is not None))
                retry_after = exc.headers.get("Retry-After", "")
                exc.close()
                if limited:
                    # Do not hammer exhausted GitHub quotas; the caller can retry later.
                    suffix = f"; retry after {retry_after} seconds" if retry_after.isdigit() else ""
                    raise TransferError("GitHub rate limit reached" + suffix) from None
                if code not in (408, 500, 502, 503, 504):
                    raise TransferError(f"GitHub HTTP {code}") from None
                failure = f"GitHub HTTP {code}"
            except (URLError, OSError, http.client.HTTPException):
                failure = "Network or I/O error"
            if attempt + 1 == self.attempts:
                raise TransferError(f"{failure} after {self.attempts} attempts") from None
            self.sleep(delay)
        raise TransferError("No transfer attempts configured")

    def release_json(self, repository, suffix):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository):
            raise TransferError("Invalid GitHub repository")
        url = f"https://api.github.com/repos/{repository}/releases{suffix}"

        def request():
            req = Request(url, headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "NyxorLabs-F-Droid-Updater",
            })
            if self.token:
                req.add_unredirected_header("Authorization", f"Bearer {self.token}")
            with self.api.open(req, timeout=self.timeout) as response:
                raw = response.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise TransferError("GitHub response too large")
            try:
                release = json.loads(raw)
            except (ValueError, UnicodeError):
                raise TransferError("Invalid GitHub release JSON") from None
            return release

        return self.retry(request)

    def release(self, repository, tag=None):
        if tag is not None and (not isinstance(tag, str) or not re.fullmatch(TAG_PATTERN, tag)):
            raise TransferError("Invalid release tag")
        suffix = "/latest" if tag is None else "/tags/" + quote(tag, safe="")
        release = self.release_json(repository, suffix)
        if not isinstance(release, dict) or (tag is not None and release.get("tag_name") != tag):
            raise TransferError("Invalid GitHub release object")
        return release

    def releases(self, repository, page=1):
        if type(page) is not int or not 1 <= page <= 10000:
            raise TransferError("Invalid release page")
        releases = self.release_json(repository, f"?per_page=20&page={page}")
        if (not isinstance(releases, list) or len(releases) > 20
                or any(not isinstance(item, dict) for item in releases)):
            raise TransferError("Invalid GitHub release list")
        return releases

    def source_release(self, app):
        return self.release_for_channel(app.repository, app.release_channel, app.release_tag)

    def release_for_channel(self, repository, channel, tag=""):
        validate_release_policy(channel, tag)
        if channel == "stable":
            return self.release(repository)
        if channel == "fixed":
            return self.release(repository, tag)
        # GitHub's published release list order, not lexicographic tag order.
        # Bound automatic scans; never silently switch to a different channel.
        for page in range(1, 21):
            items = self.releases(repository, page)
            for item in items:
                if release_matches(channel, tag, item):
                    return item
            if len(items) < 20:
                break
        raise TransferError("No published release in the selected channel within the search limit")

    def latest(self, app):
        release = self.source_release(app)
        return self.make_asset(app.repository, release, select_asset(app, release))

    def latest_variants(self, app):
        release = self.source_release(app)
        assets = [self.make_asset(app.repository, release,
                                  select_asset(replace(app, asset_pattern=pattern, extra_patterns=()), release))
                  for pattern in app.patterns]
        if len({asset.id for asset in assets}) != len(assets):
            raise TransferError("APK variant filters match the same release asset")
        return assets

    def make_asset(self, repository, release, asset):
        tag = release.get("tag_name")
        name, size, asset_id = asset["name"], asset.get("size"), asset.get("id")
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}", tag):
            raise TransferError("Unsupported release tag")
        if type(size) is not int or not 0 < size <= MAX_APK_BYTES:
            raise TransferError("Invalid or oversized APK")
        if type(asset_id) is not int or asset_id <= 0 or asset.get("state") != "uploaded":
            raise TransferError("Invalid or incomplete release asset")
        digest = asset.get("digest")
        if digest is not None and (not isinstance(digest, str)
                                   or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
            raise TransferError("Unsupported asset digest")
        # Construct rather than trust a URL supplied in JSON. No API token on APK requests.
        url = f"https://github.com/{repository}/releases/download/{quote(tag, safe='')}/{quote(name, safe='')}"
        return Asset(asset_id, name, size, digest[7:].lower() if digest else None,
                     url, tag, repository)

    def list_apks(self, repository, tag=None, *, channel="stable"):
        if tag is not None:
            channel = "fixed"
        release = self.release_for_channel(repository, channel, tag or "")
        if not release_matches(channel, tag or "", release):
            raise TransferError("Only stable published releases are supported" if channel == "stable"
                                else "Release does not match the configured channel or tag")
        items = release.get("assets")
        if not isinstance(items, list):
            raise TransferError("Release has no asset list")
        assets = [self.make_asset(repository, release, item) for item in items
                  if isinstance(item, dict) and isinstance(item.get("name"), str)
                  and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk", item["name"])]
        if not assets or len(assets) > 100 or len({a.id for a in assets}) != len(assets):
            raise TransferError("No APKs or ambiguous release assets")
        return assets

    def transfer(self, asset, write):
        if not allowed_url(asset.url, {"github.com"}):
            raise TransferError("Invalid APK download URL")
        req = Request(asset.url, headers={"User-Agent": "NyxorLabs-F-Droid-Updater",
                                         "Accept-Encoding": "identity"})
        with self.downloads.open(req, timeout=self.timeout) as response:
            if response.status != 200:
                raise TransferError("Unexpected APK response status")
            length = response.headers.get("Content-Length")
            if length is not None and (not length.isdecimal() or int(length) != asset.size):
                raise TransferError("APK Content-Length mismatch")
            total = 0
            while chunk := response.read(CHUNK):
                total += len(chunk)
                if total > asset.size:
                    raise TransferError("APK exceeds expected size")
                write(chunk)
            if total != asset.size:
                raise TransferError("Incomplete APK download")


    def detached_signature(self, asset):
        # The APK URL was constructed from the selected repository, release tag
        # and asset name. Never use a signature URL supplied by release text.
        if not allowed_url(asset.url, {"github.com"}) or not asset.name.endswith(".apk"):
            raise TransferError("Invalid detached signature source")
        limit = 65536
        url = asset.url + ".sig"
        def request():
            req = Request(url, headers={"User-Agent": "NyxorLabs-F-Droid-Updater",
                                        "Accept-Encoding": "identity"})
            with self.downloads.open(req, timeout=self.timeout) as response:
                if response.status != 200:
                    raise TransferError("Unexpected detached signature response")
                raw = response.read(limit + 1)
                if not 0 < len(raw) <= limit:
                    raise TransferError("Invalid or oversized detached signature")
                return raw
        return self.retry(request)

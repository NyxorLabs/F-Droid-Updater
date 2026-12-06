from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request

from updater.config import load_config
from updater.github import GitHub, SafeRedirect, TransferError, Asset
from updater.staging import stage

APP = load_config(Path(__file__).resolve().parents[1] / "apps.example.yml")[1]
DATA = b"example apk payload"
DIGEST = hashlib.sha256(DATA).hexdigest()


class Response(io.BytesIO):
    status = 200

    def __init__(self, body, headers=None):
        super().__init__(body)
        self.headers = headers or {}


class Opener:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def release(**changes):
    asset = dict(id=17, name="Lagrange-2.2.0.apk", size=len(DATA),
                 digest="sha256:" + DIGEST, state="uploaded")
    asset.update(changes)
    return Response(json.dumps(dict(draft=False, prerelease=False,
                                    tag_name="v2.2.0", assets=[asset])).encode())


def client(api=None, downloads=None):
    return GitHub(token="test-token", api_opener=api, download_opener=downloads,
                  sleep=lambda _: None)


def asset(digest=DIGEST):
    return Asset(17, "Lagrange-2.2.0.apk", len(DATA), digest,
                 "https://github.com/van-geaux/lagrange-reader/releases/download/v2.2.0/Lagrange-2.2.0.apk",
                 "v2.2.0", APP.repository)


class GitHubTests(unittest.TestCase):
    def test_discovery_and_token_isolation(self):
        api = Opener(release(browser_download_url="https://evil.invalid"))
        downloads = Opener(Response(DATA))
        github = client(api, downloads)
        selected = github.latest(APP)
        self.assertEqual(selected, asset())
        self.assertEqual(api.requests[0].get_header("Authorization"), "Bearer test-token")
        chunks = []
        github.transfer(selected, chunks.append)
        self.assertEqual(b"".join(chunks), DATA)
        self.assertIsNone(downloads.requests[0].get_header("Authorization"))

    def test_latest_variants_uses_one_release_and_distinct_assets(self):
        app = replace(APP, asset_pattern=r"app-[0-9.]+-arm64\.apk",
                      extra_patterns=(r"app-[0-9.]+-x86\.apk",))
        payload = {"draft": False, "prerelease": False, "tag_name": "v1.0", "assets": [
            {"id": 17, "name": "app-1.0-arm64.apk", "size": len(DATA), "state": "uploaded"},
            {"id": 18, "name": "app-1.0-x86.apk", "size": len(DATA), "state": "uploaded"}]}
        api = Opener(Response(json.dumps(payload).encode()))
        self.assertEqual([a.id for a in client(api).latest_variants(app)], [17, 18])
        self.assertEqual(len(api.requests), 1)
        overlap = replace(app, extra_patterns=(r"app-1\.0-arm64\.apk",))
        with self.assertRaisesRegex(TransferError, "same release asset"):
            client(Opener(Response(json.dumps(payload).encode()))).latest_variants(overlap)

    def test_missing_digest(self):
        self.assertIsNone(client(Opener(release(digest=None))).latest(APP).digest)

    def test_bad_metadata(self):
        for changes in (dict(size=0), dict(size=True), dict(digest="md5:bad"),
                        dict(id=False), dict(state="new")):
            with self.subTest(changes=changes), self.assertRaises(TransferError):
                client(Opener(release(**changes))).latest(APP)

    def test_retry_server_error(self):
        error = HTTPError("https://api.github.com", 503, "", {}, io.BytesIO())
        api = Opener(error, release())
        self.assertEqual(client(api).latest(APP), asset())
        self.assertEqual(len(api.requests), 2)

    def test_rate_limit_stops(self):
        error = HTTPError("https://api.github.com", 403, "",
                          {"X-RateLimit-Remaining": "0"}, io.BytesIO())
        api = Opener(error)
        with self.assertRaisesRegex(TransferError, "rate limit"):
            client(api).latest(APP)
        self.assertEqual(len(api.requests), 1)

    def test_redirect_rejects_untrusted_hosts(self):
        redirect = SafeRedirect({"github.com"})
        for url in ["http://github.com/file", "https://evil.invalid/file",
                    "https://github.com:444/file", "https://user@github.com/file"]:
            with self.subTest(url=url), self.assertRaises(TransferError):
                redirect.redirect_request(Request("https://github.com/a"), None,
                                          302, "", {}, url)

    def test_bad_length(self):
        for response in (Response(DATA[:-1]), Response(DATA + b"x"),
                         Response(DATA, {"Content-Length": "1"})):
            with self.assertRaises(TransferError):
                client(downloads=Opener(response)).transfer(asset(), lambda _: None)


class StagingTests(unittest.TestCase):
    def test_stage_reuse_and_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Opener(Response(DATA), Response(DATA))
            github = client(downloads=downloads)
            path, digest, reused = stage(tmp, APP, asset(), github)
            self.assertEqual((digest, reused), (DIGEST, False))
            self.assertEqual(path.read_bytes(), DATA)
            self.assertTrue(stage(tmp, APP, asset(), github)[2])
            self.assertEqual(len(downloads.requests), 1)
            path.write_bytes(b"x" * len(DATA))
            self.assertFalse(stage(tmp, APP, asset(), github)[2])
            self.assertEqual(path.read_bytes(), DATA)
            self.assertEqual(len(downloads.requests), 2)
            receipt = json.loads((path.parent / "receipt.json").read_text())
            self.assertFalse(receipt["apk_signature_verified"])

    def test_digest_mismatch_and_short_download_leave_no_apk(self):
        for data in (b"x" * len(DATA), DATA[:-1]):
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(TransferError):
                    stage(tmp, APP, asset(), client(downloads=Opener(Response(data))))
                self.assertEqual(list(Path(tmp).rglob("*.apk")), [])
                self.assertEqual(list(Path(tmp).rglob(".download-*")), [])

    def test_local_storage_error_is_not_retried_as_network_failure(self):
        import errno
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Opener(Response(DATA), Response(DATA))
            github = client(downloads=downloads)
            with patch("updater.staging.os.fsync", side_effect=OSError(errno.ENOSPC, "disk full")):
                with self.assertRaises(OSError) as failure:
                    stage(tmp, APP, asset(), github)
            self.assertEqual(failure.exception.errno, errno.ENOSPC)
            self.assertEqual(len(downloads.requests), 1)
            self.assertEqual(list(Path(tmp).rglob("*.apk")), [])
            self.assertEqual(list(Path(tmp).rglob(".download-*")), [])

    def test_network_io_error_still_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Opener(OSError("connection reset"), Response(DATA))
            path, digest, reused = stage(tmp, APP, asset(), client(downloads=downloads))
            self.assertEqual((digest, reused), (DIGEST, False))
            self.assertEqual(path.read_bytes(), DATA)
            self.assertEqual(len(downloads.requests), 2)

    def test_without_upstream_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, digest, _ = stage(tmp, APP, asset(None),
                                    client(downloads=Opener(Response(DATA))))
            self.assertEqual(digest, DIGEST)
            self.assertIsNone(json.loads((path.parent / "receipt.json").read_text())["upstream_sha256"])

    def test_changed_release_digest_does_not_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            github = client(downloads=Opener(Response(DATA), Response(DATA)))
            stage(tmp, APP, asset(), github)
            with self.assertRaises(TransferError):
                stage(tmp, APP, asset("0" * 64), github)
            self.assertEqual(len(github.downloads.requests), 2)


class DownloadProgressTests(unittest.TestCase):
    def test_progress_reports_start_and_end(self):
        with tempfile.TemporaryDirectory() as directory:
            events = []
            stage(Path(directory), APP, asset(), client(downloads=Opener(Response(DATA))),
                  progress=lambda received, total: events.append((received, total)))
            self.assertEqual(events[0], (0, len(DATA)))
            self.assertEqual(events[-1], (len(DATA), len(DATA)))


class ReleaseChannelTests(unittest.TestCase):
    def item(self, tag, *, pre=False, draft=False):
        result = json.loads(release().read())
        result.update(tag_name=tag, prerelease=pre, draft=draft)
        return result

    def test_channels_and_draft_exclusion(self):
        releases = [self.item("v3.0", draft=True), self.item("v2.4", pre=True),
                    self.item("v2.3")]
        for channel in ("all", "prerelease"):
            api = Opener(Response(json.dumps(releases).encode()))
            selected = client(api).latest(replace(APP, release_channel=channel))
            self.assertEqual(selected.tag, "v2.4")
            self.assertIn("per_page=20&page=1", api.requests[0].full_url)
        api = Opener(Response(json.dumps(releases[-1]).encode()))
        self.assertEqual(client(api).latest(APP).tag, "v2.3")
        self.assertTrue(api.requests[0].full_url.endswith("/latest"))

    def test_fixed_tag_and_pre_release_picker(self):
        item = self.item("v2.4", pre=True)
        for action in (lambda gh: gh.latest(replace(APP, release_channel="fixed", release_tag="v2.4")),
                       lambda gh: gh.list_apks(APP.repository, "v2.4")[0]):
            api = Opener(Response(json.dumps(item).encode()))
            self.assertEqual(action(client(api)).tag, "v2.4")
            self.assertTrue(api.requests[0].full_url.endswith("/tags/v2.4"))
        with self.assertRaises(TransferError):
            client(Opener(Response(json.dumps(self.item("v2.4", draft=True)).encode()))).list_apks(APP.repository, "v2.4")

    def test_namespaced_tag_encodes_once_and_preserves_original(self):
        tag = "android/beta/v1.3.0+build.4"
        item = self.item(tag, pre=True)
        item["assets"][0]["browser_download_url"] = "https://evil.invalid/not-the-apk"
        api = Opener(Response(json.dumps(item).encode()))
        downloads = Opener(Response(DATA), Response(b"fixture signature"))
        gh = client(api, downloads)
        app = replace(APP, release_channel="fixed", release_tag=tag)
        selected = gh.latest(app)
        self.assertEqual(selected.tag, tag)
        self.assertEqual(api.requests[0].full_url,
            f"https://api.github.com/repos/{APP.repository}/releases/tags/android%2Fbeta%2Fv1.3.0%2Bbuild.4")
        expected_url = f"https://github.com/{APP.repository}/releases/download/android%2Fbeta%2Fv1.3.0%2Bbuild.4/{selected.name}"
        self.assertEqual(selected.url, expected_url)
        with tempfile.TemporaryDirectory() as tmp:
            path, digest, reused = stage(tmp, app, selected, gh)
            self.assertEqual(path.read_bytes(), DATA)
            self.assertEqual((digest, reused), (DIGEST, False))
            self.assertEqual(json.loads((path.parent / "receipt.json").read_text())["tag"], tag)
        self.assertEqual(gh.detached_signature(selected), b"fixture signature")
        self.assertEqual([r.full_url for r in downloads.requests], [expected_url, expected_url + ".sig"])
        self.assertTrue(all(r.get_header("Authorization") is None for r in downloads.requests))

    def test_namespaced_tag_automatic_channels_and_picker(self):
        tag = "android/releases/v2.0.0"
        for channel in ("stable", "all", "prerelease", "fixed"):
            with self.subTest(channel=channel):
                item = self.item(tag, pre=channel != "stable")
                body = [item] if channel in ("all", "prerelease") else item
                app = replace(APP, release_channel=channel, release_tag=tag if channel == "fixed" else "")
                self.assertEqual(client(Opener(Response(json.dumps(body).encode()))).latest(app).tag, tag)
                kwargs = {"tag": tag} if channel == "fixed" else {"channel": channel}
                self.assertEqual(client(Opener(Response(json.dumps(body).encode()))).list_apks(APP.repository, **kwargs)[0].tag, tag)

    def test_invalid_or_mismatched_release_tag_rejected(self):
        for tag in ("../v1", "release//v1", "release/../v1", "release%2Fv1",
                    "release/v1?x=1", "release/v1#x", "release/v1.lock"):
            with self.subTest(tag=tag):
                api = Opener()
                with self.assertRaises(TransferError):
                    client(api).release(APP.repository, tag)
                self.assertEqual(api.requests, [])
                with self.assertRaises(TransferError):
                    client(Opener(Response(json.dumps(self.item(tag)).encode()))).latest(APP)
        api = Opener(Response(json.dumps(self.item("other/v1")).encode()))
        with self.assertRaisesRegex(TransferError, "Invalid GitHub release object"):
            client(api).release(APP.repository, "release/v1")

    def test_prerelease_pagination_and_no_fallback_to_stable(self):
        api = Opener(Response(json.dumps([self.item("v2.3")] * 20).encode()),
                     Response(json.dumps([self.item("v2.2", pre=True)]).encode()))
        self.assertEqual(client(api).latest(replace(APP, release_channel="prerelease")).tag, "v2.2")
        self.assertIn("page=2", api.requests[1].full_url)
        with self.assertRaisesRegex(TransferError, "No published release"):
            client(Opener(Response(json.dumps([self.item("v2.3")]).encode()))).latest(
                replace(APP, release_channel="prerelease"))


    def test_discovery_uses_same_automatic_channel_as_updates(self):
        items = [self.item("v2.4", pre=True), self.item("v2.3")]
        for channel in ("all", "prerelease"):
            api = Opener(Response(json.dumps(items).encode()))
            assets = client(api).list_apks(APP.repository, channel=channel)
            self.assertEqual(assets[0].tag, "v2.4")
            self.assertIn("per_page=20&page=1", api.requests[0].full_url)
        api = Opener(Response(json.dumps(items[-1]).encode()))
        self.assertEqual(client(api).list_apks(APP.repository)[0].tag, "v2.3")
        self.assertTrue(api.requests[0].full_url.endswith("/latest"))

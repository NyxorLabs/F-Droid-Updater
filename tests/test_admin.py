import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from updater.github import Asset
from updater.config import App
from updater.apk import ApkInfo
from urllib.parse import urlencode

from updater.admin import Admin, MAX_BODY
from updater.config import load_config


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.config, self.bootstrap = base / "config", base / "bootstrap"
        self.config.mkdir()
        self.bootstrap.mkdir()
        self.password = "Local-Test1!"
        self.app = Admin(self.config, self.bootstrap, "admin", self.password)
        self.auth = "Basic " + base64.b64encode(("admin:" + self.password).encode()).decode()
        self.values = {"url": "https://fdroid.example.org/fdroid/repo", "name": "Test <name>",
                       "description": "Original APKs", "interval": "300", "csrf": self.app.csrf}

    def request(self, path="/admin/", method="GET", auth=True, values=None, content_type="application/x-www-form-urlencoded", headers=None):
        data = urlencode(values or {}, doseq=True).encode()
        env = {"PATH_INFO": path, "REQUEST_METHOD": method, "CONTENT_LENGTH": str(len(data)),
               "CONTENT_TYPE": content_type, "wsgi.input": io.BytesIO(data)}
        env.update(headers or {})
        if auth:
            env["HTTP_AUTHORIZATION"] = self.auth if auth is True else auth
        result = {}
        def start(status, headers):
            result.update(status=status, headers=dict(headers))
        body = b"".join(self.app(env, start)).decode()
        return result["status"].split()[0], result["headers"], body

    def save(self, values=None, auth=True):
        return self.request("/admin/settings", "POST", auth, values or self.values)

    def test_repository_icon_upload_preview_reset(self):
        from PIL import Image
        from updater.repo_icon import icon_bytes, MAX_ICON
        def upload(payload, csrf=None, auth=True):
            token = self.app.csrf if csrf is None else csrf
            data = (b'--BoundaryTest\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n'
                    + token.encode() + b'\r\n--BoundaryTest\r\n'
                    b'Content-Disposition: form-data; name="icon"; filename="test.png"\r\n'
                    b'Content-Type: image/png\r\n\r\n' + payload + b'\r\n--BoundaryTest--\r\n')
            return self.request("/admin/icon/upload", "POST", auth=auth,
                content_type="multipart/form-data; boundary=BoundaryTest",
                headers={"CONTENT_LENGTH": str(len(data)), "wsgi.input": io.BytesIO(data)})[0]
        default = icon_bytes(self.config)
        stream = io.BytesIO()
        Image.new("RGBA", (640, 320), (12, 34, 56, 128)).save(stream, format="PNG")
        png = stream.getvalue()
        self.assertIn('enctype="multipart/form-data"', self.request()[2])
        self.assertIn('img-src \'self\'', self.request()[1]["Content-Security-Policy"])
        self.assertEqual(upload(png, auth=False), "401")
        self.assertEqual(upload(png, csrf="wrong"), "403")
        self.assertEqual(upload(b"not PNG"), "400")
        self.assertEqual(upload(b"x" * (MAX_ICON + 1)), "400")
        self.assertEqual(icon_bytes(self.config), default)
        self.assertEqual(upload(png), "303")
        saved = icon_bytes(self.config)
        with Image.open(io.BytesIO(saved)) as image:
            self.assertEqual(image.size, (512, 256))
            # LANCZOS resizing of RGBA uses premultiplied alpha, so RGB
            # rounding may differ by one or two units across Pillow versions.
            pixel = image.getpixel((1, 1))
            self.assertEqual(pixel[3], 128)
            self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(pixel[:3], (12, 34, 56))))
        self.assertEqual(upload(b"bad"), "400")
        self.assertEqual(icon_bytes(self.config), saved)
        env = {"PATH_INFO": "/admin/icon.png", "REQUEST_METHOD": "GET",
               "HTTP_AUTHORIZATION": self.auth}
        result = {}
        def start(status, headers):
            result.update(status=status, headers=dict(headers))
        self.assertEqual(b"".join(self.app(env, start)), saved)
        self.assertEqual(result["headers"]["Content-Type"], "image/png")
        self.assertEqual(result["headers"]["Cache-Control"], "no-store")
        self.assertEqual(self.request("/admin/icon.png", auth=False)[0], "401")
        self.assertEqual(self.request("/admin/icon/reset", "POST",
                         values={"csrf": "wrong"})[0], "403")
        self.assertEqual(self.request("/admin/icon/reset", "POST",
                         values={"csrf": self.app.csrf})[0], "303")
        self.assertEqual(icon_bytes(self.config), default)

    def test_empty_storage_health_and_authentication(self):
        self.assertEqual(self.request("/health", auth=False)[0], "200")
        self.assertEqual(self.request(auth=False)[0], "401")
        self.assertEqual(self.request(auth="Basic !!!")[0], "401")
        self.assertEqual(self.request(auth="Basic Zm9vOmJhcg==")[0], "401")
        code, headers, body = self.request()
        self.assertEqual(code, "200")
        self.assertIn("Not configured", body)
        self.assertIn("Source code (GPL-3.0-only)", body)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertFalse((self.bootstrap / "initialized").exists())
        self.assertFalse(self.app.path.exists())

    def test_authentication_gate_runs_before_verifier_and_expires(self):
        peer = {"REMOTE_ADDR": "192.0.2.10"}
        with patch("updater.admin.time.monotonic", return_value=100) as clock, \
                patch.object(self.app, "authorized", wraps=self.app.authorized) as verify:
            for _ in range(25):
                self.assertEqual(self.request(auth=False, headers=peer)[0], "401")
            verify.assert_not_called()
            for _ in range(19):
                self.assertEqual(self.request(auth="Basic Zm9vOmJhcg==", headers=peer)[0], "401")
            self.assertEqual(self.request(headers=peer)[0], "200")
            self.assertEqual(self.request(auth="Basic Zm9vOmJhcg==", headers=peer)[0], "401")
            self.assertEqual(verify.call_count, 21)
            for i in range(10):
                spoof = dict(peer, HTTP_X_FORWARDED_FOR=f"198.51.100.{i}",
                             HTTP_X_REAL_IP=f"198.51.100.{i}", HTTP_FORWARDED=f"for=198.51.100.{i}")
                code, headers, _ = self.request(auth="Basic Zm9vOmJhcg==", headers=spoof)
                self.assertEqual((code, headers["Retry-After"]), ("429", "60"))
                self.assertNotIn("WWW-Authenticate", headers)
            self.assertEqual(self.request(headers=peer)[0], "429")
            self.assertEqual(verify.call_count, 21)
            self.assertEqual(self.request("/health", auth=False, headers=peer)[0], "200")
            self.assertEqual(self.request(headers={"REMOTE_ADDR": "192.0.2.11"})[0], "200")
            self.assertEqual(verify.call_count, 22)
            clock.return_value = 159.5
            code, headers, _ = self.request(headers=peer)
            self.assertEqual((code, headers["Retry-After"]), ("429", "1"))
            self.assertEqual(verify.call_count, 22)
            clock.return_value = 160
            self.assertEqual(self.request(headers=peer)[0], "200")
            self.assertEqual(verify.call_count, 23)
            self.assertNotIn(peer["REMOTE_ADDR"], self.app.failed_auth)

    def test_authentication_global_limit_bounds_distributed_guesses(self):
        with patch("updater.admin.time.monotonic", return_value=100) as clock, \
                patch.object(self.app, "authorized", wraps=self.app.authorized) as verify:
            for i in range(200):
                self.assertEqual(self.request(auth="Basic Zm9vOmJhcg==",
                                 headers={"REMOTE_ADDR": f"192.0.2.{i+1}"})[0], "401")
            self.assertEqual(verify.call_count, 200)
            for i in range(10):
                self.assertEqual(self.request(headers={"REMOTE_ADDR": f"198.51.100.{i+1}"})[0], "429")
            self.assertEqual(verify.call_count, 200)
            self.assertEqual(len(self.app.failed_auth), 200)
            clock.return_value = 160
            self.assertEqual(self.request(headers={"REMOTE_ADDR": "198.51.100.1"})[0], "200")
            self.assertEqual(verify.call_count, 201)
            self.assertEqual(self.app.failed_auth, {})

    def test_concurrent_authentication_cannot_exceed_peer_budget(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(8)
        def attempt(_):
            barrier.wait(timeout=10)
            return self.request(auth="Basic Zm9vOmJhcg==", headers={"REMOTE_ADDR": "192.0.2.10"})[0]
        with patch("updater.admin.time.monotonic", return_value=100), \
                patch.object(self.app, "authorized", wraps=self.app.authorized) as verify:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(attempt, range(40)))
            self.assertEqual(results.count("401"), 20)
            self.assertEqual(results.count("429"), 20)
            self.assertEqual(verify.call_count, 20)

    def test_save_and_restart(self):
        self.assertEqual(self.save()[0], "303")
        self.assertEqual(self.app.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(self.app.path.read_text())["interval"], 300)
        self.app = Admin(self.config, self.bootstrap, "admin", self.password)
        self.assertIn("Test &lt;name&gt;", self.request()[2])
        self.assertFalse((self.bootstrap / "initialized").exists())

    def test_invalid_or_unauthenticated_writes_do_not_persist(self):
        self.assertEqual(self.save(auth=False)[0], "401")
        self.assertEqual(self.save(dict(self.values, csrf="wrong"))[0], "403")
        self.assertEqual(self.save(dict(self.values, url="http://example.org/repo"))[0], "400")
        self.assertEqual(self.save(dict(self.values, interval="0"))[0], "400")
        self.assertFalse(self.app.path.exists())

    def test_identity_locks_settings(self):
        self.assertEqual(self.save()[0], "303")
        before = self.app.path.read_bytes()
        (self.bootstrap / "initialized").mkdir()
        self.assertEqual(self.save(dict(self.values, name="changed"))[0], "409")
        self.assertEqual(self.app.path.read_bytes(), before)

    def test_unknown_routes_and_bad_forms(self):
        self.assertEqual(self.request("/admin/secrets")[0], "404")
        self.assertEqual(self.request("/admin/settings")[0], "405")
        self.assertEqual(self.save(dict(self.values, extra="x"))[0], "400")
        self.assertEqual(self.request("/admin/settings", "POST", values=self.values,
                                      content_type="application/json")[0], "415")
        self.assertEqual(self.save(dict(self.values, name="x" * MAX_BODY))[0], "400")

    def test_invalid_storage_or_password(self):
        with self.assertRaises(ValueError):
            Admin(self.config, self.bootstrap, "admin", "")
        self.app.path.write_text("invalid")
        with self.assertRaises(ValueError):
            Admin(self.config, self.bootstrap, "admin", self.password)


    def source_values(self, **changes):
        return dict({"csrf": self.app.csrf, "original": "", "id": "org.example.app",
                     "repository": "https://github.com/example/app/releases",
                     "asset_pattern": r".*\.apk$", "keep_versions": "3",
                     "signer_sha256": "a" * 64, "gpg_fingerprint": ""}, **changes)

    def source_save(self, **changes):
        return self.request("/admin/sources/save", "POST", values=self.source_values(**changes))

    def test_source_crud_and_restart(self):
        self.assertEqual(self.source_save()[0], "303")
        path = self.config / "apps.yml"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(load_config(path)[0].repository, "example/app")
        self.app = Admin(self.config, self.bootstrap, "admin", self.password)
        self.assertIn("org.example.app", self.request()[2])
        self.assertEqual(self.source_save(original="org.example.app", keep_versions="5")[0], "303")
        self.assertEqual(load_config(path)[0].keep_versions, 5)
        self.assertEqual(self.request("/admin/sources/delete", "POST", values={
            "csrf": self.app.csrf, "id": "org.example.app"})[0], "303")
        self.assertEqual(self.app.sources.read(), ())

    def test_source_validation_and_permissions(self):
        self.assertEqual(self.request("/admin/sources/save", "POST", auth=False, values=self.source_values())[0], "401")
        self.assertEqual(self.source_save(csrf="wrong")[0], "403")
        self.assertEqual(self.source_save(repository="https://example.net/a/b")[0], "400")
        self.assertEqual(self.source_save(signer_sha256="")[0], "400")
        self.assertEqual(self.source_save(asset_pattern="[")[0], "400")
        self.assertEqual(self.source_save(id="com.v2ray.ang.fdroid", gpg_fingerprint="invalid")[0], "400")
        self.assertEqual(self.source_save()[0], "303")
        before = self.app.sources.path.read_bytes()
        self.assertEqual(self.source_save()[0], "400")
        self.assertEqual(self.source_save(original="org.missing.app")[0], "400")
        (self.bootstrap / "initialized").mkdir()
        self.assertEqual(self.source_save(original="org.example.app", keep_versions="2")[0], "409")
        self.assertEqual(self.request("/admin/sources/delete", "POST", values={
            "csrf": self.app.csrf, "id": "org.example.app"})[0], "409")
        self.assertEqual(self.app.sources.path.read_bytes(), before)


    def mocked_inspection(self, app):
        def inspect(client, assets, ids, work, keep, *, evidence):
            for asset in assets:
                if asset.id in ids:
                    evidence.append((asset.name, asset.tag,
                                     ApkInfo(app.id, 32, "1.0", app.signer_sha256), "b"*64))
            return [app]
        return inspect

    def confirm_review(self, fingerprint="a"*64, **overrides):
        ticket = next(reversed(self.app.reviews))
        values = {"csrf": self.app.csrf, "ticket": ticket, "fingerprint": fingerprint,
                  "confirm": "yes",
                  "filter": [p for app in self.app.reviews[ticket][1] for p in app.patterns]}
        values.update(overrides)
        return self.request("/admin/discover/confirm", "POST", values=values)

    def test_discovery_uses_server_side_asset_selection(self):
        assets = [Asset(17, "app-1.0-arm64.apk", 1024, None, "", "v1.0", "example/app"),
                  Asset(18, "app-1.0-x86.apk", 1024, None, "", "v1.0", "example/app")]
        with patch.object(self.app.github, "list_apks", return_value=assets) as lookup:
            code, _, body = self.request("/admin/discover", "POST", values={
                "csrf": self.app.csrf, "repository": "https://github.com/example/app"})
            self.assertEqual(code, "200")
            self.assertIn("app-1.0-arm64.apk", body)
            lookup.assert_called_once_with("example/app")
        ticket, = self.app.discovery
        app = App("org.example.app", "example/app", r"app-[0-9.]+-arm64\.apk", 3, "a"*64)
        with patch("updater.admin.inspect_selected", side_effect=self.mocked_inspection(app)) as inspect:
            code, _, body = self.request("/admin/discover/add", "POST", values={
                "csrf": self.app.csrf, "ticket": ticket, "asset": "17", "keep_versions": "3"})
            self.assertEqual(code, "200")
            inspect.assert_called_once()
            self.assertEqual(inspect.call_args.args, (self.app.github, assets, {17}, self.app.work, 3))
            self.assertIn('id="certificate-review"', body)
            self.assertIn("a"*64, body)
            self.assertIn("b"*64, body)
            self.assertIn("versionCode: 32", body)
            self.assertIn("app-1.0-arm64.apk", body)
            self.assertIn('name="filter"', body)
            self.assertFalse(self.app.sources.path.exists())
            self.assertNotIn(ticket, self.app.discovery)
            review_ticket = next(iter(self.app.reviews))
            self.assertNotEqual(review_ticket, ticket)
            self.assertEqual(self.confirm_review("c"*64)[0], "400")
            self.assertEqual(self.confirm_review(confirm="no")[0], "400")
            self.assertEqual(self.confirm_review(csrf="wrong")[0], "403")
            self.assertEqual(self.confirm_review(asset="18")[0], "400")
            self.assertEqual(self.confirm_review(release_channel="all")[0], "400")
            self.assertEqual(self.confirm_review(ticket=ticket)[0], "400")
            self.assertEqual(self.confirm_review(filter=[])[0], "400")
            self.assertEqual(self.confirm_review(filter="[")[0], "400")
            self.assertEqual(self.confirm_review(filter=r".*\.apk")[0], "400")
            self.assertEqual(self.confirm_review(filter=r"app-1\.0-x86\.apk")[0], "400")
            self.assertFalse(self.app.sources.path.exists())
            edited = r"app-[0-9.]+-arm64[.]apk"
            self.assertEqual(self.confirm_review(":".join(["AA"]*32), filter=edited)[0], "303")
            from dataclasses import replace
            app = replace(app, asset_pattern=edited)
            self.assertEqual(inspect.call_count, 1)
        self.assertEqual(load_config(self.config / "apps.yml"), (app,))
        self.assertNotIn(review_ticket, self.app.reviews)
        self.assertEqual(self.request("/admin/discover/confirm", "POST", values={
            "csrf": self.app.csrf, "ticket": review_ticket, "fingerprint": "a"*64,
            "confirm": "yes"})[0], "400")

    def test_certificate_review_expiry_and_existing_signer_conflict(self):
        assets = [Asset(17, "app-1.0.apk", 1024, None, "", "v1.0", "example/app")]
        app = App("org.example.app", "example/app", r"app-[0-9.]+\.apk", 3, "a"*64)
        def review():
            with patch.object(self.app.github, "list_apks", return_value=assets):
                self.assertEqual(self.request("/admin/discover", "POST", values={
                    "csrf": self.app.csrf, "repository": "example/app"})[0], "200")
            ticket = next(reversed(self.app.discovery))
            with patch("updater.admin.inspect_selected", side_effect=self.mocked_inspection(app)):
                self.assertEqual(self.request("/admin/discover/add", "POST", values={
                    "csrf": self.app.csrf, "ticket": ticket, "asset": "17", "keep_versions": "3"})[0], "200")
            return next(reversed(self.app.reviews))
        ticket = review()
        stored = self.app.reviews[ticket]
        self.app.reviews[ticket] = (stored[0]-901, *stored[1:])
        self.assertEqual(self.confirm_review()[0], "400")
        self.assertFalse(self.app.sources.path.exists())
        from dataclasses import replace
        self.app.sources.add_discovered([replace(app, signer_sha256="c"*64)])
        before = self.app.sources.path.read_bytes()
        review()
        self.assertEqual(self.confirm_review()[0], "400")
        self.assertEqual(self.app.sources.path.read_bytes(), before)

    def test_certificate_review_requires_all_package_fingerprints(self):
        first = App("org.example.app", "example/app", r"first\.apk", 3, "a"*64)
        second = App("org.example.other", "example/app", r"other\.apk", 3, "c"*64)
        import time
        self.app.reviews["review"] = (
            time.monotonic(), (first, second),
            (("first.apk", "v1", ApkInfo(first.id, 1, "1", first.signer_sha256), "b"*64),
             ("other.apk", "v1", ApkInfo(second.id, 1, "1", second.signer_sha256), "d"*64)), True,
            ("first.apk", "other.apk"))
        self.assertEqual(self.confirm_review()[0], "400")
        self.assertEqual(self.confirm_review(["c"*64, "a"*64])[0], "400")
        self.assertFalse(self.app.sources.path.exists())
        self.assertEqual(self.confirm_review(["a"*64, "c"*64])[0], "303")
        self.assertEqual(self.app.sources.read(), (first, second))

    def test_discovery_rejects_untrusted_repository_and_expired_ticket(self):
        with patch.object(self.app.github, "list_apks") as lookup:
            self.assertEqual(self.request("/admin/discover", "POST", values={
                "csrf": self.app.csrf, "repository": "https://example.net/app"})[0], "400")
            lookup.assert_not_called()
        self.assertEqual(self.request("/admin/discover/add", "POST", values={
            "csrf": self.app.csrf, "ticket": "missing", "asset": "17", "keep_versions": "3"})[0], "400")
        self.assertEqual(self.app.sources.read(), ())


    def test_enable_scheduler_requires_configuration_and_persists(self):
        from updater.managed import Worker
        state = self.config.parent / "state"
        state.mkdir()
        worker = Worker(self.app, {"bootstrap": self.bootstrap, "state": state})
        self.app.worker = worker
        self.assertIn("Start automatic updates", self.request()[2])
        form = {"csrf": self.app.csrf}
        self.assertEqual(self.request("/admin/update", "POST", auth=False, values=form)[0], "401")
        self.assertEqual(self.request("/admin/update", "POST", values={"csrf": "wrong"})[0], "403")
        self.assertEqual(self.request("/admin/update", "POST", values=form)[0], "400")
        self.assertEqual(self.save()[0], "303")
        self.assertEqual(self.source_save()[0], "303")
        self.assertEqual(self.request("/admin/update", "POST", values=form)[0], "303")
        self.assertTrue(worker.enabled())
        self.assertTrue(worker.wake.is_set())
        self.assertIn("Check updates now", self.request()[2])
        self.assertEqual(self.source_save(original="org.example.app", keep_versions="5")[0], "303")
        self.assertEqual(self.source_save(original="org.example.app", signer_sha256="b"*64)[0], "400")
        self.assertEqual(self.save(dict(self.values, interval="600"))[0], "303")
        self.assertEqual(self.save(dict(self.values, url="https://other.example/repo"))[0], "400")
        self.assertEqual(self.request("/admin/sources/toggle", "POST", values={
            "csrf": self.app.csrf, "id": "org.example.app"})[0], "303")
        self.assertFalse(self.app.sources.read()[0].enabled)
        self.assertEqual(self.source_save(id="org.example.second")[0], "303")
        replacement = Admin(self.config, self.bootstrap, "admin", self.password)
        replacement.worker = Worker(replacement, {"bootstrap": self.bootstrap, "state": state})
        self.assertTrue(replacement.worker.enabled())
        self.assertTrue(replacement.identity_exists())


    def test_general_settings_without_filter_preserve_current_slot(self):
        self.assertEqual(self.source_save()[0], "303")
        initial, = self.app.sources.read()
        # Simulate an existing source settings page opened before a variant edit.
        values = self.source_values(original=initial.id, keep_versions="5")
        del values["asset_pattern"]
        self.app.sources.manage_variant(initial.id, 1, "save", pattern=r"new-[0-9]+\.apk")
        self.assertEqual(self.request("/admin/sources/save", "POST", values=values)[0], "303")
        saved, = self.app.sources.read()
        self.assertEqual(saved.asset_pattern, r"new-[0-9]+\.apk")
        self.assertEqual(saved.keep_versions, 5)
        body = self.request()[2]
        # Only the manual new-source form still has asset_pattern.
        self.assertEqual(body.count('name="asset_pattern"'), 1)
        self.assertIn('name="pattern" value="new-[0-9]+\\.apk"', body)
        self.assertIn('id="description-help"', body)
        values["original"] = ""
        self.assertEqual(self.request("/admin/sources/save", "POST", values=values)[0], "400")
        self.assertEqual(self.app.sources.read(), (saved,))

    def test_variant_management_preserves_slots_and_source_policy(self):
        from dataclasses import replace
        self.assertEqual(self.source_save(asset_pattern=r"primary-.*\.apk")[0], "303")
        initial, = self.app.sources.read()
        app = replace(initial, extra_patterns=(r"secondary-.*\.apk", r"third-.*\.apk"))
        self.app.sources.write([app])
        def change(slot, action, **fields):
            return self.request("/admin/sources/variant", "POST", values=dict(
                {"csrf": self.app.csrf, "id": app.id, "slot": str(slot), "action": action}, **fields))[0]
        self.assertEqual(change(2, "pause", csrf="wrong"), "403")
        self.assertEqual(change(9, "pause"), "400")
        self.assertEqual(change(2, "remove"), "400")
        self.assertEqual(change(2, "remove", confirm="no"), "400")
        self.assertEqual(change(2, "save", pattern=app.asset_pattern), "400")
        self.assertEqual(change(2, "save", pattern="["), "400")
        self.assertEqual(self.app.sources.read(), (app,))
        self.assertEqual(change(2, "pause"), "303")
        self.assertEqual(change(3, "remove", confirm="yes"), "303")
        self.assertEqual(change(2, "save", pattern=r"secondary-[0-9]+\.apk"), "303")
        saved, = self.app.sources.read()
        self.assertEqual(saved.patterns, (app.asset_pattern, r"secondary-[0-9]+\.apk", app.patterns[2]))
        self.assertEqual(saved.paused_variants, (2,))
        self.assertEqual(saved.removed_variants, (3,))
        self.assertEqual(saved.signer_sha256, app.signer_sha256)
        self.app = Admin(self.config, self.bootstrap, "admin", self.password)
        self.assertEqual(self.source_save(original=app.id, asset_pattern=app.asset_pattern, keep_versions="5")[0], "303")
        self.app.sources.add_discovered([replace(initial, asset_pattern=r"fourth-.*\.apk")])
        saved, = self.app.sources.read()
        self.assertEqual(saved.patterns[:3], (app.asset_pattern, r"secondary-[0-9]+\.apk", app.patterns[2]))
        self.assertEqual(saved.paused_variants, (2,))
        self.assertEqual(saved.removed_variants, (3,))
        self.assertEqual(saved.keep_versions, 5)
        self.assertIn('action="/admin/sources/variant"', self.request()[2])
        self.assertIn("Вариант удалён", self.request(headers={"HTTP_ACCEPT_LANGUAGE": "ru"})[2])
        self.assertEqual(change(2, "resume"), "303")
        self.assertEqual(change(3, "restore"), "303")
        restored, = self.app.sources.read()
        self.assertEqual(restored.paused_variants, ())
        self.assertEqual(restored.removed_variants, ())
        self.assertEqual(restored.patterns, saved.patterns)

    def test_append_discovered_variants_without_resetting_primary(self):
        from dataclasses import replace
        from updater.config import ConfigError
        self.assertEqual(self.source_save()[0], "303")
        initial = self.app.sources.read()[0]
        additional = replace(initial, asset_pattern=r"extra-.*\.apk", keep_versions=10)
        self.app.sources.add_discovered([additional])
        result = self.app.sources.read()[0]
        self.assertEqual(result.asset_pattern, initial.asset_pattern)
        self.assertEqual(result.extra_patterns, (additional.asset_pattern,))
        self.assertEqual(result.keep_versions, initial.keep_versions)
        self.app.sources.add_discovered([additional])
        self.assertEqual(self.app.sources.read()[0], result)
        with self.assertRaises(ConfigError):
            self.app.sources.add_discovered([replace(additional, signer_sha256="b"*64)])
        self.assertEqual(self.app.sources.read()[0], result)
        self.assertEqual(self.source_save(original=initial.id, keep_versions="5")[0], "303")
        self.assertEqual(self.app.sources.read()[0].extra_patterns, result.extra_patterns)


    def test_remove_and_restore_published_source(self):
        from updater.managed import Worker
        state = self.config.parent / "state"
        state.mkdir()
        self.app.worker = Worker(self.app, {"bootstrap": self.bootstrap, "state": state})
        self.assertEqual(self.save()[0], "303")
        self.assertEqual(self.source_save()[0], "303")
        self.assertEqual(self.request("/admin/update", "POST", values={"csrf": self.app.csrf})[0], "303")
        form = {"csrf": self.app.csrf, "id": "org.example.app", "confirm": "no"}
        self.assertEqual(self.request("/admin/sources/remove", "POST", values=form)[0], "400")
        self.assertEqual(self.request("/admin/sources/remove", "POST", values=dict(form, confirm="yes"))[0], "303")
        removed = self.app.sources.read()[0]
        self.assertTrue(removed.removed)
        self.assertFalse(removed.enabled)
        self.assertEqual(removed.signer_sha256, "a"*64)
        self.assertEqual(self.request("/admin/sources/restore", "POST", values={
            "csrf": self.app.csrf, "id": removed.id})[0], "303")
        self.assertFalse(self.app.sources.read()[0].removed)
        self.assertTrue(self.app.sources.read()[0].enabled)


    def test_password_policy(self):
        for password in ("Test1!", "Test1_", "Test1-", "Test1@"):
            self.assertIsInstance(Admin(self.config, self.bootstrap, "admin", password), Admin)
        for password in ("Te1!", "test1!", "TEST1!", "Test!!", "Test12", "Test1?", "Test1!\n", "T1!" + "a"*126):
            with self.subTest(password=password), self.assertRaises(ValueError):
                Admin(self.config, self.bootstrap, "admin", password)

    def test_admin_language_selection_cookie_and_post(self):
        code, headers, body = self.request(headers={"HTTP_ACCEPT_LANGUAGE": "ru-RU,ru;q=0.9,en;q=0.8"})
        self.assertEqual(code, "200")
        self.assertEqual(headers["Content-Language"], "ru")
        self.assertIn('<html lang="ru">', body)
        self.assertIn("Настройки репозитория", body)
        self.assertIn("Найти APK", body)
        self.assertIn("Сохранить настройки", body)
        code, headers, body = self.request(headers={"QUERY_STRING": "lang=en", "HTTP_ACCEPT_LANGUAGE": "ru"})
        self.assertIn("fdroid_admin_lang=en", headers["Set-Cookie"])
        self.assertIn("Repository settings", body)
        self.assertIn('lang="en"', body)
        headers = {"HTTP_COOKIE": "fdroid_admin_lang=ru", "HTTP_ACCEPT_LANGUAGE": "en"}
        self.assertIn("Настройки репозитория", self.request(headers=headers)[2])
        result = self.request("/admin/settings", "POST", values=dict(self.values, interval="0"), headers=headers)
        self.assertEqual(result[0], "400")
        self.assertIn("Интервал должен составлять", result[2])
        self.assertEqual(self.request("/admin/settings", "POST", values=self.values, headers=headers)[0], "303")
        self.assertIn("Test &lt;name&gt;", self.request(headers=headers)[2])
        self.assertIn("Repository settings", self.request()[2])


    def test_navigation_and_mobile_apk_picker(self):
        for lang, label in (("ru", "Приложения и источники"), ("en", "Applications and sources")):
            headers = {"HTTP_ACCEPT_LANGUAGE": lang}
            _, _, body = self.request(headers=headers)
            self.assertIn(f'href="#source-workflow">{label}</a>', body)
            self.assertIn('href="#repository-status"', body)
            self.assertIn('href="#repository-settings"', body)
            self.assertIn('href="#configured-sources"', body)
            self.assertLess(body.index('id="source-discovery"'), body.index('id="configured-sources"'))
            name = "sample-" + "longfilename"*14 + "-arm64.apk"
            assets = [Asset(17, name, 1048576, None, "", "v1", "example/app")]
            with patch.object(self.app.github, "list_apks", return_value=assets):
                code, _, body = self.request("/admin/discover", "POST", values={
                    "csrf": self.app.csrf, "repository": "example/app"}, headers=headers)
            self.assertEqual(code, "200")
            self.assertIn('class="apk-choice"', body)
            self.assertIn(f'<span>{name}<small>1.0 {"МиБ" if lang == "ru" else "MiB"}</small>', body)
            self.assertIn('href="/admin/#source-workflow"', body)
            self.assertIn("overflow-wrap:anywhere", body)

    def test_localized_diagnostics_keep_original_identifiers(self):
        from updater.github import TransferError
        from updater.admin_i18n import LANG, error
        token = LANG.set("ru")
        try:
            self.assertEqual(error("GitHub HTTP 503 after 3 attempts"), "GitHub HTTP 503; попыток: 3")
            self.assertEqual(error("GitHub rate limit reached; retry after 60 seconds"),
                             "Достигнут лимит запросов GitHub; повтор через 60 сек.")
            self.assertEqual(error("App 2: invalid regular expression"),
                             "Приложение 2: некорректное регулярное выражение")
            self.assertEqual(error("org.example.app#2: published version floor violated"),
                             "org.example.app#2: нарушена минимальная допустимая опубликованная версия")
            self.assertEqual(error("aapt rejected APK (exit 1)"), "aapt: APK отклонён (код завершения 1)")
        finally:
            LANG.reset(token)
        self.assertEqual(error("App 2: invalid regular expression"), "App 2: invalid regular expression")
        with patch.object(self.app.github, "list_apks", side_effect=TransferError("Unsupported release tag")):
            code, _, body = self.request("/admin/discover", "POST", values={
                "csrf": self.app.csrf, "repository": "example/app"},
                headers={"HTTP_ACCEPT_LANGUAGE": "ru"})
        self.assertEqual(code, "400")
        self.assertIn("Неподдерживаемый тег релиза", body)
        self.assertNotIn("Технические подробности: Unsupported release tag", body)

    def test_variant_conflict_preserves_picker_and_selected_assets(self):
        from updater.discover import VariantConflict
        assets = [Asset(17, "reader-arm.apk", 1024, None, "", "v2", "example/reader"),
                  Asset(18, "reader-x86.apk", 1024, None, "", "v2", "example/reader"),
                  Asset(19, "reader.apk", 1024, None, "", "v2", "example/reader")]
        headers = {"HTTP_ACCEPT_LANGUAGE": "ru"}
        with patch.object(self.app.github, "list_apks", return_value=assets):
            self.assertEqual(self.request("/admin/discover", "POST", values={
                "csrf": self.app.csrf, "repository": "example/reader"}, headers=headers)[0], "200")
        ticket, = self.app.discovery
        form = {"csrf": self.app.csrf, "ticket": ticket, "asset": ["17", "18"], "keep_versions": "5"}
        with patch("updater.admin.inspect_selected", side_effect=VariantConflict(
                "org.example.reader", 32, assets[0].name, assets[1].name)):
            code, response_headers, body = self.request("/admin/discover/add", "POST", values=form, headers=headers)
        self.assertEqual(code, "400")
        self.assertIn('role="alert"', body)
        self.assertIn("versionCode=32: reader-arm.apk, reader-x86.apk", body)
        self.assertIn('value="17" checked', body)
        self.assertIn('value="18" checked', body)
        self.assertIn('value="19">', body)
        self.assertIn("универсальный APK", body)
        self.assertIn(ticket, self.app.discovery)
        self.assertEqual(self.app.sources.read(), ())
        empty = dict(form)
        del empty["asset"]
        code, _, body = self.request("/admin/discover/add", "POST", values=empty, headers=headers)
        self.assertEqual(code, "400")
        self.assertIn("Выберите хотя бы один APK", body)
        self.assertIn('id="release-picker"', body)

    def test_admin_progress_script_has_exact_csp_hash(self):
        import hashlib
        import re
        code, headers, body = self.request(headers={"HTTP_ACCEPT_LANGUAGE": "ru"})
        self.assertEqual(code, "200")
        script, = re.findall(r"<script>(.*?)</script>", body, re.S)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", headers["Content-Security-Policy"])
        self.assertIn("cursor:pointer", body)
        self.assertIn("Проверка выбранных APK", body)


    def test_public_server_url_expansion_and_legacy_urls(self):
        from updater.admin import public_repository_url, server_url_for_display
        for entered, expected in (
                ("https://fdroid.example.org", "https://fdroid.example.org/fdroid/repo"),
                ("https://fdroid.example.org/", "https://fdroid.example.org/fdroid/repo"),
                (" https://fdroid.example.org:443/ ", "https://fdroid.example.org:443/fdroid/repo"),
                ("https://fdroid.example.org/fdroid/repo", "https://fdroid.example.org/fdroid/repo"),
                ("https://fdroid.example.org/repo", "https://fdroid.example.org/repo")):
            with self.subTest(entered=entered):
                self.assertEqual(public_repository_url(entered), expected)
                self.assertEqual(self.save(dict(self.values, url=entered))[0], "303")
                self.assertEqual(self.app.read()["url"], expected)
                shown = server_url_for_display(expected)
                self.assertEqual(public_repository_url(shown), expected)
                self.assertIn('value="' + shown + '"', self.request()[2])

    def test_public_server_url_invalid_values_do_not_persist(self):
        for url in ("http://example.org", "example.org", "https://", "https://a.example/path",
                    "https://a.example/?", "https://a.example/#", "https://u@a.example",
                    "https://a.example:8080", "https://a.example:bad", "https://a.example/repo/",
                    "https://a.example/fdroid/repo?fingerprint=123", "https://a.example/a\\b",
                    "https://a.ex ample", "https://a.example/\t"):
            # Leading/trailing whitespace is deliberately accepted by the form.
            if url.endswith("\t"):
                url = "https://a.exam\tple"
            with self.subTest(url=url):
                self.assertEqual(self.save(dict(self.values, url=url))[0], "400")
                self.assertFalse(self.app.path.exists())

    def test_activated_repository_accepts_short_form_without_url_change(self):
        from updater.managed import Worker
        state = self.config.parent / "state"
        state.mkdir()
        self.app.worker = Worker(self.app, {"bootstrap": self.bootstrap, "state": state})
        self.assertEqual(self.save()[0], "303")
        self.assertEqual(self.source_save()[0], "303")
        self.assertEqual(self.request("/admin/update", "POST", values={"csrf": self.app.csrf})[0], "303")
        before = self.app.read()["url"]
        self.assertEqual(self.save(dict(self.values, url="https://fdroid.example.org", name="New name"))[0], "303")
        self.assertEqual(self.app.read()["url"], before)
        self.assertEqual(self.save(dict(self.values, url="https://other.example"))[0], "400")
        self.assertEqual(self.app.read()["url"], before)
        body = self.request()[2]
        from html.parser import HTMLParser
        class InputFields(HTMLParser):
            def __init__(self):
                super().__init__()
                self.fields = []
            def handle_starttag(self, tag, attrs):
                if tag == "input":
                    self.fields.append(dict(attrs))
        parser = InputFields()
        parser.feed(body)
        url_fields = [field for field in parser.fields if field.get("id") == "url"]
        self.assertEqual(len(url_fields), 1)
        self.assertEqual(url_fields[0]["value"], "https://fdroid.example.org")
        self.assertNotIn("readonly", url_fields[0])
        self.assertNotIn("disabled", url_fields[0])
        self.assertTrue(any(field.get("name") == "confirm_url" for field in parser.fields))
        for name in ("id", "signer_sha256"):
            self.assertTrue(any(field.get("name") == name and "readonly" in field
                                for field in parser.fields))
        self.app.worker.wake.clear()
        self.assertEqual(self.save(dict(self.values, url="https://other.example",
                                        confirm_url="no"))[0], "400")
        self.assertEqual(self.app.read()["url"], before)
        self.assertEqual(self.save(dict(self.values, url="https://other.example",
                                        confirm_url="yes", csrf="wrong"))[0], "403")
        self.assertEqual(self.save(dict(self.values, url="https://other.example",
                                        confirm_url="yes"))[0], "303")
        self.assertEqual(self.app.read()["url"], "https://other.example/fdroid/repo")
        self.assertTrue(self.app.worker.wake.is_set())

    def test_legacy_repo_path_unchanged_after_activation(self):
        from updater.managed import Worker
        state = self.config.parent / "state"
        state.mkdir()
        self.app.worker = Worker(self.app, {"bootstrap": self.bootstrap, "state": state})
        legacy = "https://fdroid.example.org/repo"
        self.assertEqual(self.save(dict(self.values, url=legacy))[0], "303")
        self.assertEqual(self.source_save()[0], "303")
        self.assertEqual(self.request("/admin/update", "POST", values={"csrf": self.app.csrf})[0], "303")
        self.assertIn('value="' + legacy + '"', self.request()[2])
        self.assertEqual(self.save(dict(self.values, url=legacy, name="Legacy"))[0], "303")
        self.assertEqual(self.save(dict(self.values, url="https://fdroid.example.org"))[0], "400")
        self.assertEqual(self.app.read()["url"], legacy)


    def test_live_status_requires_auth_and_localizes_progress(self):
        from unittest.mock import Mock
        worker = Mock()
        worker.enabled.return_value = True
        worker.status.return_value = {"status": "running", "phase": "downloading",
            "applications": {"org.example.app": {"status": "downloading", "asset": "example.apk",
                "slot": 2, "slots": 5, "received": 1048576, "total": 2097152}}}
        self.app.worker = worker
        self.assertEqual(self.request("/admin/status", auth=False)[0], "401")
        self.assertEqual(self.request("/admin/status", "POST")[0], "405")
        code, _, body = self.request("/admin/status", headers={"HTTP_ACCEPT_LANGUAGE": "ru"})
        self.assertEqual(code, "200")
        self.assertIn("Скачивание APK", body)
        self.assertIn("example.apk (2/5)", body)
        self.assertIn("1.0 / 2.0 МиБ (50%)", body)


    def test_history_picker_and_fixed_tag_persistence(self):
        releases = [{"tag_name": "2.4.4", "draft": False, "prerelease": True,
                     "published_at": "2026-12-02T06:43:34Z", "assets": [{"name": "app.apk"}]},
                    {"tag_name": "hidden", "draft": True, "prerelease": True,
                     "assets": [{"name": "app.apk"}]}]
        form = {"csrf": self.app.csrf, "repository": "https://github.com/example/app/releases"}
        with patch.object(self.app.github, "releases", return_value=releases) as lookup:
            code, _, body = self.request("/admin/discover", "POST", values=dict(form, page="1"))
            self.assertEqual(code, "200")
            self.assertIn("2.4.4", body)
            self.assertIn("Pre-release", body)
            self.assertNotIn('value="hidden"', body)
            lookup.assert_called_once_with("example/app", 1)
        assets = [Asset(17, "app-2.4.4.apk", 1024, None, "", "2.4.4", "example/app")]
        with patch.object(self.app.github, "list_apks", return_value=assets) as lookup:
            code, _, body = self.request("/admin/discover", "POST", values=dict(form, tag="2.4.4"))
            self.assertEqual(code, "200")
            self.assertIn('name="release_channel" value="fixed"', body)
            lookup.assert_called_once_with("example/app", "2.4.4")
        ticket, = self.app.discovery
        app = App("org.example.app", "example/app", r"app-[0-9.]+\.apk", 3, "a"*64)
        with patch("updater.admin.inspect_selected", side_effect=self.mocked_inspection(app)):
            self.assertEqual(self.request("/admin/discover/add", "POST", values={
                "csrf": self.app.csrf, "ticket": ticket, "asset": "17", "keep_versions": "3",
                "release_channel": "fixed"})[0], "200")
        self.assertEqual(self.confirm_review()[0], "303")
        saved = self.app.sources.read()[0]
        self.assertEqual((saved.release_channel, saved.release_tag), ("fixed", "2.4.4"))
        self.assertEqual(self.source_save(original=saved.id, release_channel="all", release_tag="2.4.4")[0], "303")
        saved = self.app.sources.read()[0]
        self.assertEqual((saved.release_channel, saved.release_tag), ("all", ""))

    def test_namespaced_release_history_and_confirmation(self):
        tag = "android/beta/v1.3.0"
        bad_tag = "android/../v1"
        releases = [{"tag_name": value, "draft": False, "prerelease": True,
                     "assets": [{"name": "app.apk"}]} for value in (tag, bad_tag)]
        form = {"csrf": self.app.csrf, "repository": "example/app"}
        with patch.object(self.app.github, "releases", return_value=releases):
            code, _, body = self.request("/admin/discover", "POST", values=dict(form, page="1"))
            self.assertEqual(code, "200")
            self.assertIn(f'name="tag" value="{tag}"', body)
            self.assertNotIn(bad_tag, body)
        assets = [Asset(17, "app-1.3.0.apk", 1024, None, "", tag, "example/app")]
        with patch.object(self.app.github, "list_apks", return_value=assets) as lookup:
            self.assertEqual(self.request("/admin/discover", "POST", values=dict(form, tag=bad_tag))[0], "400")
            lookup.assert_not_called()
            self.assertEqual(self.request("/admin/discover", "POST", values=dict(form, tag=tag))[0], "200")
            lookup.assert_called_once_with("example/app", tag)
        ticket, = self.app.discovery
        app = App("org.example.app", "example/app", r"app-[0-9.]+\.apk", 3, "a"*64)
        with patch("updater.admin.inspect_selected", side_effect=self.mocked_inspection(app)):
            self.assertEqual(self.request("/admin/discover/add", "POST", values={
                "csrf": self.app.csrf, "ticket": ticket, "asset": "17", "keep_versions": "3",
                "release_channel": "fixed"})[0], "200")
        self.assertEqual(self.confirm_review()[0], "303")
        saved, = self.app.sources.read()
        self.assertEqual((saved.release_channel, saved.release_tag), ("fixed", tag))
        self.assertEqual(self.source_save(original=saved.id, release_channel="fixed",
                                          release_tag="android/v1.4.0")[0], "303")
        self.assertEqual(self.app.sources.read()[0].release_tag, "android/v1.4.0")
        before = self.app.sources.path.read_bytes()
        self.assertEqual(self.source_save(original=saved.id, release_channel="fixed",
                                          release_tag=bad_tag)[0], "400")
        self.assertEqual(self.app.sources.path.read_bytes(), before)

    def test_channel_validation_and_backward_compatible_source_edit(self):
        self.assertEqual(self.source_save(release_channel="fixed", release_tag="")[0], "400")
        self.assertEqual(self.source_save(release_channel="unknown")[0], "400")
        self.assertEqual(self.source_save(release_channel="prerelease")[0], "303")
        self.assertEqual(self.source_save(original="org.example.app", keep_versions="5")[0], "303")
        self.assertEqual(self.app.sources.read()[0].release_channel, "prerelease")


    def test_channel_first_discovery_form_and_automatic_selection(self):
        code, _, body = self.request()
        self.assertEqual(code, "200")
        self.assertIn('id="source-discovery"', body)
        self.assertIn('value="stable" selected', body)
        self.assertIn('value="all"', body)
        self.assertNotIn('name="page" value="1"', body)
        form = {"csrf": self.app.csrf, "repository": "https://github.com/example/app/releases"}
        assets = [Asset(17, "app-2.4.4.apk", 1024, None, "", "2.4.4", "example/app")]
        for channel in ("all", "prerelease"):
            with patch.object(self.app.github, "list_apks", return_value=assets) as lookup:
                code, _, body = self.request("/admin/discover", "POST", values=dict(form, release_channel=channel))
                self.assertEqual(code, "200")
                self.assertIn("app-2.4.4.apk", body)
                self.assertIn(f'name="release_channel" value="{channel}"', body)
                lookup.assert_called_once_with("example/app", channel=channel)
        ticket = next(reversed(self.app.discovery))
        add = {"csrf": self.app.csrf, "ticket": ticket, "asset": "17", "keep_versions": "3"}
        app = App("org.example.app", "example/app", r"app-[0-9.]+\.apk", 3, "a"*64)
        with patch("updater.admin.inspect_selected", side_effect=self.mocked_inspection(app)) as inspect:
            self.assertEqual(self.request("/admin/discover/add", "POST", values=dict(add, release_channel="stable"))[0], "400")
            inspect.assert_not_called()
            self.assertEqual(self.request("/admin/discover/add", "POST", values=dict(add, release_channel="prerelease"))[0], "200")
        self.assertEqual(self.confirm_review()[0], "303")
        saved = self.app.sources.read()[0]
        self.assertEqual((saved.release_channel, saved.release_tag), ("prerelease", ""))

    def test_fixed_channel_opens_optional_history(self):
        form = {"csrf": self.app.csrf, "repository": "example/app", "release_channel": "fixed"}
        with patch.object(self.app.github, "releases", return_value=[]) as lookup:
            code, _, body = self.request("/admin/discover", "POST", values=form)
            self.assertEqual(code, "200")
            self.assertIn("Release history", body)
            lookup.assert_called_once_with("example/app", 1)
        self.assertEqual(self.request("/admin/discover", "POST", values=dict(form, page="1"))[0], "400")


    def test_release_channel_display_labels(self):
        for lang, all_label, pre_label in (
            ("en", "All releases (Stable, Alpha, Beta, RC and others)", "Pre-releases only (Pre-release)"),
            ("ru", "Все релизы (Stable, Alpha, Beta, RC и другие)", "Только предварительные релизы (Pre-release)"),
        ):
            code, _, body = self.request(headers={"HTTP_ACCEPT_LANGUAGE": lang})
            self.assertEqual(code, "200")
            self.assertIn(f'<option value="all">{all_label}</option>', body)
            self.assertIn(f'<option value="prerelease">{pre_label}</option>', body)


    def test_source_cards_show_identity_channel_counts_and_settings(self):
        from dataclasses import replace
        self.assertEqual(self.source_save(id="com.v2ray.ang.fdroid", repository="2dust/v2rayNG",
                                          release_channel="all", keep_versions="5")[0], "303")
        app, = self.app.sources.read()
        self.app.sources.write([replace(app, extra_patterns=("arm64", "x86", "x86_64", "arm"))])
        code, _, body = self.request(headers={"HTTP_ACCEPT_LANGUAGE": "ru"})
        self.assertEqual(code, "200")
        self.assertIn('<article class="source-card">', body)
        self.assertIn("<h3>v2rayNG</h3>", body)
        self.assertIn('<div class="source-package">com.v2ray.ang.fdroid</div>', body)
        self.assertIn('href="https://github.com/2dust/v2rayNG/releases"', body)
        self.assertIn('data-state="enabled">Обновления включены', body)
        self.assertIn("<dd>Все релизы (Stable, Alpha, Beta, RC и другие)</dd>", body)
        self.assertIn("<dt>Варианты APK</dt><dd>5</dd>", body)
        self.assertIn("<dt>Версий на вариант</dt><dd>5</dd>", body)
        self.assertIn('<details class="source-settings"><summary>Настройки источника</summary>', body)
        self.assertIn('action="/admin/sources/save"', body)
        self.assertIn('action="/admin/sources/delete"', body)
        self.assertNotIn("<summary>com.v2ray.ang.fdroid ·", body)

    def test_source_card_states_fixed_tag_and_locked_actions(self):
        from dataclasses import replace
        from updater.managed import Worker
        self.assertEqual(self.source_save(release_channel="fixed", release_tag="v2.4.4")[0], "303")
        app, = self.app.sources.read()
        self.app.sources.write([replace(app, enabled=False)])
        state = self.config.parent / "state"
        state.mkdir()
        self.app.worker = Worker(self.app, {"bootstrap": self.bootstrap, "state": state})
        (self.bootstrap / "initialized").mkdir()
        code, _, body = self.request()
        self.assertEqual(code, "200")
        self.assertIn('data-state="paused">Updates paused', body)
        self.assertIn("<dd>Fixed release · v2.4.4</dd>", body)
        self.assertIn('action="/admin/sources/toggle"', body)
        self.assertIn('action="/admin/sources/remove"', body)
        self.assertNotIn('action="/admin/sources/delete"', body)
        self.app.sources.write([replace(app, enabled=False, removed=True)])
        body = self.request()[2]
        self.assertIn('data-state="removed">Source removed', body)
        self.assertIn('action="/admin/sources/restore"', body)
        self.assertNotIn('action="/admin/sources/remove"', body)
        self.app.worker = None
        body = self.request()[2]
        self.assertNotIn('action="/admin/sources/save"', body)
        self.assertNotIn('action="/admin/sources/restore"', body)

    def test_discovery_can_replace_only_source_workflow(self):
        _, _, body = self.request()
        self.assertIn('id="source-workflow" data-wizard="false"', body)
        self.assertIn("new URLSearchParams(new FormData(form))", body)
        self.assertIn("root.replaceWith(replacement)", body)
        self.assertIn("target.scrollIntoView", body)
        assets = [Asset(17, "app.apk", 1024, None, "", "v1", "example/app")]
        with patch.object(self.app.github, "list_apks", return_value=assets):
            code, _, body = self.request("/admin/discover", "POST", values={
                "csrf": self.app.csrf, "repository": "example/app"})
        self.assertEqual(code, "200")
        self.assertIn('id="source-workflow" data-wizard="true"', body)
        self.assertIn('id="release-picker"', body)
        with patch.object(self.app.github, "releases", return_value=[]):
            code, _, body = self.request("/admin/discover", "POST", values={
                "csrf": self.app.csrf, "repository": "example/app", "release_channel": "fixed"})
        self.assertEqual(code, "200")
        self.assertIn('id="release-history"', body)

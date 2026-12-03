import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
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
        self.password = "a local test password"
        self.app = Admin(self.config, self.bootstrap, "admin", self.password)
        self.auth = "Basic " + base64.b64encode(("admin:" + self.password).encode()).decode()
        self.values = {"url": "https://fdroid.example.org/fdroid/repo", "name": "Test <name>",
                       "description": "Original APKs", "interval": "300", "csrf": self.app.csrf}

    def request(self, path="/admin/", method="GET", auth=True, values=None, content_type="application/x-www-form-urlencoded"):
        data = urlencode(values or {}).encode()
        env = {"PATH_INFO": path, "REQUEST_METHOD": method, "CONTENT_LENGTH": str(len(data)),
               "CONTENT_TYPE": content_type, "wsgi.input": io.BytesIO(data)}
        if auth:
            env["HTTP_AUTHORIZATION"] = self.auth if auth is True else auth
        result = {}
        def start(status, headers):
            result.update(status=status, headers=dict(headers))
        body = b"".join(self.app(env, start)).decode()
        return result["status"].split()[0], result["headers"], body

    def save(self, values=None, auth=True):
        return self.request("/admin/settings", "POST", auth, values or self.values)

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

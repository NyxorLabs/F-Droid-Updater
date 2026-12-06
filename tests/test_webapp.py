import tempfile
import base64
from pathlib import Path
import unittest

from updater.admin import Admin
from updater.webapp import WebApp, AdminApp, admin_port, layout, persistent_mount, storage_directory


class WebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.paths = layout(self.data)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        (self.assets / "index.html").write_text("public")
        (self.assets / "favicon.svg").write_text("<svg/>")
        self.admin = Admin(self.paths["config"], self.paths["bootstrap"], "admin", "Local-Test1!")
        self.web = WebApp(self.admin, self.paths["public"], self.assets)

    def request(self, path, method="GET", range_header=None, auth=False):
        env = {"PATH_INFO": path, "REQUEST_METHOD": method}
        if range_header:
            env["HTTP_RANGE"] = range_header
        if auth:
            env["HTTP_AUTHORIZATION"] = "Basic " + base64.b64encode(b"admin:Local-Test1!").decode()
        result = {}
        def start(status, headers):
            result.update(status=status, headers=dict(headers))
        body = self.web(env, start)
        try:
            data = b"".join(body)
        finally:
            if hasattr(body, "close"):
                body.close()
        return result["status"].split()[0], result["headers"], data

    def publish(self):
        public = self.paths["public"]
        snap = public / "snapshots" / ("candidate-" + "a" * 32)
        snap.mkdir(parents=True)
        (snap / "fixture.apk").write_bytes(b"0123456789")
        (snap / "index-v2.json").write_text("{}")
        (public / "current").symlink_to(snap.relative_to(public))
        return snap

    def test_empty_app(self):
        self.assertEqual(self.request("/health")[0], "200")
        self.assertEqual(self.request("/")[2], b"public")
        self.assertEqual(self.request("/admin/")[0], "401")
        self.assertEqual(self.request("/fdroid/repo/entry.jar")[0], "404")
        self.assertEqual(self.request("/index.html")[0], "404")

    def test_stream_range_and_head(self):
        self.publish()
        path = "/fdroid/repo/fixture.apk"
        self.assertEqual(self.request(path)[2], b"0123456789")
        self.assertEqual(self.request(path, "HEAD")[1]["Content-Length"], "10")
        self.assertEqual(self.request(path, "HEAD")[2], b"")
        code, headers, body = self.request(path, range_header="bytes=2-5")
        self.assertEqual((code, headers["Content-Range"], body), ("206", "bytes 2-5/10", b"2345"))
        self.assertEqual(self.request(path, range_header="bytes=-3")[2], b"789")
        self.assertEqual(self.request(path, range_header="bytes=8-")[2], b"89")
        self.assertEqual(self.request(path, range_header="bytes=20-")[0], "416")
        self.assertEqual(self.request("/repo/index-v2.json")[2], b"{}")

    def test_no_private_or_symlink_access(self):
        snap = self.publish()
        secret = self.paths["config"] / "settings.json"
        secret.write_text("private")
        (snap / "settings.json").write_text("private")
        (snap / "secret.apk").symlink_to(secret)
        (snap / "icons").symlink_to(self.paths["config"], target_is_directory=True)
        for path in ("/config/settings.json", "/fdroid/repo/../config/settings.json",
                     "/fdroid/repo/settings.json", "/fdroid/repo/secret.apk",
                     "/fdroid/repo/icons/settings.json", "/fdroid/repo/.hidden"):
            self.assertEqual(self.request(path)[0], "404", path)
        (self.paths["public"] / "current").unlink()
        (self.paths["public"] / "current").symlink_to(self.paths["config"])
        self.assertEqual(self.request("/fdroid/repo/fixture.apk")[0], "404")

    def test_storage_layout_optional_external(self):
        separate = self.root / "bulk"
        separate.mkdir()
        paths = layout(self.data, separate)
        self.assertEqual(paths["config"], self.data / "config")
        for key in ("public", "staging", "work", "baseline"):
            self.assertEqual(paths[key].parent, separate)
        with self.assertRaises(ValueError):
            layout(self.data, self.data / "config")
        with self.assertRaises(ValueError):
            layout(self.data, self.root / "missing")


    def test_isolated_public_listener_never_routes_to_admin(self):
        self.publish()
        self.web = WebApp(None, self.paths["public"], self.assets)
        for method in ("GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS"):
            for path in ("/admin", "/admin/", "/admin/settings", "/admin/update",
                         "/admin/discover", "/admin/discover/confirm", "/admin/sources/variant", "/admin/sources/save", "/admin/unknown"):
                for auth in (False, True):
                    code, headers, body = self.request(path, method, auth=auth)
                    self.assertEqual(code, "404", (method, path, auth))
                    self.assertNotIn("Location", headers)
                    self.assertNotIn("WWW-Authenticate", headers)
        self.assertEqual(self.request("/")[2], b"public")
        self.assertEqual(self.request("/fdroid/repo/fixture.apk")[2], b"0123456789")

    def test_admin_only_listener(self):
        self.publish()
        self.web = AdminApp(self.admin)
        self.assertEqual(self.request("/")[1]["Location"], "/admin/")
        self.assertEqual(self.request("/admin")[1]["Location"], "/admin/")
        self.assertEqual(self.request("/health")[0], "200")
        self.assertEqual(self.request("/health", "HEAD")[2], b"")
        self.assertEqual(self.request("/admin/")[0], "401")
        self.assertEqual(self.request("/admin/", auth=True)[0], "200")
        for path in ("/fdroid/repo/fixture.apk", "/repo/fixture.apk", "/assets/repository.js"):
            self.assertEqual(self.request(path, auth=True)[0], "404")

    def test_admin_port_validation(self):
        self.assertIsNone(admin_port(None))
        self.assertIsNone(admin_port(""))
        for value in ("8081", "1024", "65535"):
            self.assertEqual(admin_port(value), int(value))
        for value in ("0", "80", "8080", "65536", "abc", "-1", " 8081", "8081,8082"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                admin_port(value)


    def test_storage_permission_diagnostic(self):
        import os
        from unittest.mock import patch
        with patch("updater.webapp.os.access", return_value=False):
            with self.assertRaisesRegex(ValueError, f"UID {os.geteuid()} GID {os.getegid()}"):
                storage_directory(self.data)
        with patch("updater.webapp.tempfile.NamedTemporaryFile", side_effect=PermissionError()):
            with self.assertRaisesRegex(ValueError, "permission denied"):
                storage_directory(self.data)

    def test_persistent_mount_detection(self):
        info = ("11 1 0:1 / / rw - overlay overlay rw\n"
                "12 11 0:2 /dataset /data rw - zfs pool/data rw\n"
                "13 11 0:3 / /tmp rw - tmpfs tmpfs rw\n")
        self.assertTrue(persistent_mount("/data", info))
        self.assertTrue(persistent_mount("/data/repository", info))
        self.assertFalse(persistent_mount("/database", info))
        self.assertFalse(persistent_mount("/tmp", info))
        self.assertFalse(persistent_mount("/unmounted", info))

"""Offline end-to-end gate: genuine signed fixture APKs, no production secrets."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

import yaml
from PIL import Image

from updater.apk import VerificationError, inspect_apk, verify_staged
from updater.config import App
from updater.github import Asset
from updater.migration import audit, prepare, signed_json, inventory
from updater.repository import (ALIAS, RepositoryError, command, create_key,
    init_test, key_fingerprint, publish_test, prune_test, read_object, read_signed_index)
from updater.staging import sha256_file, stage
from updater.migrated import update_preview, check_migrated
from updater.cleanup import prune_migrated
from updater.fresh import fresh_init
from updater.install import ensure_installed, fresh_install
from updater.onboarding import connection_files
from updater.discover import inspect_selected
from updater.managed import run_cycle as managed_cycle
from updater.webapp import layout
from updater.selection import select_asset


PACKAGE = "com.nyxorlabs.fixture"
URL = "https://example.invalid/fdroid/repo"
PASSWORD = "fixture-only-not-a-real-secret"


class LocalTransfer:
    """Replace network transport only; exercise the real staging writer."""
    def __init__(self, path):
        self.path = path

    def retry(self, action):
        return action()

    def transfer(self, asset, write):
        with self.path.open("rb") as handle:
            while chunk := handle.read(4096):
                write(chunk)


class SignedFlow(unittest.TestCase):
    def make_apk(self, root, key, code, package=PACKAGE, webp=False, vector=False, gradient=False):
        work = root / f"build-{package}-{code}"
        work.mkdir()
        (work / "res" / "drawable").mkdir(parents=True)
        if vector:
            (work / "res/drawable/icon.xml").write_text("""
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@drawable/icon_background"/>
    <foreground android:drawable="@drawable/icon_foreground"/>
</adaptive-icon>
""")
            (work / "res/drawable/icon_background.xml").write_text("""
<shape xmlns:android="http://schemas.android.com/apk/res/android" android:shape="rectangle">
    <solid android:color="#ff102a43"/>
</shape>
""")
            (work / "res/drawable/icon_foreground.xml").write_text("""
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp" android:height="108dp"
    android:viewportWidth="108" android:viewportHeight="108">
    <path android:fillColor="#fff8fbff" android:pathData="M32,32 L76,32 L76,76 L32,76 Z"/>
</vector>
""")
            if gradient:
                (work / "res/color").mkdir()
                (work / "res/color/fixture_gradient.xml").write_text("""
<gradient xmlns:android="http://schemas.android.com/apk/res/android"
    android:type="linear" android:startX="32" android:startY="54"
    android:endX="76" android:endY="54" android:tileMode="clamp">
    <item android:color="#ffff0000" android:offset="0"/>
    <item android:color="#ff0000ff" android:offset="1"/>
</gradient>
""")
                foreground = work / "res/drawable/icon_foreground.xml"
                foreground.write_text(foreground.read_text().replace(
                    'android:fillColor="#fff8fbff"', 'android:fillColor="@color/fixture_gradient"'))
        else:
            Image.new("RGB", (48, 48), (35, 91, 135)).save(
                work / ("res/drawable/icon.webp" if webp else "res/drawable/icon.png"))
        (work / "AndroidManifest.xml").write_text(f"""
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
 package="{package}" android:versionCode="{code}" android:versionName="1.0.{code}">
 <uses-sdk android:minSdkVersion="23" android:targetSdkVersion="28"/>
 <application android:hasCode="false" android:label="Fixture" android:icon="@drawable/icon"/>
</manifest>
""")
        frameworks = list(Path("/usr/share/android-framework-res").rglob("framework-res.apk"))
        self.assertEqual(len(frameworks), 1, "Expected Debian Android framework resources")
        command(["aapt", "package", "-f", "-M", "AndroidManifest.xml", "-S", "res",
                 "-I", str(frameworks[0]), "-F", "unsigned.apk"], work)
        name = f"fixture-1.0.{code}.apk" if package == PACKAGE else f"second-1.0.{code}.apk"
        command(["apksigner", "sign", "--ks", str(key), "--ks-key-alias", "fixture",
                 "--ks-pass", "env:FDROID_TEST_PASSWORD", "--key-pass", "env:FDROID_TEST_PASSWORD",
                 "--out", name, "unsigned.apk"], work, PASSWORD)
        return work / name

    def test_vector_icon_sandbox_and_signed_publication(self):
        import io
        import os
        import subprocess
        import sys
        from http.client import HTTPConnection
        from threading import Thread
        from wsgiref.simple_server import make_server
        from updater import fdroid_icons
        from updater.webapp import WebApp

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            keydir = root / "keys"
            keydir.mkdir()
            key = create_key(keydir, "fixture", PASSWORD)
            signer = key_fingerprint(keydir, key, "fixture", PASSWORD)
            apk = self.make_apk(root, key, 5, vector=True)
            digest = sha256_file(apk)
            # A real key readable to the parent must not be readable by the worker.
            probe = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(fdroid_icons.__file__).with_name("icon_worker.py")),
                 "--probe", str(key)], stdin=subprocess.DEVNULL, capture_output=True,
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, timeout=12)
            self.assertEqual((probe.returncode, probe.stdout), (0, b"PASS"))
            # Keep the actual render assertion, including safe worker status
            # in CI output if the confined process refuses the input.
            import logging
            previous = logging.root.level
            logging.root.setLevel(logging.INFO)
            try:
                png = fdroid_icons.render_xml_icon(apk, PACKAGE, digest)
            finally:
                logging.root.setLevel(previous)
            self.assertIsNotNone(png, "Confined adaptive icon render failed; see worker phase above")
            with Image.open(io.BytesIO(png)) as image:
                self.assertEqual(image.size, (192, 192))
                self.assertEqual(image.getpixel((96, 96)), (248, 251, 255, 255))
                self.assertEqual(image.getpixel((20, 30)), (16, 42, 67, 255))
                self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertIsNone(fdroid_icons.render_xml_icon(apk, PACKAGE, "0"*64))
            self.assertIsNone(fdroid_icons.render_xml_icon(apk, "com.wrong.package", digest))
            # A signed APK with a compiled XML gradient must also work inside the
            # same confined worker; check both endpoints and the blended center.
            apk = self.make_apk(root, key, 6, vector=True, gradient=True)
            digest = sha256_file(apk)
            png = fdroid_icons.render_xml_icon(apk, PACKAGE, digest)
            self.assertIsNotNone(png, "Confined gradient icon render failed")
            with Image.open(io.BytesIO(png)) as image:
                left,center,right = (image.getpixel((x,96)) for x in (45,96,147))
                self.assertGreater(left[0], left[2])
                self.assertGreater(right[2], right[0])
                self.assertTrue(90 < center[0] < 165 and 90 < center[2] < 165)
                self.assertEqual(center[3], 255)
                self.assertEqual(image.getpixel((0,0))[3], 0)

            class Client(LocalTransfer):
                def latest(self, app):
                    return Asset(6, apk.name, apk.stat().st_size, digest, "", "v6", app.repository)
            app = App(PACKAGE, "example/fixture", r"fixture-1\.0\.[0-9]+\.apk", 2, signer)
            data = root / "data"
            data.mkdir()
            paths = layout(data)
            config = {"url": URL, "name": "Vector fixture", "description": "Vector test", "interval": 300}
            self.assertTrue(managed_cycle(paths, config, [app], Client(apk)))
            current = paths["public"] / "current"
            repo_key = paths["bootstrap"] / "initialized/secrets/repo.keystore"
            key_hash = sha256_file(repo_key)
            index = read_object(current / "index-v2.json")
            icon = next(iter(index["packages"][PACKAGE]["metadata"]["icon"].values()))
            self.assertTrue(icon["name"].startswith("/icons/"))
            self.assertEqual(sha256_file(current / f"{PACKAGE}_6.apk"), digest)
            with make_server("127.0.0.1", 0, WebApp(None, paths["public"], root)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    conn.request("GET", "/fdroid/repo" + icon["name"])
                    response = conn.getresponse()
                    payload = response.read()
                    conn.close()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(len(payload), icon["size"])
                    self.assertEqual(hashlib.sha256(payload).hexdigest(), icon["sha256"])
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
            before = current.readlink()
            # Simulate upgrading an already published icon schema. Rebuild once
            # using retained APK bytes, with no network client or key rotation.
            marker = paths["state"] / "app-icon-schema.json"
            marker.write_text(json.dumps({"schema": 2, "snapshot": current.resolve().name}))
            self.assertTrue(managed_cycle(paths, config, [replace(app, enabled=False)], None))
            self.assertNotEqual(current.readlink(), before)
            self.assertEqual(sha256_file(current / f"{PACKAGE}_6.apk"), digest)
            self.assertEqual(sha256_file(repo_key), key_hash)
            before = current.readlink()
            self.assertTrue(managed_cycle(paths, config, [replace(app, enabled=False)], None))
            self.assertEqual(current.readlink(), before)
            self.assertEqual(sha256_file(repo_key), key_hash)

    def test_signed_staging_retention_migration_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apk_keys = root / "apk-key"
            apk_keys.mkdir()
            key = create_key(apk_keys, "fixture", PASSWORD)
            signer = key_fingerprint(apk_keys, key, "fixture", PASSWORD)
            app = App(PACKAGE, "example/fixture", r"fixture-1\.0\.[0-9]+\.apk", 2, signer)
            staging = root / "staging"
            test_root = root / "test-repo"
            originals = {}
            assets = {}
            for code in (1, 2, 3):
                apk = self.make_apk(root, key, code)
                digest = sha256_file(apk)
                asset = Asset(code, apk.name, apk.stat().st_size, digest, "",
                              f"v1.0.{code}", app.repository)
                path, received, reused = stage(staging, app, asset, LocalTransfer(apk))
                self.assertFalse(reused)
                self.assertEqual(received, digest)
                info = verify_staged(staging, app, asset, path, received)
                self.assertEqual(info.version_code, code)
                self.assertEqual(info.signer_sha256, signer)
                originals[code] = apk
                assets[code] = (asset, path, digest)
            inspected = inspect_selected(LocalTransfer(originals[3]), [assets[3][0]], {3}, root, 3)
            self.assertEqual(inspected[0].id, PACKAGE)
            self.assertEqual(inspected[0].signer_sha256, signer)
            self.assertEqual(inspected[0].keep_versions, 3)
            # Exercise the actual authenticated discovery/confirmation flow
            # using a genuinely signed APK, with only transport substituted.
            import base64
            import io
            from urllib.parse import urlencode
            from updater.admin import Admin
            config_dir, bootstrap_dir = root / "review-config", root / "review-bootstrap"
            config_dir.mkdir()
            bootstrap_dir.mkdir()

            class ReviewClient(LocalTransfer):
                def list_apks(self, repository):
                    if repository != app.repository:
                        raise AssertionError("Unexpected repository")
                    return [assets[3][0]]

            admin = Admin(config_dir, bootstrap_dir, "admin", "Fixture-Test1!",
                          github=ReviewClient(originals[3]), work=root)
            auth = "Basic " + base64.b64encode(b"admin:Fixture-Test1!").decode("ascii")

            def post(route, values):
                data = urlencode(dict(values, csrf=admin.csrf), doseq=True).encode()
                status = []
                def start_response(value, headers):
                    status.append(value.split()[0])
                body = b"".join(admin({
                    "PATH_INFO": route, "REQUEST_METHOD": "POST",
                    "CONTENT_TYPE": "application/x-www-form-urlencoded",
                    "CONTENT_LENGTH": str(len(data)), "wsgi.input": io.BytesIO(data),
                    "HTTP_AUTHORIZATION": auth,
                }, start_response)).decode()
                return status[0], body

            self.assertEqual(post("/admin/discover", {"repository": app.repository})[0], "200")
            ticket, = admin.discovery
            code, body = post("/admin/discover/add", {
                "ticket": ticket, "asset": "3", "keep_versions": "3"})
            self.assertEqual(code, "200")
            self.assertIn('id="certificate-review"', body)
            self.assertIn(signer, body)
            self.assertIn(assets[3][2], body)
            self.assertIn("versionCode: 3", body)
            self.assertFalse(admin.sources.path.exists())
            ticket, = admin.reviews
            confirmation = {"ticket": ticket, "confirm": "yes", "filter": inspected[0].asset_pattern}
            self.assertEqual(post("/admin/discover/confirm",
                                  dict(confirmation, fingerprint="0"*64))[0], "400")
            self.assertFalse(admin.sources.path.exists())
            self.assertEqual(post("/admin/discover/confirm",
                                  dict(confirmation, fingerprint=signer))[0], "303")
            self.assertEqual(admin.sources.read(), tuple(inspected))
            self.assertEqual(post("/admin/discover/confirm",
                                  dict(confirmation, fingerprint=signer))[0], "400")
            selected = select_asset(inspected[0], {"draft": False, "prerelease": False,
                "assets": [{"name": "fixture-1.0.4.apk"}, {"name": "fixture-1.0.4-x86.apk"}]})
            self.assertEqual(selected["name"], "fixture-1.0.4.apk")
            # Exercise the actual reuse and rollback checks.
            asset, path, digest = assets[3]
            self.assertTrue(stage(staging, app, asset, LocalTransfer(originals[3]))[2])
            with self.assertRaises(VerificationError):
                verify_staged(staging, app, *assets[1])
            # Rejected older APK remains quarantined and cannot affect publication.
            fingerprint = init_test(test_root, URL)
            self.assertNotEqual(fingerprint, signer)
            current = publish_test(test_root, staging, [app])
            previous = current.readlink()
            self.assertEqual({p.name for p in current.glob("*.apk")},
                             {f"{PACKAGE}_2.apk", f"{PACKAGE}_3.apk"})
            self.assertEqual(sha256_file(current / f"{PACKAGE}_3.apk"),
                             sha256_file(originals[3]))
            self.assertEqual(publish_test(test_root, staging, [app], skip_unchanged=True).readlink(),
                             previous)
            self.assertEqual(prune_test(test_root, staging, [app]), [])
            # The independent verifier authenticates the exact returned JSON.
            entry = current / "entry.jar"
            self.assertIn("index", read_signed_index(entry, fingerprint))
            self.assertIsInstance(read_signed_index(current / "index-v1.jar", fingerprint,
                                                   legacy=True), dict)
            with self.assertRaises(RepositoryError):
                read_signed_index(entry, "0" * 64)
            with self.assertRaises(RepositoryError):
                read_signed_index(current / "index-v1.jar", fingerprint)
            unsigned = root / "unsigned-index.jar"
            with zipfile.ZipFile(unsigned, "w") as jar:
                jar.writestr("entry.json", "{}")
            with self.assertRaises(RepositoryError):
                read_signed_index(unsigned, fingerprint)
            extra = root / "extra-index.jar"
            shutil.copyfile(entry, extra)
            with zipfile.ZipFile(extra, "a") as jar:
                jar.writestr("untrusted.json", "{}")
            with self.assertRaises(RepositoryError):
                read_signed_index(extra, fingerprint)
            tampered = root / "tampered-index.jar"
            with zipfile.ZipFile(entry) as original, zipfile.ZipFile(tampered, "w") as jar:
                for item in original.infolist():
                    jar.writestr(item, b"{}" if item.filename == "entry.json"
                                 else original.read(item))
            with self.assertRaises(RepositoryError):
                read_signed_index(tampered, fingerprint)
            # Copy the generated repository into a legacy fixture, then reproduce
            # old fdroidserver behavior with two indexed onboarding files.
            legacy = root / "legacy"
            legacy.mkdir()
            shutil.copytree(current, legacy / "repo")
            snapshot = current.resolve().parent
            shutil.copytree(snapshot / "metadata", legacy / "metadata")
            shutil.copyfile(snapshot / "icon.png", legacy / "icon.png")
            signing = test_root / "signing"
            password = read_object(signing / "credentials.json")["password"]
            secrets = root / "migration-secrets"
            secrets.mkdir()
            shutil.copyfile(signing / "keystore.p12", secrets / "repo.keystore")
            (secrets / "migration.json").write_text(json.dumps({
                "fingerprint": fingerprint, "repo_url": URL, "alias": ALIAS,
                "store_password": password, "key_password": password}))
            (legacy / "repo" / "repo-link.txt").write_text(URL + "?fingerprint=" + fingerprint)
            Image.new("RGB", (64, 64), (255, 255, 255)).save(legacy / "repo" / "add-repo.png")
            config = {"repo_url": URL, "repo_name": "Legacy fixture",
                      "repo_description": "Offline fixture", "repo_icon": "icon.png",
                      "archive_older": 0, "keystore": str(secrets / "repo.keystore"),
                      "repo_keyalias": ALIAS, "keystorepass": password, "keypass": password,
                      "aapt": "/usr/bin/aapt", "apksigner": "/usr/bin/apksigner",
                      "jarsigner": "/usr/bin/jarsigner", "keytool": "/usr/bin/keytool"}
            (legacy / "config.yml").write_text(yaml.safe_dump(config))
            (legacy / "config.yml").chmod(0o600)
            command(["fdroid", "update", "--create-metadata"], legacy)
            (legacy / "config.yml").unlink()
            # Run the real migration reader, signer verification and generator.
            work = root / "audit"
            work.mkdir()
            report, expected, _ = audit(legacy, secrets, [app], work, require_pins=True)
            self.assertEqual(report["applications"][PACKAGE]["versions"], 2)
            self.assertEqual(report["applications"][PACKAGE]["max_version_code"], 3)
            self.assertEqual(report["fingerprint"], fingerprint)
            self.assertEqual(set(report["public_helpers"]), {"repo-link.txt", "add-repo.png"})
            public, private = root / "public", root / "private"
            result = prepare(legacy, secrets, private, public, [app])
            self.assertEqual(result, report)
            exported = public / "current"
            old_link = exported.readlink()
            self.assertEqual(inventory(signed_json(exported / "index-v1.jar", fingerprint,
                                                   deprecated=True), URL), expected)
            for name in ("repo-link.txt", "add-repo.png"):
                self.assertEqual(sha256_file(exported / name), sha256_file(legacy / "repo" / name))
            for forbidden in ("config.yml", "repo.keystore", "migration.json"):
                self.assertFalse((exported / forbidden).exists())
            # Exercise the actual migrated update with real signed APKs.
            class LocalGitHub(LocalTransfer):
                def __init__(self, path, asset):
                    super().__init__(path)
                    self.asset = asset

                def latest(self, app):
                    return self.asset

            def client_for(code, path):
                asset = Asset(code, path.name, path.stat().st_size, sha256_file(path), "",
                              f"v1.0.{code}", app.repository)
                return LocalGitHub(path, asset)

            preview_stage = root / "preview-stage"
            # Older API result is recognized from signed imported history.
            self.assertEqual(update_preview(legacy, secrets, private, public, preview_stage,
                                            [app], client_for(2, originals[2])), "unchanged")
            self.assertEqual(exported.readlink(), old_link)
            new_apk = self.make_apk(root, key, 4, webp=True)
            self.assertEqual(update_preview(legacy, secrets, private, public, preview_stage,
                                            [app], client_for(4, new_apk)), "published")
            old_link = exported.readlink()
            self.assertEqual({p.name for p in exported.glob("*.apk")},
                             {f"{PACKAGE}_3.apk", new_apk.name})
            self.assertEqual(sha256_file(exported / new_apk.name), sha256_file(new_apk))
            with self.assertRaises(RepositoryError):
                update_preview(legacy, secrets, private, public, preview_stage,
                               [app], client_for(1, originals[1]))
            self.assertEqual(exported.readlink(), old_link)
            # Once scheduled updates are initialized, a legacy prepare cannot roll back.
            with self.assertRaises(RepositoryError):
                prepare(legacy, secrets, private, public, [app])
            self.assertEqual(exported.readlink(), old_link)
            # Wrong app pin and changed bytes must preserve the previous export.
            with self.assertRaises(VerificationError):
                update_preview(legacy, secrets, private, public, preview_stage,
                               [replace(app, signer_sha256="a"*64)], client_for(4, new_apk))
            self.assertEqual(exported.readlink(), old_link)
            (legacy / "repo" / f"{PACKAGE}_3.apk").write_bytes(b"tampered")
            with self.assertRaises(RepositoryError):
                update_preview(legacy, secrets, private, public, preview_stage,
                               [app], client_for(4, new_apk))
            self.assertEqual(exported.readlink(), old_link)
            self.assertEqual(sha256_file(exported / f"{PACKAGE}_3.apk"),
                             sha256_file(originals[3]))


            # Restore the deliberately corrupted legacy fixture, then prove a
            # second independently pinned app joins the existing signed catalog.
            shutil.copyfile(originals[3], legacy / "repo" / f"{PACKAGE}_3.apk")
            second_id = "com.nyxorlabs.second"
            second = App(second_id, "example/second", r"second-1\.0\.[0-9]+\.apk", 3, signer)
            second_apk = self.make_apk(root, key, 1, package=second_id)
            second_asset = Asset(101, second_apk.name, second_apk.stat().st_size,
                                 sha256_file(second_apk), "", "v1.0.1", second.repository)
            first_client = client_for(4, new_apk)

            class MultiClient:
                def latest(self, selected):
                    return first_client.asset if selected.id == PACKAGE else second_asset

                def retry(self, action):
                    return action()

                def transfer(self, asset, write):
                    path = new_apk if asset.repository == app.repository else second_apk
                    LocalTransfer(path).transfer(asset, write)

            observed = {}
            self.assertEqual(update_preview(legacy, secrets, private, public, preview_stage,
                                            [app, replace(second, signer_sha256=None)],
                                            MultiClient(), on_app=lambda p, v: observed.update({p: v})),
                             "unchanged")
            self.assertEqual(observed[second_id]["status"], "disabled_unpinned")
            self.assertEqual(update_preview(legacy, secrets, private, public, preview_stage,
                                            [app, second], MultiClient()), "published")
            latest = inventory(signed_json(exported / "index-v1.jar", fingerprint,
                                           deprecated=True), URL)
            self.assertEqual(set(latest), {PACKAGE, second_id})
            self.assertEqual(sha256_file(exported / second_apk.name), sha256_file(second_apk))
            self.assertEqual(sha256_file(exported / new_apk.name), sha256_file(new_apk))

            # Real signed v2 timestamps must be accepted by offline cleanup.
            self.assertEqual(prune_migrated(legacy, secrets, private, public,
                                            preview_stage, [app, second]), [])

            # Simulate restore to independent paths, preserving the public symlink.
            restored = root / "restored"
            restored.mkdir()
            for item in (legacy, secrets, private, public):
                shutil.copytree(item, restored / item.name, symlinks=True)
            rp, ru = restored / private.name, restored / public.name
            args = (restored / legacy.name, restored / secrets.name, rp, ru, [app, second])
            before = (rp / "published-floor.json").read_bytes()
            result = check_migrated(*args)
            self.assertEqual(result["status"], "verified")
            self.assertEqual(result["fingerprint"], fingerprint)
            self.assertEqual(result["applications"][PACKAGE]["max_version_code"], 4)
            self.assertEqual((rp / "published-floor.json").read_bytes(), before)
            # Missing floor, older signed snapshot and altered APK must fail.
            floor = rp / "published-floor.json"
            floor.unlink()
            with self.assertRaises(RepositoryError):
                check_migrated(*args)
            with self.assertRaises(RepositoryError):
                update_preview(*args[:4], root / "restore-stage", args[4], client_for(4, new_apk))
            self.assertFalse(floor.exists())
            floor.write_bytes(before)
            # A signed icon must be checked before reusing or publishing a snapshot.
            icon_path = ru / "current/icons/icon.png"
            icon_bytes = icon_path.read_bytes()
            icon_path.write_bytes(b"tampered icon")
            with self.assertRaises(RepositoryError):
                check_migrated(*args)
            with self.assertRaises(RepositoryError):
                update_preview(*args[:4], root / "restore-stage", args[4], client_for(4, new_apk))
            icon_path.write_bytes(icon_bytes)
            pointer = ru / "current"
            saved = pointer.readlink()
            pointer.unlink()
            pointer.symlink_to(old_link)
            with self.assertRaises(RepositoryError):
                check_migrated(*args)
            pointer.unlink()
            pointer.symlink_to(saved)
            (pointer / new_apk.name).write_bytes(b"tampered")
            with self.assertRaises(RepositoryError):
                check_migrated(*args)
            self.assertEqual(sha256_file(exported / new_apk.name), sha256_file(new_apk))

            # New installations use a new key and no existing repository.
            bootstrap = root / "bootstrap"
            bootstrap.mkdir()
            with self.assertRaises(VerificationError):
                fresh_init(bootstrap, URL, "Fresh fixture",
                           [replace(app, signer_sha256="a"*64)], client_for(4, new_apk))
            self.assertFalse((bootstrap / "initialized").exists())
            custom_icon = bootstrap / "repo-icon.png"
            Image.new("RGB", (72, 72), (19, 110, 75)).save(custom_icon)
            fresh = fresh_init(bootstrap, URL, "Fresh fixture", [app], client_for(4, new_apk),
                               description="Custom repository description", icon=custom_icon)
            self.assertNotEqual(fresh["fingerprint"], fingerprint)
            self.assertEqual(fresh["status"], "initialized")
            fresh_legacy = bootstrap / "initialized/legacy"
            fresh_secrets = bootstrap / "initialized/secrets"
            with self.assertRaises(RepositoryError):
                fresh_init(bootstrap, URL, "Fresh fixture", [app], client_for(4, new_apk))
            self.assertEqual(read_object(fresh_secrets / "migration.json")["fingerprint"],
                             fresh["fingerprint"])
            fp, fu, fs = root / "fresh-private", root / "fresh-public", root / "fresh-staging"
            prepare(fresh_legacy, fresh_secrets, fp, fu, [app])
            branding = signed_json(fu / "current" / "index-v1.jar", fresh["fingerprint"],
                                   deprecated=True)["repo"]
            self.assertEqual(branding["name"], "Fresh fixture")
            self.assertEqual(branding["description"], "Custom repository description")
            with Image.open(fu / "current" / "icons" / branding["icon"]) as icon:
                self.assertEqual(icon.size, (72, 72))
                self.assertEqual(icon.convert("RGB").getpixel((0, 0)), (19, 110, 75))
            self.assertEqual(update_preview(fresh_legacy, fresh_secrets, fp, fu, fs,
                                            [app], client_for(4, new_apk)), "unchanged")
            self.assertEqual(check_migrated(fresh_legacy, fresh_secrets, fp, fu, [app])["fingerprint"],
                             fresh["fingerprint"])
            self.assertEqual(sha256_file(fu / "current" / new_apk.name), sha256_file(new_apk))
            self.assertEqual(prune_migrated(fresh_legacy, fresh_secrets, fp, fu, fs, [app]), [])
            # New bootstrap and RC.2 upgrade use the same verified identity.
            helpers = connection_files(read_object(fresh_secrets / "migration.json"))
            for name, content in helpers.items():
                self.assertEqual((fu / "current" / name).read_bytes(), content)
            self.assertEqual(check_migrated(fresh_legacy, fresh_secrets, fp, fu, [app])["onboarding"],
                             "generated")
            for name in helpers:
                (fu / "current" / name).unlink()
            old_fresh = (fu / "current").readlink()
            self.assertEqual(check_migrated(fresh_legacy, fresh_secrets, fp, fu, [app])["onboarding"],
                             "missing")
            self.assertEqual(update_preview(fresh_legacy, fresh_secrets, fp, fu, fs,
                                            [app], client_for(4, new_apk)), "published")
            self.assertNotEqual((fu / "current").readlink(), old_fresh)
            for name, content in helpers.items():
                self.assertEqual((fu / "current" / name).read_bytes(), content)
            # Update already signed branding without reinitializing or changing APKs.
            brand_file = fresh_secrets / "branding.json"
            brand_icon = fresh_secrets / "repo-icon.png"
            old_fresh = (fu / "current").readlink()
            brand_file.write_text(json.dumps({"name": "Changed name", "description": "Changed description",
                                              "icon": "repo-icon.png"}))
            Image.new("RGB", (80, 80), (155, 40, 90)).save(brand_icon)
            self.assertEqual(update_preview(fresh_legacy, fresh_secrets, fp, fu, fs,
                                            [app], client_for(4, new_apk)), "published")
            self.assertNotEqual((fu / "current").readlink(), old_fresh)
            changed = signed_json(fu / "current" / "index-v1.jar", fresh["fingerprint"],
                                  deprecated=True)["repo"]
            self.assertEqual(changed["name"], "Changed name")
            self.assertEqual(changed["description"], "Changed description")
            with Image.open(fu / "current" / "icons" / changed["icon"]) as icon:
                self.assertEqual(icon.size, (80, 80))
                self.assertEqual(icon.convert("RGB").getpixel((0, 0)), (155, 40, 90))
            self.assertEqual(sha256_file(fu / "current" / new_apk.name), sha256_file(new_apk))
            for name, content in helpers.items():
                self.assertEqual((fu / "current" / name).read_bytes(), content)
            self.assertEqual(update_preview(fresh_legacy, fresh_secrets, fp, fu, fs,
                                            [app], client_for(4, new_apk)), "unchanged")
            self.assertEqual(check_migrated(fresh_legacy, fresh_secrets, fp, fu, [app])["fingerprint"],
                             fresh["fingerprint"])
            old_fresh = (fu / "current").readlink()
            brand_file.write_text('{"name":"bad","description":"bad","icon":"../repo.keystore"}')
            with self.assertRaises(RepositoryError):
                update_preview(fresh_legacy, fresh_secrets, fp, fu, fs, [app], client_for(4, new_apk))
            self.assertEqual((fu / "current").readlink(), old_fresh)
            brand_file.unlink()
            (fu / "current" / "repo-link.txt").write_text("wrong")
            with self.assertRaises(RepositoryError):
                check_migrated(fresh_legacy, fresh_secrets, fp, fu, [app])
            with self.assertRaises(RepositoryError):
                update_preview(fresh_legacy, fresh_secrets, fp, fu, fs, [app], client_for(4, new_apk))

            # Managed single-container mode: real APKs, separate bulk storage.
            managed_data, managed_bulk = root / "managed-data", root / "managed-bulk"
            managed_data.mkdir()
            managed_bulk.mkdir()
            paths = layout(managed_data, managed_bulk)
            config = {"url": URL, "name": "Managed fixture", "description": "Managed test", "interval": 300}
            self.assertTrue(managed_cycle(paths, config, [app], client_for(3, originals[3])))
            managed_key = paths["bootstrap"] / "initialized/secrets/repo.keystore"
            key_hash = sha256_file(managed_key)
            managed_pointer = paths["public"] / "current"
            old_snapshot = managed_pointer.readlink()
            self.assertTrue(managed_cycle(paths, config, [app], client_for(4, new_apk)))
            self.assertNotEqual(managed_pointer.readlink(), old_snapshot)
            self.assertEqual(sha256_file(managed_key), key_hash)
            self.assertEqual(sha256_file(managed_pointer / f"{PACKAGE}_4.apk"), sha256_file(new_apk))
            # The stock PNG filename lookup misses the WebP fixture.
            from http.client import HTTPConnection
            from threading import Thread
            from wsgiref.simple_server import make_server
            from updater.webapp import WebApp
            import io
            icons = read_object(managed_pointer / "index-v2.json")["packages"][PACKAGE]["metadata"]["icon"]
            icon = next(iter(icons.values()))
            self.assertTrue(icon["name"].startswith("/icons/"))
            self.assertTrue(icon["name"].endswith(".png"))
            with make_server("127.0.0.1", 0, WebApp(None, paths["public"], root)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    conn.request("GET", "/fdroid/repo" + icon["name"])
                    response = conn.getresponse()
                    payload = response.read()
                    conn.close()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(len(payload), icon["size"])
                    self.assertEqual(hashlib.sha256(payload).hexdigest(), icon["sha256"])
                    with Image.open(io.BytesIO(payload)) as img:
                        self.assertEqual(img.format, "PNG")
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
            # Upgrade a snapshot without an icon schema marker; no APK download.
            (paths["state"] / "app-icon-schema.json").unlink()
            before = managed_pointer.readlink()
            self.assertTrue(managed_cycle(paths, config, [replace(app, enabled=False)], None))
            self.assertNotEqual(managed_pointer.readlink(), before)
            self.assertEqual(sha256_file(managed_key), key_hash)
            self.assertEqual(sha256_file(managed_pointer / f"{PACKAGE}_4.apk"), sha256_file(new_apk))
            saved = managed_pointer.readlink()
            self.assertTrue(managed_cycle(paths, config, [app], client_for(4, new_apk)))
            self.assertEqual(managed_pointer.readlink(), saved)
            self.assertFalse(managed_cycle(paths, config, [app], client_for(1, originals[1])))
            self.assertEqual(managed_pointer.readlink(), saved)
            self.assertTrue(managed_cycle(paths, config, [replace(app, enabled=False)], None))
            self.assertEqual(managed_pointer.readlink(), saved)
            self.assertTrue(managed_cycle(paths, config, [replace(app, keep_versions=1)], client_for(4, new_apk)))
            self.assertEqual(len(list(managed_pointer.glob("*.apk"))), 1)
            self.assertEqual(sha256_file(managed_key), key_hash)
            # Existing primary slot survives adding a second APK variant. A
            # second variant can have a lower versionCode than the primary.
            variant_app = replace(app, extra_patterns=(r"secondary-.*\.apk",), keep_versions=1)
            class VariantClient(LocalTransfer):
                def __init__(self, pairs):
                    self.pairs = pairs
                def latest_variants(self, app):
                    return [asset for asset, path in self.pairs]
                def transfer(self, asset, write):
                    path = next(p for a, p in self.pairs if a.id == asset.id)
                    LocalTransfer(path).transfer(asset, write)

            def variants(first, second):
                pair = []
                for slot, (code, path) in enumerate((first, second)):
                    asset = Asset(100 + code + slot * 100, f"variant-{slot}-{code}.apk",
                                  path.stat().st_size, sha256_file(path), "", "v1", app.repository)
                    pair.append((asset, path))
                return VariantClient(pair)

            picker = variants((4, new_apk), (2, originals[2]))
            selected_assets = picker.latest_variants(variant_app)
            discovered, = inspect_selected(picker, selected_assets,
                {asset.id for asset in selected_assets}, paths["work"], 3)
            self.assertEqual(discovered.id, PACKAGE)
            self.assertEqual(discovered.signer_sha256, signer)
            self.assertEqual(len(discovered.patterns), 2)
            self.assertEqual(discovered.keep_versions, 3)
            duplicate_picker = variants((4, new_apk), (4, new_apk))
            duplicate_assets = duplicate_picker.latest_variants(variant_app)
            from updater.discover import VariantConflict
            with self.assertRaises(VariantConflict) as conflict:
                inspect_selected(duplicate_picker, duplicate_assets,
                    {asset.id for asset in duplicate_assets}, paths["work"], 3)
            self.assertEqual(conflict.exception.code, 4)
            self.assertEqual(conflict.exception.package, PACKAGE)
            self.assertTrue(managed_cycle(paths, config, [variant_app],
                variants((4, new_apk), (2, originals[2]))))
            self.assertEqual({p.name for p in managed_pointer.glob("*.apk")},
                             {f"{PACKAGE}_4.apk", f"{PACKAGE}_2_v2.apk"})
            self.assertTrue(managed_cycle(paths, config, [variant_app],
                variants((4, new_apk), (3, originals[3]))))
            self.assertEqual({p.name for p in managed_pointer.glob("*.apk")},
                             {f"{PACKAGE}_4.apk", f"{PACKAGE}_3_v2.apk"})
            saved = managed_pointer.readlink()
            self.assertFalse(managed_cycle(paths, config, [variant_app],
                variants((4, new_apk), (2, originals[2]))))
            self.assertEqual(managed_pointer.readlink(), saved)
            self.assertFalse(managed_cycle(paths, config, [variant_app],
                variants((4, new_apk), (4, new_apk))))
            self.assertEqual(managed_pointer.readlink(), saved)
            self.assertEqual(sha256_file(managed_key), key_hash)
            # Pause slot 2 without looking up its missing asset; retain its bytes.
            slot2 = managed_pointer / f"{PACKAGE}_3_v2.apk"
            slot2_hash = sha256_file(slot2)
            self.assertTrue(managed_cycle(paths, config, [replace(variant_app, paused_variants=(2,))],
                                          client_for(4, new_apk)))
            self.assertEqual(sha256_file(slot2), slot2_hash)
            # Removing the primary slot must not renumber the remaining slot.
            without_primary = replace(variant_app, removed_variants=(1,))
            self.assertTrue(managed_cycle(paths, config, [without_primary], client_for(3, originals[3])))
            self.assertEqual({p.name for p in managed_pointer.glob("*.apk")}, {f"{PACKAGE}_3_v2.apk"})
            self.assertEqual(sha256_file(slot2), slot2_hash)
            floor = read_object(paths["bootstrap"] / "initialized/floor.json")
            self.assertIn(PACKAGE, floor["retired"])
            self.assertEqual(floor["packages"][PACKAGE][3], 4)
            self.assertEqual(floor["packages"][PACKAGE + "#2"][3], 3)
            saved = managed_pointer.readlink()
            # Restoring slot 1 cannot downgrade its retired publication history.
            self.assertFalse(managed_cycle(paths, config, [replace(variant_app, paused_variants=(2,))],
                                           client_for(1, originals[1])))
            self.assertEqual(managed_pointer.readlink(), saved)
            self.assertTrue(managed_cycle(paths, config, [variant_app],
                                          variants((4, new_apk), (3, originals[3]))))
            self.assertEqual({p.name for p in managed_pointer.glob("*.apk")},
                             {f"{PACKAGE}_4.apk", f"{PACKAGE}_3_v2.apk"})
            # Variant removal also works while the parent source is paused.
            self.assertTrue(managed_cycle(paths, config,
                [replace(variant_app, enabled=False, removed_variants=(2,))], None))
            self.assertEqual({p.name for p in managed_pointer.glob("*.apk")}, {f"{PACKAGE}_4.apk"})
            self.assertTrue(managed_cycle(paths, config, [variant_app],
                                          variants((4, new_apk), (3, originals[3]))))
            self.assertEqual(sha256_file(managed_key), key_hash)
            self.assertTrue(managed_cycle(paths, config, [replace(variant_app, removed=True, enabled=False)], None))
            self.assertEqual(list(managed_pointer.glob("*.apk")), [])
            self.assertEqual(read_object(managed_pointer / "index-v2.json")["packages"], {})
            removed_pointer = managed_pointer.readlink()
            self.assertFalse(managed_cycle(paths, config, [variant_app],
                variants((4, new_apk), (2, originals[2]))))
            self.assertEqual(managed_pointer.readlink(), removed_pointer)
            self.assertTrue(managed_cycle(paths, config, [variant_app],
                variants((4, new_apk), (3, originals[3]))))
            self.assertEqual(len(list(managed_pointer.glob("*.apk"))), 2)
            self.assertEqual(sha256_file(managed_key), key_hash)

            # A later variant failure rolls back the whole package, while a
            # different independently verified package can publish atomically.
            from updater.scheduler import read_status
            from updater.github import TransferError
            from unittest.mock import patch
            from updater.migrated import verify_current
            from updater.migration import credentials
            from updater.managed import prune_snapshots
            secret_dir = paths["bootstrap"] / "initialized/secrets"
            managed_identity, _ = credentials(secret_dir)
            second_new = self.make_apk(root, key, 2, package=second_id)
            first_new = self.make_apk(root, key, 5)
            second_next = Asset(102, second_new.name, second_new.stat().st_size,
                                sha256_file(second_new), "", "v1.0.2", second.repository)

            class MixedClient(VariantClient):
                def __init__(self, pairs, selected, selected_path):
                    super().__init__(pairs)
                    self.selected, self.selected_path = selected, selected_path
                def latest(self, selected):
                    if selected.id != second_id:
                        raise TransferError("Unexpected source")
                    return self.selected
                def transfer(self, asset, write):
                    if asset.repository == second.repository:
                        LocalTransfer(self.selected_path).transfer(asset, write)
                    else:
                        super().transfer(asset, write)

            healthy = MixedClient(variants((4, new_apk), (3, originals[3])).pairs,
                                  second_asset, second_apk)
            self.assertTrue(managed_cycle(paths, config, [variant_app, second], healthy))
            before = managed_pointer.readlink()
            previous = verify_current(managed_pointer.resolve(), managed_identity, [variant_app, second])
            old_floor = read_object(paths["bootstrap"] / "initialized/floor.json")
            old_success = read_status(paths["state"])["last_success_at"]
            mixed = MixedClient(variants((5, first_new), (2, originals[2])).pairs,
                                second_next, second_new)
            # Signing failure must remain a global failure.
            with patch("updater.managed.generate", side_effect=RepositoryError("fixture index failure")):
                self.assertFalse(managed_cycle(paths, config, [variant_app, second], mixed))
            self.assertEqual(managed_pointer.readlink(), before)
            self.assertEqual(read_status(paths["state"])["status"], "failed")
            # A real bounded regex failure is a source failure, not a global
            # failure. Reuse the same signed fixtures and keep its old floor.
            class SlowFilterClient(MixedClient):
                def latest_variants(self, selected):
                    select_asset(selected, {"draft": False, "prerelease": False,
                        "assets": [{"name": "a"*80 + ".apk"}]})
                    return super().latest_variants(selected)
            slow = SlowFilterClient(mixed.pairs, second_next, second_new)
            bad_filter = replace(variant_app, asset_pattern=r"(a+)+b\.apk",
                                 release_channel="stable", release_tag="")
            self.assertFalse(managed_cycle(paths, config, [bad_filter, second], slow))
            self.assertIn("APK filename filter", read_status(paths["state"])["applications"][PACKAGE]["error"])
            # Healthy source was published while the rejected package was preserved.
            # False means incomplete cycle and accelerated retry, not publication failure.
            self.assertNotEqual(managed_pointer.readlink(), before)
            after = verify_current(managed_pointer.resolve(), managed_identity, [variant_app, second])
            self.assertEqual(after[PACKAGE], previous[PACKAGE])
            self.assertEqual({v[3] for v in after[second_id].values()}, {1, 2})
            self.assertEqual(sha256_file(managed_pointer / f"{second_id}_2.apk"), sha256_file(second_new))
            self.assertFalse((managed_pointer / f"{PACKAGE}_5.apk").exists())
            result = read_status(paths["state"])
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["publication"], "published")
            self.assertEqual(result["failed_sources"], 1)
            self.assertEqual(result["applications"][PACKAGE]["retained_versions"], 2)
            self.assertEqual(result["applications"][second_id]["status"], "new")
            self.assertEqual(result["last_success_at"], old_success)
            new_floor = read_object(paths["bootstrap"] / "initialized/floor.json")
            for slot in (PACKAGE, PACKAGE + "#2"):
                self.assertEqual(new_floor["packages"][slot], old_floor["packages"][slot])
            self.assertEqual(new_floor["packages"][second_id][3], 2)
            self.assertEqual(sha256_file(managed_key), key_hash)
            # Reversed source order, no new changes: preserve the pointer.
            before = managed_pointer.readlink()
            self.assertFalse(managed_cycle(paths, config, [second, variant_app], mixed))
            self.assertEqual(managed_pointer.readlink(), before)
            self.assertEqual(read_status(paths["state"])["publication"], "unchanged")
            # A local storage failure still blocks the entire transaction.
            with patch("updater.managed.stage", side_effect=OSError("fixture disk failure")):
                self.assertFalse(managed_cycle(paths, config, [variant_app, second], mixed))
            self.assertEqual(managed_pointer.readlink(), before)
            self.assertEqual(read_status(paths["state"])["status"], "failed")
            # Recover and publish the formerly rejected primary only after
            # all its variants pass; the failed attempt did not move its floor.
            fixed = MixedClient(variants((5, first_new), (3, originals[3])).pairs,
                                second_next, second_new)
            self.assertTrue(managed_cycle(paths, config, [variant_app, second], fixed))
            self.assertEqual(read_status(paths["state"])["status"], "success")
            self.assertEqual(sha256_file(managed_pointer / f"{PACKAGE}_5.apk"), sha256_file(first_new))
            self.assertEqual(sha256_file(managed_key), key_hash)
            import time
            self.assertGreater(prune_snapshots(paths["public"], now=time.time()+86401), 0)
            self.assertEqual(len(list((paths["public"] / "snapshots").iterdir())), 2)
            self.assertFalse(list(managed_data.rglob("*.apk")))
            self.assertTrue(list(managed_bulk.rglob("*.apk")))

            # Change the managed URL without GitHub access or changes to APKs,
            # the signing key, or the publication floor. A failed signing run
            # must leave the previous snapshot and its onboarding files live.
            before = managed_pointer.readlink()
            prior = verify_current(managed_pointer.resolve(), managed_identity, [variant_app, second])
            floor_path = paths["bootstrap"] / "initialized/floor.json"
            floor_bytes = floor_path.read_bytes()
            credentials_path = paths["bootstrap"] / "initialized/secrets/migration.json"
            credentials_bytes = credentials_path.read_bytes()
            old_link = (managed_pointer / "repo-link.txt").read_bytes()
            old_qr = (managed_pointer / "add-repo.png").read_bytes()
            new_config = dict(config, url="https://renamed.example/fdroid/repo")
            with patch("updater.managed.generate", side_effect=RepositoryError("fixture index failure")):
                self.assertFalse(managed_cycle(paths, new_config, [variant_app, second], None))
            self.assertEqual(managed_pointer.readlink(), before)
            self.assertEqual((managed_pointer / "repo-link.txt").read_bytes(), old_link)
            self.assertEqual((managed_pointer / "add-repo.png").read_bytes(), old_qr)
            self.assertEqual(floor_path.read_bytes(), floor_bytes)
            self.assertEqual(read_status(paths["state"])["published_url"], config["url"])
            self.assertTrue(managed_cycle(paths, new_config, [variant_app, second], None))
            self.assertNotEqual(managed_pointer.readlink(), before)
            new_identity = dict(managed_identity, repo_url=new_config["url"])
            self.assertEqual(verify_current(managed_pointer.resolve(), new_identity, [variant_app, second]), prior)
            self.assertEqual(sha256_file(managed_key), key_hash)
            self.assertEqual(credentials_path.read_bytes(), credentials_bytes)
            self.assertEqual(floor_path.read_bytes(), floor_bytes)
            self.assertEqual((managed_pointer / "repo-link.txt").read_text(),
                             new_config["url"] + "?fingerprint=" + new_identity["fingerprint"] + "\n")
            self.assertNotEqual((managed_pointer / "add-repo.png").read_bytes(), old_qr)
            self.assertEqual(read_status(paths["state"])["published_url"], new_config["url"])
            # Restart-equivalent cycle must accept the new signed URL with
            # unchanged bootstrap credentials, without churning the snapshot.
            renamed = managed_pointer.readlink()
            paused = [replace(variant_app, enabled=False), replace(second, enabled=False)]
            self.assertTrue(managed_cycle(paths, new_config, paused, None))
            self.assertEqual(managed_pointer.readlink(), renamed)

            # Custom branding publishes offline, with the original inventory and key.
            from io import BytesIO
            from updater.repo_icon import save_icon, reset_icon, icon_bytes as managed_icon_bytes
            custom = BytesIO()
            Image.new("RGBA", (256, 256), (29, 80, 140, 255)).save(custom, format="PNG")
            original_icon = (managed_pointer / "icons/icon.png").read_bytes()
            save_icon(paths["config"], custom.getvalue())
            desired = managed_icon_bytes(paths["config"])
            before = managed_pointer.readlink()
            with patch("updater.managed.generate", side_effect=RepositoryError("fixture index failure")):
                self.assertFalse(managed_cycle(paths, new_config, [variant_app, second], None))
            self.assertEqual(managed_pointer.readlink(), before)
            self.assertEqual((managed_pointer / "icons/icon.png").read_bytes(), original_icon)
            self.assertTrue(managed_cycle(paths, new_config, [variant_app, second], None))
            self.assertEqual((managed_pointer / "icons/icon.png").read_bytes(), desired)
            self.assertEqual(verify_current(managed_pointer.resolve(), new_identity, [variant_app, second]), prior)
            self.assertEqual(sha256_file(managed_key), key_hash)
            self.assertEqual(floor_path.read_bytes(), floor_bytes)
            custom_snapshot = managed_pointer.readlink()
            self.assertTrue(managed_cycle(paths, new_config, paused, None))
            self.assertEqual(managed_pointer.readlink(), custom_snapshot)
            reset_icon(paths["config"])
            self.assertTrue(managed_cycle(paths, new_config, [variant_app, second], None))
            self.assertEqual((managed_pointer / "icons/icon.png").read_bytes(), original_icon)
            self.assertEqual(verify_current(managed_pointer.resolve(), new_identity, [variant_app, second]), prior)
            self.assertEqual(sha256_file(managed_key), key_hash)

            # Single-command installation creates a distinct identity and signed floor.
            install_root = root / "install-root"
            ip, iu, istage, istate = (root / n for n in
                ("install-private", "install-public", "install-staging", "install-state"))
            for directory in (install_root, ip, iu, istage, istate):
                directory.mkdir()
            install_config = root / "install-apps.yml"
            install_config.write_text(yaml.safe_dump({"apps": [vars(app)]}))
            install_args = (install_config, install_root, ip, iu, istage, istate, URL, "Install fixture")
            installed = ensure_installed(*install_args, client=client_for(4, new_apk))
            self.assertEqual(installed["status"], "installed")
            self.assertNotEqual(installed["fingerprint"], fresh["fingerprint"])
            saved_key = sha256_file(install_root / "initialized/secrets/repo.keystore")
            saved_snapshot = (iu / "current").readlink()
            restarted = ensure_installed(*install_args)
            self.assertEqual(restarted["status"], "verified")
            self.assertEqual(restarted["fingerprint"], installed["fingerprint"])
            with self.assertRaises(RepositoryError):
                ensure_installed(*install_args[:6], "https://different.example/fdroid/repo", "Install fixture")
            with self.assertRaises(RepositoryError):
                fresh_install(*install_args, client=client_for(4, new_apk))
            self.assertEqual(saved_key, sha256_file(install_root / "initialized/secrets/repo.keystore"))
            self.assertEqual(saved_snapshot, (iu / "current").readlink())
            self.assertEqual(check_migrated(install_root / "initialized/legacy",
                install_root / "initialized/secrets", ip, iu, [app])["fingerprint"],
                installed["fingerprint"])

import importlib.util
import io
from pathlib import Path
import tarfile
import unittest

spec = importlib.util.spec_from_file_location(
    "notices", Path(__file__).resolve().parents[1] / "scripts/collect-source-notices.py")
notices = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notices)


class NoticeTests(unittest.TestCase):
    def test_notice_paths(self):
        for name in ("crate/LICENSE-MIT", "src/COPYING.LIB", "src/NOTICE"):
            self.assertTrue(notices.is_notice(name))
        for name in ("../LICENSE", "/LICENSE", "src/implementation.c"):
            self.assertFalse(notices.is_notice(name))

    def test_read_without_extracting(self):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as t:
            for name, data in (("x/LICENSE", b"notice"), ("../COPYING", b"unsafe"),
                               ("x/Cargo.toml", b'[package]\nname="x"\nlicense="MIT"\n')):
                m = tarfile.TarInfo(name)
                m.size = len(data)
                t.addfile(m, io.BytesIO(data))
        texts, metadata = notices.archive_notices(raw.getvalue())
        self.assertEqual(texts, {"x/LICENSE": b"notice"})
        self.assertEqual(metadata["license"], "MIT")

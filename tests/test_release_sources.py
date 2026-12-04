import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("release_sources",
    Path(__file__).resolve().parents[1] / "scripts/release-sources.py")
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)


class ReleaseSourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.package = "libxxf86vm"
        self.version = "1:1.1.4-1"
        self.source = self.directory / "libxxf86vm_1.1.4.orig.tar.gz"
        self.source.write_bytes(b"fixture source")
        self.dsc = self.directory / "libxxf86vm_1.1.4-1.dsc"
        self.dsc.write_text("Source:\tlibxxf86vm  \nVersion: 1:1.1.4-1 \nChecksums-Sha256:\n\t"
                            + self.checksum(self.source) + "\n")

    def checksum(self, path):
        return f"{hashlib.sha256(path.read_bytes()).hexdigest()} {path.stat().st_size} {path.name}"

    def record(self):
        return f"Package: {self.package}\nVersion: {self.version}\nChecksums-Sha256:\n " + (
            "\n ".join(self.checksum(p) for p in (self.dsc, self.source))) + "\n"

    def test_control_whitespace(self):
        collector.verify_source(self.package, self.version, self.directory)

    def test_signed_apt_index_checks_dsc_and_tarball(self):
        records = self.record()
        collector.verify_apt_source(self.package, self.version, self.directory, records)
        self.dsc.write_text("modified")
        with self.assertRaises(RuntimeError):
            collector.verify_apt_source(self.package, self.version, self.directory, records)

    def test_wrong_version_and_tampered_source(self):
        records = self.record()
        with self.assertRaises(RuntimeError):
            collector.verify_apt_source(self.package, "1:1.1.4-2", self.directory, records)
        self.source.write_bytes(b"wrong")
        with self.assertRaises(RuntimeError):
            collector.verify_apt_source(self.package, self.version, self.directory, records)

    def test_multiple_records(self):
        records = self.record().replace("Version: 1:1.1.4-1", "Version: 1:1.1.4-2") + "\n" + self.record()
        collector.verify_apt_source(self.package, self.version, self.directory, records)

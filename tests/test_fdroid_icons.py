import io
from types import SimpleNamespace
import unittest
import zipfile

from PIL import Image
from updater.fdroid_icons import png_resource, resolved_rasters


class IconTests(unittest.TestCase):
    def raster(self, kind, size=(72, 72)):
        buf = io.BytesIO()
        Image.new("RGBA", size, (10, 20, 30, 255)).save(buf, kind)
        return buf.getvalue()

    def test_resolved_shortened_paths_and_webp(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("res/o-.png", self.raster("PNG", (192, 192)))
            archive.writestr("res/Ab.webp", self.raster("WEBP"))
            archive.writestr("res/BW.xml", b"xml")
            archive.writestr("res/unrelated.png", self.raster("PNG"))
            archive.writestr("res/too-big.png", self.raster("PNG", (2049, 1)))
            archive.writestr("res/fake.png", b"not an image")
        def conf(dpi):
            return SimpleNamespace(get_density=lambda: dpi)
        def resolve(rid):
            self.assertEqual(rid, 0x7F0E0002)
            return [(conf(640), "res/o-.png"), (conf(240), "res/Ab.webp"),
                    (conf(65534), "res/BW.xml"), (conf(120), "res/too-big.png")]
        apk = SimpleNamespace(get_attribute_value=lambda *a: "@7F0E0002",
                              get_android_resources=lambda: SimpleNamespace(get_resolved_res_configs=resolve))
        with zipfile.ZipFile(buf) as archive:
            icons = resolved_rasters(apk, archive)
            self.assertEqual(set(icons), {"640", "240"})
            for dpi, size in (("640", (192, 192)), ("240", (72, 72))):
                with Image.open(io.BytesIO(icons[dpi])) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertEqual(image.size, size)
            self.assertIsNone(png_resource(archive, "../outside.png"))
            self.assertIsNone(png_resource(archive, "res/fake.png"))
            self.assertIsNone(png_resource(archive, "res/too-big.png"))
            apk.get_attribute_value = lambda *a: "@not-a-resource"
            self.assertEqual(resolved_rasters(apk, archive), {})

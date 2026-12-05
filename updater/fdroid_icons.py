"""Resolve shortened APK launcher resources for fdroidserver 2.4.2."""
import io
import logging
from pathlib import Path
import re
import sys
import subprocess
import tempfile
import zipfile

from PIL import Image

MAX_BYTES = 4 * 1024 * 1024
MAX_SIDE = 2048
DENSITIES = (120, 160, 213, 240, 320, 480, 640)
RESOURCE = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9_.+-]*/)+[A-Za-z0-9_][A-Za-z0-9_.+-]*\.(?:png|webp)", re.IGNORECASE)


def png_resource(archive, name):
    """Read an exact, bounded ZIP resource without extracting arbitrary files."""
    if not isinstance(name, str) or not RESOURCE.fullmatch(name):
        return None
    try:
        matches = [item for item in archive.infolist() if item.filename == name]
        if len(matches) != 1 or not 0 < matches[0].file_size <= MAX_BYTES:
            return None
        with archive.open(matches[0]) as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) != matches[0].file_size:
            return None
        with Image.open(io.BytesIO(raw)) as image:
            if (image.format not in ("PNG", "WEBP")
                    or getattr(image, "n_frames", 1) != 1
                    or not 0 < image.width <= MAX_SIDE
                    or not 0 < image.height <= MAX_SIDE):
                return None
            resolution = min(image.size)
            rgba = image.convert("RGBA")
            rgba.thumbnail((512, 512), Image.Resampling.LANCZOS)
            clean = Image.new("RGBA", rgba.size)
            clean.paste(rgba)
            output = io.BytesIO()
            clean.save(output, "PNG")
            return resolution, output.getvalue()
    except (OSError, ValueError, RuntimeError, NotImplementedError, KeyError,
            zipfile.BadZipFile, Image.DecompressionBombError):
        return None


def resolved_rasters(apk, archive):
    """Use only the raster variants of the manifest's application icon ID."""
    reference = apk.get_attribute_value("application", "icon")
    if not isinstance(reference, str) or not re.fullmatch(r"@[0-9a-fA-F]{8}", reference):
        return {}
    resources = apk.get_android_resources()
    if resources is None:
        return {}
    candidates = resources.get_resolved_res_configs(int(reference[1:], 16))
    selected = {}
    for config, name in list(candidates)[:64]:
        raster = png_resource(archive, name)
        if raster is None:
            continue
        resolution, png = raster
        density = config.get_density()
        if density not in DENSITIES:
            density = min(DENSITIES, key=lambda value: abs(value - resolution * 160 / 48))
        old = selected.get(str(density))
        if old is None or (resolution, name) > old[:2]:
            selected[str(density)] = (resolution, name, png)
    return {density: item[2] for density, item in selected.items()}


def render_xml_icon(path, package, digest):
    """Render in a bounded child; fail closed if confinement is unavailable."""
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        return None
    if not isinstance(package, str) or not re.fullmatch(r"[A-Za-z0-9_.]+", package):
        return None
    size = 192 * 192 * 4
    try:
        with open(path, "rb") as source, tempfile.TemporaryFile() as output:
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).with_name("icon_worker.py")),
                 package, digest], stdin=source, stdout=output, stderr=subprocess.DEVNULL,
                cwd="/tmp", env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
                                 "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
                close_fds=True, timeout=12, check=False)
            if result.returncode:
                # The worker emits no parser-derived error text. A fixed phase
                # or signal number is enough to diagnose a confined failure.
                phases = {10: "dependency initialization", 11: "confinement",
                          12: "input verification", 13: "resource parsing",
                          14: "drawable resolution", 15: "rendering",
                          16: "output validation"}
                level = logging.INFO if result.returncode in (12, 14, 15) else logging.WARNING
                logging.log(level, "XML icon worker refused %s: %s (exit %d)",
                            package, phases.get(result.returncode, "worker terminated"),
                            result.returncode)
                return None
            output.seek(0)
            pixels = output.read(size + 1)
        if len(pixels) != size:
            return None
        # The child returns fixed-size raw pixels, not a compressed image.
        # Avoid decoding an untrusted child-generated PNG in the parent.
        with Image.frombytes("RGBA", (192, 192), pixels) as image:
            out = io.BytesIO()
            image.save(out, "PNG")
            return out.getvalue()
    except subprocess.TimeoutExpired:
        logging.warning("XML icon worker timed out for %s", package)
        return None
    except (OSError, ValueError):
        logging.warning("XML icon worker I/O failure for %s", package)
        return None


def install_compatibility(update, common):
    """Extend the stock extractor in this subprocess only, before signing."""
    supported = getattr(update, "screen_densities", ())
    if not supported or not all(isinstance(density, str) for density in supported):
        logging.warning("APK icon compatibility adapter not needed or unsupported")
        return
    original = update.extract_apk_icons

    def extract(icon_filename, apk, archive, repo_dir):
        missing = original(icon_filename, apk, archive, repo_dir)
        if apk.get("icon"):
            return missing
        try:
            parsed = common.get_androguard_APK(archive.filename)
            images = resolved_rasters(parsed, archive)
        except Exception:
            images = {}
        if not images and "640" in missing:
            png = render_xml_icon(archive.filename, apk.get("packageName"), apk.get("hash"))
            if png is not None:
                images = {"640": png}
            else:
                logging.info("No supported APK icon for %s", apk.get("packageName", "?"))
        for density, png in images.items():
            if density not in missing:
                continue
            directory = Path(update.get_icon_dir(repo_dir, density))
            directory.mkdir(parents=True, exist_ok=True)
            (directory / icon_filename).write_bytes(png)
            apk["icons"][density] = icon_filename
            missing.remove(density)
        if apk["icons"]:
            apk["icon"] = icon_filename
        return missing

    update.extract_apk_icons = extract


def main():
    from fdroidserver import common, update
    from fdroidserver.__main__ import main as fdroid_main

    install_compatibility(update, common)
    sys.argv[1:1] = ["update"]
    fdroid_main()


if __name__ == "__main__":
    main()

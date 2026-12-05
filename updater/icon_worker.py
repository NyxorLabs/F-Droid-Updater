"""Render one verified APK from stdin; emit exactly 192x192 raw RGBA bytes."""
import codecs
import hashlib
import logging
import os
from pathlib import Path
import re
import socket
import stat
import sys

# -I ignores caller PYTHONPATH. Import only from the trusted installed code dir.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from icon_sandbox import confine, RAW_SIZE

# Fixed exit codes are safe to report; never expose APK-controlled exception text.
phase = 10


def probe(path):
    confine()
    def denied(operation):
        try:
            operation()
        except PermissionError:
            return
        raise RuntimeError("Sandbox operation unexpectedly allowed")
    denied(lambda: os.open(path, os.O_RDONLY))
    denied(lambda: socket.socket())
    denied(lambda: os.kill(os.getppid(), 0))
    sys.stdout.buffer.write(b"PASS")


def main():
    global phase
    if len(sys.argv) == 3 and sys.argv[1] == "--probe":
        probe(sys.argv[2])
        return
    if len(sys.argv) != 3:
        raise ValueError("Invalid worker arguments")
    package, digest = sys.argv[1:]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid digest")
    # Load trusted Python and native dependencies before confinement; never
    # read a byte of the APK until the syscall filter has succeeded.
    from android_icon import Resources, Canvas, draw_icon, NS, need, MIB
    from PIL import Image, PngImagePlugin
    from lxml import etree, _elementpath
    # ZIP and Android resource tables use these codecs, including UTF-16
    # without a BOM. Import them before denying filesystem opens.
    for encoding in ("ascii", "utf-8", "utf-16", "utf-16-le", "utf-16-be", "cp437"):
        codecs.lookup(encoding)
        "A".encode(encoding).decode(encoding)
    # Exercise lxml's XPath helper and the operations used by AXMLPrinter.
    manifest = etree.Element("manifest")
    etree.SubElement(manifest, "application").set("package", "fixture")
    manifest.findall("application")
    # Only the trusted Cairo PNG stream is decoded. Avoid importing every
    # optional Pillow plugin (and its dependencies) into the limited worker.
    Image.preinit()
    logging.disable(logging.CRITICAL)
    # Prewarm codec/path/PNG code that could otherwise perform lazy imports.
    class Empty:
        def value(self, spec):
            return spec
    with Canvas() as canvas:
        draw_icon(canvas, Empty(), "#FFFFFFFF", "icon", "aosp")
        canvas.pixels()
        canvas.path("M1,1 A2,2 0 0 1 4,4 Q5,5 6,6 Z")
    phase = 11
    confine()
    phase = 12
    source = sys.stdin.buffer
    st = os.fstat(source.fileno())
    need(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= 128*MIB, "APK size/type limit")
    need(hashlib.file_digest(source, "sha256").hexdigest() == digest, "APK digest mismatch")
    source.seek(0)
    phase = 13
    resources = Resources(source)
    try:
        need(resources.package == package, "APK package mismatch")
        # Prefer the manifest's primary icon. A round icon is a fallback,
        # not a reason to search unrelated files from the APK.
        failure = 14
        for attr in ("icon", "roundIcon"):
            ref = resources.application.get(NS + attr)
            if ref is None:
                continue
            try:
                phase = 14
                drawable = resources.drawable(ref)
                phase = 15
                with Canvas() as canvas:
                    draw_icon(canvas, resources, drawable, "icon", "aosp")
                    pixels = canvas.pixels()
                phase = 16
                need(len(pixels) == RAW_SIZE, "Unexpected output size")
                sys.stdout.buffer.write(pixels)
                sys.stdout.buffer.flush()
                return
            except (ValueError, KeyError, TypeError):
                failure = max(failure, phase)
        phase = failure
        raise ValueError("Unsupported Android XML icon")
    finally:
        resources.zip.close()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never pass parser-controlled error strings or APK contents to logs.
        sys.exit(phase)

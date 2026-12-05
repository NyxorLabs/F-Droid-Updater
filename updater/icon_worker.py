"""Render one verified APK from stdin; emit exactly 192x192 raw RGBA bytes."""
import hashlib
import os
from pathlib import Path
import re
import socket
import stat
import sys

# -I ignores caller PYTHONPATH. Import only from the trusted installed code dir.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from icon_sandbox import confine, RAW_SIZE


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
    Image.init()
    # Prewarm codec/path/PNG code that could otherwise perform lazy imports.
    class Empty:
        def value(self, spec):
            return spec
    with Canvas() as canvas:
        draw_icon(canvas, Empty(), "#FFFFFFFF", "icon", "aosp")
        canvas.pixels()
        canvas.path("M1,1 A2,2 0 0 1 4,4 Q5,5 6,6 Z")
    confine()
    source = sys.stdin.buffer
    st = os.fstat(source.fileno())
    need(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= 128*MIB, "APK size/type limit")
    need(hashlib.file_digest(source, "sha256").hexdigest() == digest, "APK digest mismatch")
    source.seek(0)
    resources = Resources(source)
    try:
        need(resources.package == package, "APK package mismatch")
        # Prefer the manifest's primary icon. A round icon is a fallback,
        # not a reason to search unrelated files from the APK.
        for attr in ("icon", "roundIcon"):
            try:
                drawable = resources.drawable(resources.application.get(NS + attr))
                with Canvas() as canvas:
                    draw_icon(canvas, resources, drawable, "icon", "aosp")
                    pixels = canvas.pixels()
                need(len(pixels) == RAW_SIZE, "Unexpected output size")
                sys.stdout.buffer.write(pixels)
                return
            except (ValueError, KeyError, TypeError):
                continue
        raise ValueError("Unsupported Android XML icon")
    finally:
        resources.zip.close()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never pass parser-controlled error strings or APK contents to logs.
        sys.exit(2)

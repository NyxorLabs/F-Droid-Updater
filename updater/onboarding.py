"""Generate public connection files from the verified repository identity."""
from io import BytesIO
import re

import qrcode

from .repository import RepositoryError, valid_url


def connection_files(data):
    url, fingerprint = data["repo_url"], data["fingerprint"]
    if not valid_url(url) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise RepositoryError("Invalid trusted repository connection identity")
    link = url + "?fingerprint=" + fingerprint
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=6, border=4)
    qr.add_data(link)
    qr.make(fit=True)
    stream = BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(stream, format="PNG")
    return {"repo-link.txt": (link + "\n").encode("utf-8"),
            "add-repo.png": stream.getvalue()}


def write_connection(repo, files):
    for name, content in files.items():
        path = repo / name
        with path.open("xb") as handle:
            handle.write(content)
        path.chmod(0o644)


def connection_state(repo, files):
    """Distinguish old snapshots without either file from corrupted helpers."""
    paths = [repo / name for name in files]
    if all(not p.exists() and not p.is_symlink() for p in paths):
        return False
    for name, content in files.items():
        path = repo / name
        if (path.is_symlink() or not path.is_file()
                or path.stat().st_size != len(content) or path.read_bytes() != content):
            raise RepositoryError("Generated onboarding file mismatch")
    return True

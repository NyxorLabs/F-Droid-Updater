"""Bound filename regex evaluation without changing Python re semantics.

One child per pattern/batch; no inherited service environment, and no shell.
The worker receives only names and the pattern, never APKs or signing data.
This is a resource boundary, not a filesystem or network sandbox.
"""
import json
import subprocess
import sys

MATCH_TIMEOUT = 2
MAX_NAMES = 1000
MAX_NAME_LENGTH = 1024
MAX_PATTERN_LENGTH = 256


class FilterError(ValueError):
    """Invalid or resource-limited filename matching."""


_WORKER = """
import json
import re
import sys
if sys.platform == 'linux':
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (128 * 1024**2, 128 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
pattern, names = json.load(sys.stdin)
compiled = re.compile(pattern)
print(json.dumps([i for i, name in enumerate(names) if compiled.fullmatch(name)]))
"""


def matching_indices(pattern, names):
    names = tuple(names)
    if not isinstance(pattern, str) or not 1 <= len(pattern) <= MAX_PATTERN_LENGTH:
        raise FilterError("Invalid APK filename filter")
    if len(names) > MAX_NAMES or any(not isinstance(n, str) or len(n) > MAX_NAME_LENGTH for n in names):
        raise FilterError("APK filename matching input exceeds limits")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-c", _WORKER],
            input=json.dumps([pattern, names]), text=True, encoding="utf-8",
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            cwd="/tmp" if sys.platform == "linux" else None,
            close_fds=True, timeout=MATCH_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        # subprocess.run kills and waits for the child before raising.
        raise FilterError("APK filename filter exceeded matching time limit") from None
    except OSError:
        raise FilterError("APK filename matching worker unavailable") from None
    if result.returncode:
        raise FilterError("APK filename filter failed or exceeded resource limits")
    try:
        indices = json.loads(result.stdout)
        if (not isinstance(indices, list)
                or any(type(i) is not int or not 0 <= i < len(names) for i in indices)
                or indices != sorted(set(indices))):
            raise ValueError()
    except (ValueError, TypeError):
        raise FilterError("Invalid APK filename matching result") from None
    return indices

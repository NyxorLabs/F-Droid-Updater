"""Non-root container entrypoint; synthesize NSS identity only when necessary."""
import grp
import os
from pathlib import Path
import pwd
import sys
import tempfile

NSS_LIBRARY = "libnss_wrapper.so"
NSS_KEYS = ("LD_PRELOAD", "NSS_WRAPPER_PASSWD", "NSS_WRAPPER_GROUP")


def lookup(function, number):
    try:
        return function(number)
    except KeyError:
        return None


def unique_name(prefix, number, used):
    name = f"{prefix}{number}"
    while name in used:
        name += "_"
    return name


def identity_environment():
    uid, gid = os.geteuid(), os.getegid()
    if uid == 0 or gid == 0:
        raise ValueError("Use a non-root UID and GID (both nonzero)")
    account = lookup(pwd.getpwuid, uid)
    group = lookup(grp.getgrgid, gid)
    if account is not None and group is not None and account.pw_gid == gid:
        return {"USER": account.pw_name, "LOGNAME": account.pw_name}
    # Private files are not shared with application volumes or published APKs.
    # No system account, filesystem ownership, or kernel credentials change.
    directory = Path(tempfile.mkdtemp(prefix="fdroid-nss-", dir="/tmp"))
    passwd = Path("/etc/passwd").read_text().splitlines()
    groups = Path("/etc/group").read_text().splitlines()
    name = account.pw_name if account else unique_name("fdroid_u", uid, {p.split(":")[0] for p in passwd})
    group_name = group.gr_name if group else unique_name("fdroid_g", gid, {p.split(":")[0] for p in groups})
    home = directory / "home"
    home.mkdir(mode=0o700)
    passwd = [line for line in passwd if line.split(":")[0] != name]
    passwd.append(f"{name}:x:{uid}:{gid}:F-Droid Updater:{home}:/usr/sbin/nologin")
    if group is None:
        groups.append(f"{group_name}:x:{gid}:")
    for filename, lines in (("passwd", passwd), ("group", groups)):
        path = directory / filename
        with path.open("x", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        path.chmod(0o600)
    return {"LD_PRELOAD": NSS_LIBRARY, "NSS_WRAPPER_PASSWD": str(directory / "passwd"),
            "NSS_WRAPPER_GROUP": str(directory / "group"), "HOME": str(home),
            "USER": name, "LOGNAME": name}


def tool_identity_environment():
    """Pass only our NSS settings to tools that deliberately sanitize their env."""
    if os.environ.get("LD_PRELOAD") != NSS_LIBRARY:
        return {}
    if not all(os.environ.get(key) for key in NSS_KEYS):
        return {}
    return {key: os.environ[key] for key in NSS_KEYS}


def tool_environment(home, *, temporary=None):
    """Build an allowlisted environment; never copy service credentials.

    Tools in the supported Debian container are installed in system paths.
    Preserve the synthetic NSS identity required by arbitrary non-root UIDs.
    HOME and TMPDIR are selected by the caller, not the inherited environment.
    """
    return {"PATH": "/usr/bin:/bin", "HOME": str(home),
            "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
            "TMPDIR": str(temporary if temporary is not None else "/tmp"),
            **tool_identity_environment()}


def main():
    try:
        os.umask(0o077)
        env = os.environ.copy()
        env.update(identity_environment())
        args = sys.argv[1:]
        if args[:1] == ["--exec"]:
            command = args[1:]
            if not command:
                raise ValueError("Missing executable")
        else:
            command = [sys.executable, "-m", "updater", *args]
        os.execvpe(command[0], command, env)
    except (OSError, ValueError) as exc:
        print(f"Runtime startup: {exc}; UID={os.geteuid()} GID={os.getegid()}. "
              "Provide writable /tmp for an unknown user or group.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

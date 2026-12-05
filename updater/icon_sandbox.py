"""Fail-closed Linux seccomp allowlist for a single icon subprocess.

No new filesystem descriptors, sockets, processes, signaling or process-memory
access after activation. Only inherited APK (read-only), result file and
/dev/null descriptors. This is not a sandbox for the existing fdroidserver
scanner or a guarantee against kernel vulnerabilities.
"""
import ctypes as C
import errno
import resource

# Explicit allowlist; no open/openat, socket, exec, clone, ptrace, kill,
# process_vm_readv, io_uring, pidfd, or filesystem mutation calls.
SYSCALLS = (
    "read", "write", "pread64", "writev", "close", "lseek", "fstat",
    "newfstatat", "fcntl", "mmap", "mprotect", "munmap", "mremap",
    "brk", "madvise", "rt_sigaction", "rt_sigprocmask", "rt_sigreturn",
    "sigaltstack", "futex", "clock_gettime", "gettimeofday", "getrandom",
    "getpid", "getppid", "gettid", "getuid", "geteuid", "getgid", "getegid",
    "sched_getaffinity", "exit", "exit_group",
)
RAW_SIZE = 192 * 192 * 4


def confine():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2, 384 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (5, 6))
    resource.setrlimit(resource.RLIMIT_FSIZE, (RAW_SIZE, RAW_SIZE))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    lib = C.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [C.c_uint32]
    lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_release.argtypes = [C.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = C.c_int
    lib.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
    lib.seccomp_rule_add.restype = C.c_int
    lib.seccomp_attr_set.argtypes = [C.c_void_p, C.c_int, C.c_uint32]
    lib.seccomp_attr_set.restype = C.c_int
    lib.seccomp_load.argtypes = [C.c_void_p]
    lib.seccomp_load.restype = C.c_int
    # Return EPERM for every syscall not explicitly allowed.
    ctx = lib.seccomp_init(0x00050000 | errno.EPERM)
    if not ctx:
        raise RuntimeError("Cannot create icon seccomp filter")
    try:
        # Apply the filter to every thread, including any started by imports.
        if lib.seccomp_attr_set(ctx, 4, 1) != 0:
            raise RuntimeError("Cannot enable seccomp thread synchronization")
        for name in SYSCALLS:
            nr = lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            if nr < 0 or lib.seccomp_rule_add(ctx, 0x7fff0000, nr, 0) != 0:
                raise RuntimeError("Cannot configure icon seccomp filter")
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("Cannot activate icon seccomp filter")
    finally:
        lib.seccomp_release(ctx)

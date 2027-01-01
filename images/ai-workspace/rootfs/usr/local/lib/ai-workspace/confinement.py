"""Gives up privileges for good: capabilities and dangerous system calls.

Codex and Claude Code sandbox their commands with bubblewrap, which needs unprivileged user
namespaces. Docker's default seccomp profile forbids those, and Runtipi cannot ship a custom
profile. So the container starts without Docker's profile and installs this filter instead. It
allows namespaces and mounts, and refuses the rest of what Docker refuses, plus the netfilter
interfaces, which are the usual way from a user namespace to a kernel exploit.
"""

import ctypes
import errno
import re

import seccomp

REFUSED = """
acct add_key bpf clock_adjtime clock_settime create_module delete_module fanotify_init finit_module fsconfig
fsmount fsopen fspick get_kernel_syms init_module io_uring_enter io_uring_register io_uring_setup ioperm iopl
kcmp kexec_file_load kexec_load keyctl lookup_dcookie mbind migrate_pages mount_setattr move_mount move_pages
nfsservctl open_by_handle_at open_tree perf_event_open query_module quotactl quotactl_fd reboot request_key
set_mempolicy settimeofday swapoff swapon sysfs syslog _sysctl uselib userfaultfd ustat vhangup
""".split()

AF_UNIX, AF_INET, AF_INET6, AF_NETLINK, NETLINK_NETFILTER = 1, 2, 10, 16, 12
# IP(6)T_SO_SET_REPLACE and _ADD_COUNTERS, their arptables and ebtables siblings: the old netfilter interface.
NETFILTER_OPTIONS = [(0, 64), (0, 65), (41, 64), (41, 65), (0, 96), (0, 97), (0, 128), (0, 129)]

PR_CAPBSET_DROP = 24
PR_CAP_AMBIENT, PR_CAP_AMBIENT_CLEAR_ALL = 47, 4
CAP_SETPCAP, CAP_NET_ADMIN = 8, 12


def drop_capabilities():
    """Removes NET_ADMIN and SETPCAP from the bounding set. The next exec loses them, and nothing gets them back."""
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(PR_CAP_AMBIENT, PR_CAP_AMBIENT_CLEAR_ALL, 0, 0, 0)
    for capability in (CAP_NET_ADMIN, CAP_SETPCAP):
        if libc.prctl(PR_CAPBSET_DROP, capability, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "could not drop a capability")


def equals(index, value):
    """These arguments are ints: the kernel ignores their upper half, so the filter must as well."""
    return seccomp.Arg(index, seccomp.MASKED_EQ, 0xFFFFFFFF, value)


def syscall_filter():
    rules = seccomp.SyscallFilter(defaction=seccomp.ALLOW)
    refuse = seccomp.ERRNO(errno.EPERM)
    for name in REFUSED:
        try:
            rules.add_rule(refuse, name)
        except (RuntimeError, ValueError, OSError):
            pass  # This architecture has no such call.
    # Its flags are out of a filter's sight. libc falls back to clone.
    rules.add_rule(seccomp.ERRNO(errno.ENOSYS), "clone3")
    allowed = (AF_UNIX, AF_INET, AF_INET6, AF_NETLINK)
    for number in range(AF_NETLINK):
        if number not in allowed:
            rules.add_rule(refuse, "socket", equals(0, number))
    rules.add_rule(refuse, "socket", seccomp.Arg(0, seccomp.GT, AF_NETLINK))
    rules.add_rule(refuse, "socket", equals(0, AF_NETLINK), equals(2, NETLINK_NETFILTER))
    for level, option in NETFILTER_OPTIONS:
        rules.add_rule(refuse, "setsockopt", equals(1, level), equals(2, option))
    return rules


def status(pid="self"):
    with open(f"/proc/{pid}/status") as file:
        return dict(re.findall(r"^(\w+):\s*(.*)$", file.read(), re.M))


def confine():
    drop_capabilities()
    syscall_filter().load()

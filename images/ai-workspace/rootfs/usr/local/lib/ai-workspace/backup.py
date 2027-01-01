"""Encrypted backups. They are encrypted to the owner's SSH public keys, so this machine cannot read them back."""

import os
import re
import subprocess
import sys
import tarfile
import time
import zlib
from datetime import datetime

import common

KEYS = common.RUN / "ssh/authorized_keys"
KEEP = 2
EVERY = 24 * 3600
NAME = re.compile(r"ai-workspace-\d{8}-\d{6}\.tar\.gz\.age")
# Re-creatable content, by folder name anywhere and by path in the home folder.
SKIP_NAMES = {"node_modules", "__pycache__", ".venv"}
SKIP_PATHS = {".cache", ".npm", ".cargo/registry", ".cargo/git", "go/pkg", ".local/share/mise", ".local/share/uv",
              ".local/share/ai-workspace/agents", ".local/share/ai-workspace/bin", ".rustup"}
# The last entry of every archive. Without it, the archive was cut off.
END = "ai-workspace-backup-end"


class Problem(Exception):
    pass


def recipients():
    """age understands Ed25519 and RSA keys, but neither ECDSA nor security keys."""
    keys = [line for line in KEYS.read_text().splitlines() if line.startswith(("ssh-ed25519 ", "ssh-rsa "))] if KEYS.exists() else []
    # age is stricter than SSH, for one with short RSA keys, and a single key it refuses would end the backup.
    usable = [key for key in keys if subprocess.run(["age", "-r", key], stdin=subprocess.DEVNULL, capture_output=True).returncode == 0]
    for key in keys:
        if key not in usable:
            print(f"backup: age cannot use the key {key[:24]}...{key[-8:]}, so it will not open this backup", file=sys.stderr, flush=True)
    if not usable:
        raise Problem("backups need an Ed25519 key, or an RSA key of 2048 bits or more, in the SSH public keys setting")
    return usable


def included(info):
    path = info.name.removeprefix("dev/")
    if path in SKIP_PATHS or info.name.rsplit("/", 1)[-1] in SKIP_NAMES:
        return None
    # Rust build output, recognised by the marker Cargo leaves in it.
    if info.isdir() and info.name.endswith("/target") and os.path.exists(f"/home/{info.name}/CACHEDIR.TAG"):
        return None
    return info if info.isreg() or info.isdir() or info.issym() or info.islnk() else None


def create(stream):
    """Writes an encrypted archive of the home folder, projects included, to a binary stream."""
    arguments = [part for key in recipients() for part in ("-r", key)]
    age = subprocess.Popen(["age", *arguments], stdin=subprocess.PIPE, stdout=stream)
    skipped = []
    try:
        with tarfile.open(fileobj=age.stdin, mode="w|gz", compresslevel=3) as tar:
            add(tar, str(common.HOME), "dev", skipped)
            tar.addfile(tarfile.TarInfo(END))
        age.stdin.close()
    except BaseException:
        age.kill()
        age.wait()
        raise
    if age.wait() != 0:
        raise Problem("age could not encrypt the backup")
    return skipped


def add(tar, path, name, skipped):
    """Like tar.add, but a file that disappears or changes size meanwhile does not end the backup."""
    try:
        info = tar.gettarinfo(path, name)
        info = info and included(info)
        if info is None:
            return
        if info.isreg():
            with open(path, "rb") as file:
                info.size = os.fstat(file.fileno()).st_size
                tar.addfile(info, Padded(file, info.size))
        else:
            tar.addfile(info)
        children = sorted(os.listdir(path)) if info.isdir() else []
    except (FileNotFoundError, PermissionError) as error:
        skipped.append(str(error.filename))
        return
    for child in children:
        add(tar, f"{path}/{child}", f"{name}/{child}", skipped)


class Padded:
    """Returns exactly the announced number of bytes, even if the file was cut short."""

    def __init__(self, file, size):
        self.file, self.left = file, size

    def read(self, count):
        count = min(count, self.left)
        data = self.file.read(count)
        self.left -= count
        return data + bytes(count - len(data))


def existing():
    return sorted(path for path in common.BACKUPS.iterdir() if NAME.fullmatch(path.name))


def create_file():
    """Writes a backup into the app's data folder, where Runtipi's own backup picks it up."""
    target = common.BACKUPS / f"ai-workspace-{datetime.now():%Y%m%d-%H%M%S}.tar.gz.age"
    temporary = target.with_suffix(".partial")
    try:
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            skipped = create(file)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    for old in existing()[:-KEEP]:
        old.unlink()
    return target, skipped


def inside_home(name):
    """The path of an archive member. Links that already exist must not lead it out of the home folder."""
    path = common.HOME.parent / name
    parent = os.path.realpath(path.parent)
    home = os.path.realpath(common.HOME)
    if ".." in path.parts or not (parent == home or parent.startswith(f"{home}/")):
        raise Problem(f"this is not an AI Workspace backup: {name}")
    return path


def restore(stream):
    """Unpacks a decrypted archive over the home folder. It runs as the agents' user, never as root."""
    count, folders, complete = 0, [], False
    try:
        with tarfile.open(fileobj=stream, mode="r|gz") as tar:
            for member in tar:
                if member.name == END:
                    complete = True
                elif member.name != common.HOME.name:
                    extract(tar, member, folders)
                    count += 1
    except (tarfile.TarError, EOFError, zlib.error, OSError) as error:
        raise Problem(f"the restore stopped after {count} files and folders: {error}") from error
    finally:
        for path, mode in reversed(folders):
            if path.is_dir() and not path.is_symlink():
                os.chmod(path, mode)
    if not complete:
        raise Problem(f"the archive is cut off. {count} files and folders were restored, the rest is missing")
    return count


def extract(tar, member, folders):
    path = inside_home(member.name)
    if member.islnk():
        inside_home(member.linkname)
    mode = member.mode & 0o777
    if member.isdir():
        folders.append((path, mode))
        mode |= 0o700
    if path.is_dir() and not path.is_symlink():
        if not member.isdir():  # A folder took the place of this file. What is in it may be newer work.
            path.rename(path.with_name(f"{path.name}.before-restore-{time.time_ns()}"))
    elif path.is_symlink() or path.exists():
        path.unlink()  # Git, for one, keeps read-only files that cannot be written over.
    # Links may point anywhere, as they did before.
    tar.extract(member.replace(mode=mode, uid=None, gid=None, uname=None, gname=None, deep=False), common.HOME.parent, filter="fully_trusted")


def schedule():
    for stale in common.BACKUPS.glob("*.partial"):
        stale.unlink()
    while True:
        made = existing()
        due = made[-1].stat().st_mtime + EVERY if made else time.time() + 600
        time.sleep(max(0, min(due - time.time(), EVERY)))
        try:
            target, skipped = create_file()
            print(f"backup: wrote {target.name} ({target.stat().st_size >> 20} MiB), skipped {len(skipped)} files", flush=True)
        except (Problem, OSError) as error:
            print(f"backup: failed: {error}", file=sys.stderr, flush=True)
            time.sleep(3600)

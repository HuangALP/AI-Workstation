"""Offline inspection of a reviewed, full, ordinary Git checkout, not a sandbox."""

from functools import wraps
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess


def _guard(operation):
    @wraps(operation)
    def guarded(*args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except (OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError("Invalid or changed Git source") from exc
    return guarded


def _plain(path, directory=False):
    if path.drive.startswith("\\\\"):
        raise ValueError("Network path")
    for item in [*reversed(path.parents), path]:
        info = item.lstat()
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Reparse point")
        if item == path and not directory:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Expected a single regular file")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError("Invalid directory")
    return info


def _blob(data):
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


class Source:
    @_guard
    def __init__(self, repo: Path, target: str):
        if not re.fullmatch("[0-9a-f]{40}", target):
            raise ValueError("Expected a full commit ID")
        self.repo = Path.cwd() / repo
        self.target = target
        self.trees = {}
        self.check()
        self.history = set(self._git("rev-list", "--first-parent", target).decode().splitlines())
        if target not in self.history:
            raise ValueError("Not a commit")

    def _git(self, *args):
        # Plumbing only. Never run status, diff, checkout, filters or repository code.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1",
                   GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
        command = ["git", "--no-pager", "--git-dir=.git", "--work-tree=.",
                   "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
                   "-c", "core.untrackedCache=false", *args]
        result = subprocess.run(command, cwd=self.repo, env=env, timeout=30, check=True,
                                stdin=subprocess.DEVNULL, capture_output=True)
        if result.stderr:
            raise ValueError("Git diagnostic")
        return result.stdout

    def _tree(self, commit):
        if commit not in self.trees:
            tree = {}
            for entry in self._git("ls-tree", "-rz", commit).split(b"\0")[:-1]:
                meta, name = entry.decode().split("\t", 1)
                mode, kind, oid = meta.split()
                if (kind != "blob" or mode not in ("100644", "100755")
                        or "\\" in name or ":" in name or name in tree
                        or any(p.lower() in ("", ".", "..", ".git") for p in name.split("/"))):
                    raise ValueError("Unsupported tree entry")
                tree[name] = (mode, oid)
            self.trees[commit] = tree
        return self.trees[commit]

    def _working(self, name):
        mode, oid = self._tree(self.target)[name]
        path = self.repo / name
        info = _plain(path)
        if os.name != "nt" and bool(info.st_mode & stat.S_IXUSR) != (mode == "100755"):
            raise ValueError("Changed executable mode")
        if _blob(path.read_bytes()) != oid:
            raise ValueError("Changed working file")

    @_guard
    def check(self):
        git = self.repo / ".git"
        for name in ("objects", "refs"):
            _plain(git / name, directory=True)
        for name in ("HEAD", "config", "index"):
            _plain(git / name)
        for name in ("commondir", "shallow", "config.worktree", "info/grafts",
                     "objects/info/alternates", "objects/info/http-alternates"):
            if os.path.lexists(git / name):
                raise ValueError("Expected standalone full checkout")
        config = (git / "config").read_bytes().decode("utf-8-sig")
        if re.search(r"(?im)^\s*\[\s*include", config):
            raise ValueError("External configuration")
        if self._git("rev-parse", "--verify", "HEAD").decode().strip() != self.target:
            raise ValueError("HEAD mismatch")
        main, remote = "refs/heads/main", "refs/remotes/origin/main"
        output = self._git("for-each-ref", "--format=%(refname) %(objectname)", main, remote)
        refs = dict(row.split() for row in output.decode().splitlines())
        if refs.get(main) != self.target or refs.get(remote, self.target) != self.target:
            raise ValueError("Main mismatch")
        # Compare raw paths, modes and object IDs. Read tracked files ourselves, even
        # if Git would trust cached mtimes, skip-worktree or assume-unchanged bits.
        tree = self._tree(self.target)
        index = self._git("ls-files", "--stage", "-z").split(b"\0")[:-1]
        expected = [f"{mode} {oid} 0\t{name}".encode() for name, (mode, oid) in tree.items()]
        if sorted(index) != sorted(expected):
            raise ValueError("Index mismatch")
        for name in tree:
            self._working(name)

    @_guard
    def read(self, commit: str, path: str) -> bytes:
        if commit not in self.history or path not in self._tree(self.target):
            raise ValueError("Unexpected source")
        self._working(path)
        tree = self._tree(commit)
        if path not in tree:
            raise ValueError("Missing component")
        oid = tree[path][1]
        data = self._git("cat-file", "blob", oid)
        if _blob(data) != oid:
            raise ValueError("Unexpected Git object")
        return data

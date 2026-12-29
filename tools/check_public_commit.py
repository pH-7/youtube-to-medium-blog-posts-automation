#!/usr/bin/env python3
"""Check the exact Git snapshot before a public commit or push."""

import argparse
from fnmatch import fnmatch
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile


MANIFEST = ".public-files"
MEDIA_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mov", ".pdf", ".zip"}


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.PIPE, timeout=30).decode("utf-8")


def is_credential_path(name):
    basename = PurePosixPath(name).name.lower()
    if name == "example.config.json":
        return False
    patterns = (
        ".env", ".env.*", "config.json", "config.*.json", "client_secret*.json",
        "token*.json", "credentials*.json", "secrets*.json", "*service-account*.json",
        "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa", "id_ed25519",
    )
    return any(fnmatch(basename, pattern) for pattern in patterns)


def parse_manifest(text):
    names = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) not in {1, 2}:
            raise ValueError("Invalid public-file entry")
        name = fields[0].strip()
        oid = fields[1].strip() if len(fields) == 2 else None
        if oid and not re.fullmatch(r"[0-9a-f]{40,64}", oid):
            raise ValueError("Invalid reviewed media fingerprint")
        if (PurePosixPath(name).suffix.lower() in MEDIA_EXTENSIONS) != bool(oid):
            raise ValueError("Media files need a reviewed fingerprint; text files must remain scanned")
        names[name] = oid
    if not names:
        raise ValueError("The approved public-file list is empty")
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or ".git" in path.parts:
            raise ValueError("The public-file list contains an invalid path")
        if any(character in name for character in ("*", "?", "[", "\\")):
            raise ValueError("The public-file list must contain exact file paths")
        if is_credential_path(name):
            raise ValueError("Credential files cannot be approved for publication")
    return names


def snapshot_files(revision=None):
    if revision:
        entries = git("ls-tree", "-rz", revision).split("\0")
        files = []
        for entry in entries:
            if entry:
                metadata, name = entry.split("\t", 1)
                mode, _, oid = metadata.split()
                files.append((mode, oid, name))
        return files
    entries = git("ls-files", "--stage", "-z").split("\0")
    files = []
    for entry in entries:
        if not entry:
            continue
        metadata, name = entry.split("\t", 1)
        mode, oid, stage = metadata.split()
        if stage != "0":
            raise ValueError("Resolve index conflicts before committing")
        files.append((mode, oid, name))
    return files


def export_snapshot(files, directory):
    """Read raw index blobs without applying working-tree or archive filters."""
    if not files:
        return
    requests = "".join(f"{oid}\n" for _, oid, _ in files).encode("ascii")
    objects = subprocess.check_output(["git", "cat-file", "--batch"], input=requests, stderr=subprocess.PIPE, timeout=30)
    stream = io.BytesIO(objects)
    for _, oid, name in files:
        header = stream.readline().split()
        if len(header) != 3 or header[0].decode("ascii") != oid or header[1] != b"blob":
            raise ValueError("Could not read the complete Git snapshot")
        size = int(header[2])
        data = stream.read(size)
        if len(data) != size or stream.read(1) != b"\n":
            raise ValueError("Incomplete Git object")
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def check_snapshot(revision=None, policy_file=None):
    if revision:
        revision = git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}").strip()
        if not re.fullmatch(r"[0-9a-f]{40,64}", revision):
            raise ValueError("Invalid commit identifier")
    manifest = Path(policy_file).read_text(encoding="utf-8") if policy_file else git("show", f"{revision or ''}:{MANIFEST}")
    approved = parse_manifest(manifest)
    files = snapshot_files(revision)
    unexpected = [name for mode, _, name in files
                  if name not in approved or is_credential_path(name) or mode not in {"100644", "100755"}]
    if unexpected:
        raise ValueError(f"Blocked {len(unexpected)} unapproved or sensitive file(s). Review the Git snapshot and {MANIFEST}.")
    if any(approved[name] and approved[name] != oid for _, oid, name in files):
        raise ValueError("Media changed after review. Inspect it before approving a new fingerprint.")
    if not shutil.which("gitleaks"):
        raise ValueError("Install gitleaks before committing or pushing; an unscanned snapshot is blocked")
    with tempfile.TemporaryDirectory(prefix="public-commit-check-") as temporary:
        directory = Path(temporary)
        configuration = directory / "scanner.toml"
        configuration.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        ignores = directory / "scanner.ignore"
        ignores.write_text("", encoding="utf-8")
        # The outer process deadline must raise an error rather than accept a
        # scanner that stops early after reaching its own time limit.
        command = ["gitleaks", "git" if revision else "dir", "--redact", "--no-banner", "--no-color",
                   "--ignore-gitleaks-allow", "--config", str(configuration),
                   "--gitleaks-ignore-path", str(ignores)]
        if revision:
            command.append(f"--log-opts={revision}")
        else:
            snapshot = directory / "snapshot"
            snapshot.mkdir()
            export_snapshot([entry for entry in files if approved[entry[2]] is None], snapshot)
            command.append(str(snapshot))
        result = subprocess.run(command, timeout=70)
    if result.returncode:
        raise ValueError("Secret findings or a failed scan block publication")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--staged", action="store_true", help="Check and scan the complete Git index")
    target.add_argument("--revision", help="Check a committed tree and scan its complete reachable history")
    parser.add_argument("--policy-file", help="Use a locally installed approved-file list for an older checkout")
    args = parser.parse_args()
    try:
        root = git("rev-parse", "--show-toplevel").strip()
        os.chdir(root)
        check_snapshot(args.revision, args.policy_file)
    except ValueError as error:
        print(f"Public-repository check failed: {error}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, subprocess.SubprocessError):
        print("Public-repository check failed. Do not commit or push until the approved file list and secret scan pass.", file=sys.stderr)
        return 1
    print("Public-repository check passed: approved files only; no secrets detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

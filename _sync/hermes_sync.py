#!/usr/bin/env python3
"""Bidirectional git sync for Hermes skills/ and memories/ between machines.

Usage:
    python hermes_sync.py --hermes-home /home/hermes/.hermes --repo /home/hermes/hermes-sync

Sync model: git repo stores skills/ and memories/; each run compares live files
with the repo and a per-machine state file (last synced sha256) to detect which
side changed. New files copy both ways, deletions propagate, and true conflicts
(both sides changed differently) keep the live version and save the other side
to <hermes-home>/sync-conflicts/<timestamp>/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

MANAGED_DIRS = ("skills", "memories")
STATE_NAME = ".hermes-sync-state.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def is_ignored(rel: Path) -> bool:
    parts = rel.parts
    if any(part.startswith(".") for part in parts):
        return True
    name = rel.name
    if name.endswith(".lock") or name.endswith(".tmp"):
        return True
    if parts[0] == "memories" and rel.suffix.lower() != ".md":
        return True
    return False


def collect(root: Path) -> dict[str, Path]:
    """Map relative posix path -> absolute file path for managed dirs."""
    files: dict[str, Path] = {}
    for top in MANAGED_DIRS:
        base = root / top
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root)
            if is_ignored(rel):
                continue
            files[rel.as_posix()] = path
    return files


GIT_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(repo: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        creationflags=GIT_FLAGS,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


def ensure_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        git(repo, "init", "-q", check=True)
    git(repo, "config", "user.name", "Hermes Sync")
    git(repo, "config", "user.email", "hermes-sync@local")
    for top in MANAGED_DIRS:
        (repo / top).mkdir(exist_ok=True)
    # ensure there is at least one commit so branches exist
    has_head = git(repo, "rev-parse", "--verify", "HEAD").returncode == 0
    if not has_head:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "--allow-empty", "-m", "init hermes sync")


def pull_remote(repo: Path, log) -> None:
    if git(repo, "remote", "get-url", "origin").returncode != 0:
        return
    git(repo, "fetch", "origin", "--prune")
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
    remote_ref = f"origin/{branch}"
    if git(repo, "rev-parse", "--verify", remote_ref).returncode != 0:
        return
    res = git(repo, "pull", "--rebase", "--autostash", "origin", branch)
    if res.returncode != 0:
        git(repo, "rebase", "--abort")
        raise RuntimeError(f"git pull failed: {res.stderr.strip() or res.stdout.strip()}")


def sync(hermes_home: Path, repo: Path, dry_run: bool, push: bool, log) -> int:
    ensure_repo(repo)
    try:
        pull_remote(repo, log)
    except Exception as exc:  # noqa: BLE001
        log(f"ERROR pull: {exc}")
        return 2

    state_path = hermes_home / STATE_NAME
    try:
        state: dict[str, str] = json.loads(state_path.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        state = {}

    live = collect(hermes_home)
    stored = collect(repo)
    all_keys = sorted(set(live) | set(stored) | set(state))

    # Safety guard: never wipe live files if the repo checkout looks broken/empty.
    if state:
        live_unchanged = [
            rel for rel in state
            if rel in live
            and rel not in stored
            and sha256_file(live[rel]) == state[rel]
        ]
        if len(live_unchanged) > max(3, len(state) // 3):
            log(
                "ERROR: repo is missing too many previously synced files "
                f"({len(live_unchanged)}/{len(state)}); refusing to delete live files. "
                "Restore the repo (git checkout/reset) and rerun."
            )
            return 2

    conflicts = 0
    changed = 0
    conflict_dir = hermes_home / "sync-conflicts" / time.strftime("%Y%m%d-%H%M%S")
    new_state: dict[str, str] = {}

    for rel in all_keys:
        live_path = live.get(rel)
        repo_path = stored.get(rel)
        old = state.get(rel)
        lh = sha256_file(live_path) if live_path else None
        rh = sha256_file(repo_path) if repo_path else None

        live_changed = lh != old
        repo_changed = rh != old

        if lh is not None and rh is not None:
            if lh == rh:
                new_state[rel] = lh
                continue
            if live_changed and not repo_changed:
                action = "push"
            elif repo_changed and not live_changed:
                action = "pull"
            elif not live_changed and not repo_changed:
                action = "pull"
            else:
                action = "conflict"
            if action == "push":
                if not dry_run:
                    shutil.copy2(live_path, repo_path)
                log(f"push    {rel}")
                new_state[rel] = lh
                changed += 1
            elif action == "pull":
                if not dry_run:
                    live_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(repo_path, live_path)
                log(f"pull    {rel}")
                new_state[rel] = rh
                changed += 1
            else:
                conflicts += 1
                log(f"CONFLICT {rel} (kept live, saved repo copy)")
                if not dry_run:
                    backup = conflict_dir / rel
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(repo_path, backup)
                new_state[rel] = lh
        elif lh is not None and rh is None:
            if old is not None and not live_changed:
                # deleted on the other machine
                log(f"delete-live {rel}")
                if not dry_run and live_path:
                    live_path.unlink()
                changed += 1
            else:
                # new or changed locally -> push (also resurrect if remote deleted & we changed)
                if not dry_run:
                    target = repo / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(live_path, target)
                log(f"new-push {rel}")
                new_state[rel] = lh
                changed += 1
        elif lh is None and rh is not None:
            if old is not None and not repo_changed:
                # deleted locally -> delete in repo
                log(f"delete-repo {rel}")
                if not dry_run and repo_path:
                    repo_path.unlink()
                changed += 1
            else:
                log(f"new-pull {rel}")
                if not dry_run:
                    target = hermes_home / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(repo_path, target)
                new_state[rel] = rh
                changed += 1
        # removed both sides -> nothing

    if dry_run:
        log(f"dry-run: {changed} changes, {conflicts} conflicts")
        return 0

    # prune empty dirs in repo after deletions
    for top in MANAGED_DIRS:
        base = repo / top
        for path in sorted(base.rglob("*"), reverse=True) if base.exists() else []:
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()

    state_path.write_text(json.dumps(new_state, indent=1, sort_keys=True), "utf-8")

    git(repo, "add", "-A", "--", *MANAGED_DIRS)
    status = git(repo, "status", "--porcelain").stdout.strip()
    if status:
        stamp = time.strftime("%Y-%m-%d %H:%M")
        host = os.uname().nodename if hasattr(os, "uname") else os.environ.get("COMPUTERNAME", "host")
        git(repo, "commit", "-q", "-m", f"sync: {host} {stamp} ({changed} changes)")

    if push and git(repo, "remote", "get-url", "origin").returncode == 0:
        branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
        for attempt in (1, 2):
            res = git(repo, "push", "-q", "origin", f"HEAD:{branch}")
            if res.returncode == 0:
                break
            if attempt == 1:
                try:
                    pull_remote(repo, log)
                except Exception as exc:  # noqa: BLE001
                    log(f"ERROR push-retry pull: {exc}")
                    return 2
        else:
            log(f"ERROR push: {res.stderr.strip()}")
            return 2

    log(f"ok: {changed} changes, {conflicts} conflicts")
    return 1 if conflicts else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-home", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-push", action="store_true")
    args = parser.parse_args()

    def log(msg: str) -> None:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)

    return sync(Path(args.hermes_home), Path(args.repo), args.dry_run, not args.no_push, log)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Manage releases of a type-o app with a single SQLite database."""

import argparse
from contextlib import closing
import fcntl
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

DATABASE = Path(".type-o-data/app.sqlite3")
ATTACHMENTS = Path(".type-o-data/attachments")


def snapshot(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        temporary = Path(directory) / "snapshot.sqlite3"
        temporary.touch(mode=0o600)
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(temporary)) as copy:
                original.backup(copy)
        # Publish without overwriting an existing backup.
        os.link(temporary, target)


def copy_ready_attachments(database, source, target):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='typeo_uploads' AND type='table'").fetchone():
            return
        for (token,) in db.execute("SELECT token FROM typeo_uploads WHERE state='ready'"):
            if not re.fullmatch(r"[0-9a-f]{32}", token):
                raise ValueError("Invalid attachment key in SQLite snapshot")
            folder = target / token
            target.mkdir(mode=0o700, parents=True, exist_ok=True)
            folder.mkdir(mode=0o700)
            original = source / token / "file"
            if original.parent.is_symlink() or original.is_symlink() or not original.is_file():
                raise ValueError(f"Attachment missing from release snapshot: {token}")
            shutil.copyfile(original, folder / "file")


def backup_release(release, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    companion = target.with_name(target.name + ".attachments")
    if os.path.lexists(target) or os.path.lexists(companion):
        raise ValueError(f"Backup already exists: {target}")
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        temporary = Path(directory) / "snapshot"
        files = Path(directory) / "attachments"
        snapshot(release / DATABASE, temporary)
        copy_ready_attachments(temporary, release / ATTACHMENTS, files)
        published_files = False
        try:
            if files.exists():
                companion.mkdir(mode=0o700)
                published_files = True
                shutil.copytree(files, companion, dirs_exist_ok=True)
            os.link(temporary, target)
        except (Exception, KeyboardInterrupt):
            if published_files:
                shutil.rmtree(companion)
            raise


class Deployment:
    def __init__(self, root, control, health_url):
        self.root = root
        self.releases = root / "releases"
        self.journal = root / "pending.json"
        self.control = control
        self.health_url = urlsplit(health_url)

    def release(self, label):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", label):
            raise ValueError(f"Invalid release label: {label}")
        return self.releases / label

    def read_link(self, name):
        link = self.root / name
        if not link.is_symlink() and not link.exists():
            return None
        target = link.resolve(strict=True)
        if target != self.release(target.name) or not target.is_dir():
            raise ValueError(f"Invalid deployment link: {link}")
        return target.name

    def set_link(self, name, label):
        link = self.root / name
        if label is None:
            link.unlink(missing_ok=True)
            return
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            temporary = Path(directory) / "link"
            temporary.symlink_to(self.release(label), target_is_directory=True)
            temporary.replace(link)

    def service(self, command):
        subprocess.run([self.control, command], check=True, timeout=60)

    def check_health(self):
        url = self.health_url
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            connection = http.client.HTTPConnection(url.hostname, url.port, timeout=1)
            try:
                connection.request("GET", url.path or "/")
                if 200 <= connection.getresponse().status < 300:
                    return
            except (OSError, http.client.HTTPException):
                pass
            finally:
                connection.close()
            time.sleep(0.2)
        raise RuntimeError(f"Health check failed: {url.geturl()}")

    def recover(self):
        state = json.loads(self.journal.read_text())
        self.service("stop")
        self.set_link("current", state["current"])
        self.set_link("previous", state["previous"])
        if state["current"]:
            self.service("start")
            self.check_health()
        self.journal.unlink()

    def switch(self, label, prepare=None):
        current = self.read_link("current")
        previous = self.read_link("previous")
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            temporary = Path(directory) / "pending.json"
            temporary.write_text(json.dumps({"current": current, "previous": previous}))
            temporary.replace(self.journal)

        try:
            self.service("stop")
            if prepare:
                prepare(current)
            self.set_link("current", label)
            self.service("start")
            self.check_health()
            if label != current:
                self.set_link("previous", current)
            self.journal.unlink()
        except (Exception, KeyboardInterrupt):
            try:
                self.recover()
            except Exception as error:
                print(f"Recovery failed; pending.json retained: {error}", file=sys.stderr)
            raise

    def current(self):
        label = self.read_link("current")
        if label is None:
            raise ValueError("No current release")
        return self.release(label)

    def stage(self, args):
        destination = self.release(args.label)
        if os.path.lexists(destination):
            raise ValueError(f"Release already exists: {args.label}")
        with tempfile.TemporaryDirectory(dir=self.releases) as directory:
            candidate = Path(directory) / "app"
            candidate.mkdir(mode=0o750)
            if args.command == "deploy":
                if (args.source / "migrations/postgres").exists():
                    raise ValueError("PostgreSQL releases require a separate database migration and backup workflow")
                for name in ("src", "migrations", "public", "site.url", "assets.json", "config", "tests", "workspace.blood"):
                    source = args.source / name
                    if source.is_dir():
                        shutil.copytree(source, candidate / name, ignore=shutil.ignore_patterns(".blood", ".git"))
                    elif source.is_file():
                        shutil.copy2(source, candidate / name)
                if not (candidate / "migrations").is_dir():
                    raise ValueError("A SQLite app requires a migrations directory")
                shutil.copy2(args.type_o, candidate / "type-o")
                subprocess.run([candidate / "type-o", "build", candidate], check=True)
            else:
                current = self.current()
                shutil.copytree(current, candidate, dirs_exist_ok=True,
                                ignore=lambda path, _: {".type-o-data"}
                                if Path(path) == current else set())
                snapshot(args.backup, candidate / DATABASE)
                companion = args.backup.with_name(args.backup.name + ".attachments")
                copy_ready_attachments(candidate / DATABASE, companion, candidate / ATTACHMENTS)

            def prepare(current):
                if args.command == "deploy" and current:
                    previous = self.release(current)
                    snapshot(previous / DATABASE, candidate / DATABASE)
                    copy_ready_attachments(candidate / DATABASE, previous / ATTACHMENTS, candidate / ATTACHMENTS)
                subprocess.run([candidate / "type-o", "migrate", candidate], check=True)
                if args.command == "deploy":
                    subprocess.run([candidate / "type-o", "deploy", "--check", candidate], check=True)
                candidate.rename(destination)

            self.switch(args.label, prepare)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--health-url")
    operations = parser.add_subparsers(dest="command", required=True)
    deploy = operations.add_parser("deploy")
    deploy.add_argument("label")
    deploy.add_argument("source", type=Path)
    deploy.add_argument("--type-o", type=Path, required=True)
    backup = operations.add_parser("backup")
    backup.add_argument("backup", type=Path)
    restore = operations.add_parser("restore")
    restore.add_argument("label")
    restore.add_argument("backup", type=Path)
    for name in ("restart", "rollback", "recover"):
        operations.add_parser(name)
    args = parser.parse_args()

    deployment = Deployment(args.root.resolve(), args.control.resolve() if args.control else None,
                            args.health_url or "")
    if args.command != "backup":
        url = deployment.health_url
        if (not args.control or url.scheme != "http"
                or url.hostname not in ("127.0.0.1", "::1", "localhost")
                or url.port is None or url.query or url.fragment or url.username):
            parser.error("supply --control and a direct loopback HTTP --health-url with a port")

    deployment.releases.mkdir(parents=True, exist_ok=True)
    with (deployment.root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if deployment.journal.exists():
            if args.command != "recover":
                raise ValueError("Interrupted release operation; run recover first")
            deployment.recover()
        elif args.command in ("deploy", "restore"):
            deployment.stage(args)
        elif args.command == "backup":
            backup_release(deployment.current(), args.backup)
        elif args.command == "restart":
            deployment.switch(deployment.current().name)
        elif args.command == "rollback":
            previous = deployment.read_link("previous")
            if previous is None:
                raise ValueError("No previous release")
            deployment.switch(previous)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as error:
        sys.exit(str(error))

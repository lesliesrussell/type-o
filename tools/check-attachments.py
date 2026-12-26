#!/usr/bin/env python3
"""Exercise private binary attachments and durable cleanup over HTTP."""

import argparse
import http.client
from pathlib import Path
import runpy
import sqlite3
import subprocess
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
DATABASES = runpy.run_path(str(ROOT / "tools/check-databases.py"))
run = DATABASES["run"]
AUTH = DATABASES["AUTH"]
ORIGIN = "https://attachments.example.test"
BOUNDARY = b"TypeO-test-boundary"
PREFIX = b"\xff\x00\x80\r\n--TypeO-test-boundaryX\r\n\x01"
BINARY = PREFIX.ljust(262144, b"\xff")
ENDPOINT = "/_actions/entries"


def multipart(project, record, filename, data):
    parts = []
    for name, value in (("board", project), ("record", record)):
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}'.encode())
    parts.append(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                 'Content-Type: application/octet-stream\r\n\r\n'.encode() + data)
    return b"--" + BOUNDARY + b"\r\n" + (b"\r\n--" + BOUNDARY + b"\r\n").join(parts) + b"\r\n--" + BOUNDARY + b"--\r\n"


def verify_shared_contract(site, env):
    shared = site / "src/shared/app"
    payload = shared / "attachment_payload.blood"
    assert list(site.glob("src/**/attachment_payload.blood")) == [payload]
    assert (shared / "record_entries.blood").is_file()
    assert (shared / "project_policy.blood").is_file()
    original = payload.read_text()
    assert original.count("token: str") == 1
    try:
        payload.write_text(original.replace("token: str", "token: u64"))
        for package, mismatch in (
            ("src/actions/entries", "expected `u64`, found `str`"),
            ("src/jobs/typeo-attachment-cleanup", "expected `str`, found `u64`"),
        ):
            result = subprocess.run(["blood", "check", "."], cwd=site / package, env=env,
                                    text=True, capture_output=True, timeout=30)
            assert result.returncode != 0 and mismatch in result.stderr, (package, result.stderr)
    finally:
        payload.write_text(original)


def check_attachments(exe, directory, env, backend):
    source = directory / f"{backend}-source"
    site = directory / backend
    postgres = backend == "postgres"
    run(exe, "new", source, "fieldnote", env=env)
    if postgres:
        (source / "migrations/postgres").mkdir(parents=True)
    run(exe, "generate", "resource", "entries", "title:text", "--project", "--attachments", "--site", source, env=env)
    (source / "site.url").write_text(ORIGIN + "\n")
    run("git", "init", "--quiet", cwd=source, env=env)
    run("git", "add", "src", "tests", "public", "migrations", "workspace.blood", "site.url", cwd=source, env=env)
    run("git", "-c", "user.name=Type-O Fixture", "-c", "user.email=fixture@example.test",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Generated project app", cwd=source, env=env)
    run("git", "clone", "--quiet", source, site, env=env)
    assert not (site / "dist").exists() and not (site / ".type-o-data").exists()
    verify_shared_contract(site, env)
    assert "1 request test(s) passed" in run(exe, "test", site, env=env)
    run(exe, "build", site, env=env)
    run(exe, "migrate", site, env=env)
    assert "Release ready" in run(exe, "deploy", "--check", site, env=env)

    def sql(statement):
        if postgres:
            return run("psql", "-XqAtc", statement, env=env).strip()
        with sqlite3.connect(site / ".type-o-data/app.sqlite3") as db:
            if ";" in statement:
                db.executescript(statement)
                return ""
            return "\n".join("|".join(map(str, row)) for row in db.execute(statement))

    sql("""
        INSERT INTO typeo_projects (id, name) VALUES (1, 'Shared'), (2, 'Private');
        INSERT INTO typeo_project_members (project_id, actor, role) VALUES
            (1, 'editor', 'editor'), (1, 'viewer', 'viewer'), (2, 'other', 'editor');
    """)
    port = AUTH["port"]()

    def request(actor, path, data=None, mime="application/x-www-form-urlencoded", origin=ORIGIN, method=None):
        headers = {"Origin": origin, "Content-Type": mime}
        if actor:
            headers.update({"X-Type-O-Actor": actor, "X-Type-O-Proxy-Key": env["TYPE_O_AUTH_KEY"]})
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
        try:
            connection.request(method or ("POST" if data is not None else "GET"), path, data, headers)
            reply = connection.getresponse()
            return reply.status, dict(reply.getheaders()), reply.read()
        finally:
            connection.close()

    def upload(actor="editor", project=1, record=1, filename="notes;raw.bin", data=BINARY, origin=ORIGIN):
        return request(actor, ENDPOINT, multipart(project, record, filename, data),
                       "multipart/form-data; boundary=" + BOUNDARY.decode(), origin)

    with AUTH["process"](f"attachments-{backend}", [exe, "serve", site, str(port)], directory, env, port):
        for actor, board in (("editor", 1), ("other", 2)):
            status, _, _ = request(actor, ENDPOINT, urlencode({"board": board, "field1": "Record"}).encode())
            assert status == 303
            assert run(exe, "jobs", "work", site, "--once", env=env).strip().endswith(" completed")

        assert upload(actor="")[0] == 401
        assert upload(actor="viewer")[0] == 403
        assert upload(actor="other")[0] == 404
        assert upload(record=2)[0] == 404
        assert upload(filename="../secret")[0] == 400
        assert upload(origin="https://other.example.test")[0] == 400
        assert upload(data=b"x" * 262145)[0] == 413
        assert not (site / ".type-o-data/attachments").exists()
        assert sql("SELECT COUNT(*) FROM typeo_uploads") == "0"

        status, headers, _ = upload()
        assert status == 303 and headers["Location"] == "/projects/1/entries/1/"
        good = sql("SELECT token FROM typeo_uploads WHERE state = 'ready'")
        assert len(good) == 32
        storage = site / ".type-o-data/attachments"
        assert (storage / good / "file").read_bytes() == BINARY
        assert (storage / good).stat().st_mode & 0o777 == 0o700
        page = request("viewer", "/projects/1/entries/1/")[2]
        assert b"notes;raw.bin" in page and b'multipart/form-data' not in page
        download = "/projects/1/entries/1/attachments/1/"
        status, headers, body = request("viewer", download)
        assert status == 200 and body == BINARY
        assert headers["Content-Type"] == "application/octet-stream"
        assert headers["Content-Disposition"].startswith("attachment;")
        assert "notes%3Braw.bin" in headers["Content-Disposition"]
        assert headers["Cache-Control"] == "private, no-store"
        assert request("viewer", download, method="HEAD")[2] == b""
        assert request("other", download)[0] == 404 and request("", download)[0] == 401
        assert request("other", "/projects/2/entries/2/attachments/1/")[0] == 404
        assert request("viewer", f"/.type-o-data/attachments/{good}/file")[0] == 404

        sql("CREATE UNIQUE INDEX fixture_filename ON typeo_attach_entries(filename)")
        assert upload(data=b"abandoned file")[0] == 500
        stale = sql("SELECT token FROM typeo_uploads WHERE state = 'staged'")
        assert len(stale) == 32 and (storage / stale / "file").read_bytes() == b"abandoned file"
        assert sql("SELECT COUNT(*) FROM typeo_attach_entries") == "1"
        if not postgres:
            deployment = runpy.run_path(str(ROOT / "tools/deploy-app.py"))
            backup = directory / "attachment-backup.sqlite3"
            deployment["backup_release"](site, backup)
            companion = backup.with_name(backup.name + ".attachments")
            assert (companion / good / "file").read_bytes() == BINARY
            assert not (companion / stale).exists()
            restored = directory / "restored-attachments"
            deployment["copy_ready_attachments"](backup, companion, restored)
            assert (restored / good / "file").read_bytes() == BINARY
        sql("UPDATE typeo_jobs SET available_at = 0 WHERE name = 'typeo-attachment-cleanup'")
        for _ in range(2):
            assert run(exe, "jobs", "work", site, "--once", env=env).strip().endswith(" completed")
        assert not (storage / stale).exists()
        assert sql("SELECT COUNT(*) FROM typeo_uploads") == "1"
        assert request("viewer", download)[2] == BINARY
    print(f"{backend}: fresh checkout, shared contracts, HTTP attachments, and release checks passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        for backend in ("sqlite", "postgres"):
            check_attachments(args.type_o.resolve(), directory, env, backend)

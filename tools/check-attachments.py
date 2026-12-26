#!/usr/bin/env python3
"""Exercise private binary attachments and durable cleanup over HTTP."""

import argparse
import http.client
from pathlib import Path
import runpy
import sqlite3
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


def check_attachments(exe, directory, env, backend):
    site = directory / backend
    postgres = backend == "postgres"
    run(exe, "new", site, "fieldnote", env=env)
    if postgres:
        (site / "migrations/postgres").mkdir(parents=True)
    run(exe, "generate", "resource", "entries", "title:text", "--project", "--attachments", "--site", site, env=env)
    assert "request test(s) passed" in run(exe, "test", site, env=env)
    (site / "site.url").write_text(ORIGIN + "\n")
    run(exe, "build", site, env=env)
    run(exe, "migrate", site, env=env)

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
    print(f"{backend}: binary upload, scoped download, limits, and durable orphan cleanup passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        for backend in ("sqlite", "postgres"):
            check_attachments(args.type_o.resolve(), directory, env, backend)

#!/usr/bin/env python3
"""Build the Type-O inbox and rehearse an in-place required-field change."""

import argparse
import http.client
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples/project-inbox/inbox.py"
DATABASES = runpy.run_path(str(ROOT / "tools/check-databases.py"))
ATTACHMENTS = runpy.run_path(str(ROOT / "tools/check-attachments.py"))
run = DATABASES["run"]
AUTH = DATABASES["AUTH"]
ORIGIN = "https://inbox.example.test"
LIST = "/projects/1/inbox/"
ACTION = "/_actions/inbox"
FILE = b"Project brief\x00\xff"


def check_inbox(exe, directory, env, backend):
    site = directory / f"{backend}-inbox"
    postgres = backend == "postgres"
    example = [sys.executable, EXAMPLE, "--type-o", exe]
    run(*example, "new", site, "--database", backend, "--origin", ORIGIN, env=env)

    def build():
        # A cold build compiles configuration, an action, its contract, and two workers.
        result = subprocess.run([exe, "build", site], env=env, text=True, capture_output=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr

    build()
    assert not list((site / "dist").rglob("*.js"))
    run(exe, "migrate", site, env=env)
    run(*example, "seed", site, env=env)
    assert "Release ready" in run(exe, "deploy", "--check", site, env=env)
    port = AUTH["port"]()

    def request(actor, path, fields=None, *, body=None, mime="application/x-www-form-urlencoded"):
        headers = {"Origin": ORIGIN, "Content-Type": mime}
        if actor:
            headers.update({"X-Type-O-Actor": actor, "X-Type-O-Proxy-Key": env["TYPE_O_AUTH_KEY"]})
        if fields is not None:
            body = urlencode(fields).encode()
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
        try:
            connection.request("POST" if body is not None else "GET", path, body, headers)
            response = connection.getresponse()
            return response.status, response.getheader("Location"), response.read()
        finally:
            connection.close()

    def sql(statement):
        if postgres:
            return run("psql", "-XqAtc", statement, env=env).strip()
        with sqlite3.connect(site / ".type-o-data/app.sqlite3") as db:
            return "\n".join("|".join(map(str, row)) for row in db.execute(statement))

    def test_requests():
        result = subprocess.run([exe, "test", site], env=env, text=True, capture_output=True, timeout=180)
        assert result.returncode == 0 and "1 request test(s) passed" in result.stdout, result.stdout + result.stderr

    print(f"{backend}: checking baseline request tests", flush=True)
    test_requests()
    with AUTH["process"](f"{backend}-inbox-baseline", [exe, "serve", site, str(port)], directory, env, port):
        status, _, home = request("", "/")
        assert status == 200 and b"<script" not in home
        assert request("", "/inbox.css")[0] == 200
        assert request("", "/_type-o/ready")[0] == 200
        assert request("", LIST)[0] == 401
        assert request("outsider", LIST)[0] == 404
        assert request("editor", LIST)[0] == 200
        assert b'name="category"' not in request("editor", LIST)[2]

        status, detail, _ = request("editor", ACTION, {"board": 1, "field1": "Review project brief"})
        assert (status, detail) == (303, LIST + "1/")
        viewer_detail = request("viewer", detail)[2]
        assert b"Review project brief" in viewer_detail and b"<script" not in viewer_detail
        assert request("viewer", ACTION, {"board": 1, "record": 1, "revision": 1, "field1": "Denied"})[0] == 403
        assert sql("SELECT COUNT(*) FROM typeo_jobs WHERE name = 'inbox-saved' AND state = 'queued'") == "1"

        body = ATTACHMENTS["multipart"](1, 1, "brief.bin", FILE)
        mime = "multipart/form-data; boundary=" + ATTACHMENTS["BOUNDARY"].decode()
        assert request("viewer", ACTION, body=body, mime=mime)[0] == 403
        assert request("editor", ACTION, body=body, mime=mime)[:2] == (303, detail)
        download = detail + "attachments/1/"
        assert request("viewer", download)[2] == FILE
        assert request("outsider", download)[0] == 404

    print(f"{backend}: applying the category change", flush=True)
    delta = run(*example, "add-category", site, env=env)
    assert len(delta.splitlines()) == 7, delta
    build()
    assert not list((site / "dist").rglob("*.js"))
    run(exe, "deploy", "--check", site, env=env, succeeds=False)
    run(exe, "migrate", site, env=env)
    assert "Release ready" in run(exe, "deploy", "--check", site, env=env)
    test_requests()
    with AUTH["process"](f"{backend}-inbox-category", [exe, "serve", site, str(port)], directory, env, port):
        assert request("", "/_type-o/ready")[0] == 200
        assert b"General" in request("viewer", detail)[2]
        assert request("viewer", download)[2] == FILE
        status, _, body = request("editor", ACTION, {"board": 1, "field1": "Keep this draft"})
        assert status == 422 and b'aria-describedby="category-error"' in body and b'Keep this draft' in body
        long_category = "x" * 65
        status, _, body = request("editor", ACTION, {"board": 1, "field1": "Draft", "category": long_category})
        assert status == 422 and b"Enter no more than 64 bytes." in body and long_category.encode() in body
        assert request("editor", ACTION, {"board": 1, "field1": "Draft", "owner": "viewer"})[0] == 422
        assert sql("SELECT COUNT(*) FROM type_o_inbox") == "1"
        status, location, _ = request("editor", ACTION,
                                      {"board": 1, "record": 1, "revision": 1,
                                       "field1": "Review project brief", "category": "Operations"})
        assert (status, location) == (303, detail)
        assert b"<dt>Category</dt><dd>Operations</dd>" in request("viewer", detail)[2]

        # One job predates the migration and has no category in its stored payload.
        for _ in range(2):
            assert run(exe, "jobs", "work", site, "--once", env=env).strip().endswith(" completed")
        assert sql("SELECT revision, category FROM typeo_processed_inbox ORDER BY revision") == "1|General\n2|Operations"
        assert sql("SELECT COUNT(*) FROM typeo_audit_inbox") == "2"
        assert request("viewer", ACTION, {"board": 1, "record": 1, "revision": 2,
                                         "field1": "Denied", "category": "Support"})[0] == 403

    print(f"{backend}: migrating Category to a scoped relationship", flush=True)
    run(*example, "relate-categories", site, env=env)
    run(exe, "migrate", site, env=env)
    operation = sql("SELECT id FROM inbox_categories WHERE project_id = 1 AND name = 'Operations'")
    private = sql("SELECT id FROM inbox_categories WHERE project_id = 2 AND name = 'General'")
    assert operation and private and operation != private
    assert sql("SELECT category_id FROM type_o_inbox WHERE id = 1") == operation
    build()
    assert not list((site / "dist").rglob("*.js"))
    test_requests()
    with AUTH["process"](f"{backend}-inbox-relationship", [exe, "serve", site, str(port)], directory, env, port):
        page = request("editor", detail)[2]
        assert b'<select id="category" name="category"' in page
        assert f'<option value="{operation}" selected>Operations</option>'.encode() in page
        assert f'<option value="{private}"'.encode() not in page
        assert b"<dt>Category</dt><dd>Operations</dd>" in request("viewer", detail)[2]
        status, _, rejected = request("editor", ACTION, {
            "board": 1, "record": 1, "revision": 2, "field1": "Keep my draft", "category": private,
        })
        assert status == 422 and b"Select an available option." in rejected and b"Keep my draft" in rejected
        assert sql("SELECT revision, category_id FROM type_o_inbox WHERE id = 1") == f"2|{operation}"
        assert request("viewer", download)[2] == FILE
        general = sql("SELECT id FROM inbox_categories WHERE project_id = 1 AND name = 'General'")
        assert request("editor", ACTION, {"board": 1, "record": 1, "revision": 2,
                                          "field1": "Review project brief", "category": general})[:2] == (303, detail)
        assert b"<dt>Category</dt><dd>General</dd>" in request("viewer", detail)[2]
    assert run(exe, "jobs", "work", site, "--once", env=env).strip().endswith(" completed")
    assert sql("SELECT category FROM typeo_processed_inbox WHERE revision = 3") == "General"
    assert "Rolled back" in run(exe, "rollback", site, env=env)
    assert sql("SELECT category FROM type_o_inbox WHERE id = 1") == "General"

    print(f"{backend}: inbox roles, private upload, live migration, and old/new job payloads passed", flush=True)
    print(delta.rstrip(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        for backend in ("sqlite", "postgres"):
            check_inbox(args.type_o.resolve(), directory, env, backend)

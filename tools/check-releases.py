#!/usr/bin/env python3
"""Rehearse checked releases and database recovery on disposable backends."""

import argparse
from contextlib import closing
import http.client
import json
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
DATABASES = runpy.run_path(str(ROOT / "tools/check-databases.py"))
run = DATABASES["run"]
AUTH = DATABASES["AUTH"]
ORIGIN = "https://release.example.test"


def set_config(exe, site, backend, port):
    config = site / "config"
    config.mkdir(exist_ok=True)
    (config / "package.blood").write_text('Package { name: "release_config" }\n')
    (config / "sdk.blood").write_text(run(exe, "config", "--sdk"))
    (config / "app.blood").write_text(f'''namespace app_config

pub fn configure() -> type_o_config.AppConfig {{
    type_o_config.AppConfig {{
        origin: "{ORIGIN}",
        database: .{backend},
        port: {port},
        authentication: .TrustedProxy,
    }}
}}
''')


def request(port, path, *, env=None, fields=None):
    headers = {}
    if env:
        headers.update({"X-Type-O-Actor": "alice", "X-Type-O-Proxy-Key": env["TYPE_O_AUTH_KEY"]})
    if fields is not None:
        headers.update({"Origin": ORIGIN, "Content-Type": "application/x-www-form-urlencoded"})
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET" if fields is None else "POST", path,
                           None if fields is None else urlencode(fields), headers)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def check_release(exe, directory, env, backend):
    postgres = backend == "PostgreSQL"
    site = directory / backend
    run(exe, "new", site, "fieldnote", env=env)
    migrations = site / "migrations"
    if postgres:
        migrations /= "postgres"
        migrations.mkdir(parents=True)
    run(exe, "generate", "resource", "release_records", "title:text", "--site", site, env=env)
    declaration = site / "src/actions/release-records/action_contract.blood"
    declaration.write_text(declaration.read_text().replace("authenticated: false", "authenticated: true"))
    port = AUTH["port"]()
    set_config(exe, site, "SQLite" if postgres else "PostgreSQL", port)
    run(exe, "build", site, env=env, succeeds=False)
    set_config(exe, site, backend, port)
    (site / "public/release.txt").write_text("v1")
    run(exe, "build", site, env=env)
    denied = {**env, "TYPE_O_AUTH_KEY": "short"}
    run(exe, "deploy", "--check", site, env=denied, succeeds=False)
    pending = subprocess.run([exe, "deploy", "--check", site, "--json"], env=env,
                             text=True, capture_output=True, timeout=35)
    assert pending.returncode == 1 and pending.stdout, pending.stderr
    assert json.loads(pending.stdout)["migrations"][0]["status"] == "pending"
    assert not (site / ".type-o-data").exists()

    bad_env = {**env, "PGDATABASE": "missing_release_database"} if postgres else env
    with AUTH["process"](f"{backend}-unready", [exe, "serve", site], directory, bad_env, port):
        assert request(port, "/_type-o/ready")[0] == 503

    run(exe, "migrate", site, env=env)
    status = json.loads(run(exe, "deploy", "--check", site, "--json", env=env))
    assert status["ready"] and status["port"] == port and status["origin"] == ORIGIN
    assert status["authentication"] == "trusted-proxy"
    assert status["database"] == ("postgres" if postgres else "sqlite")
    with AUTH["process"](f"{backend}-v1", [exe, "serve", site], directory, env, port):
        assert request(port, "/_type-o/ready") == (200, "Ready\n")
        assert request(port, "/release-records/")[0] == 401
        assert request(port, "/_actions/release-records", env=env, fields={"field1": "Survives recovery"})[0] == 303

    candidate = directory / f"{backend}-candidate"
    candidate.mkdir()
    for folder in ("src", "public", "config", "migrations"):
        shutil.copytree(site / folder, candidate / folder, ignore=shutil.ignore_patterns(".blood"))
    (candidate / "public/release.txt").write_text("v2")
    if postgres:
        backup = directory / "release.dump"
        run("pg_dump", "--format=custom", "--file", backup, env=env)
    else:
        data = candidate / ".type-o-data"
        data.mkdir()
        with closing(sqlite3.connect(site / ".type-o-data/app.sqlite3")) as original:
            with closing(sqlite3.connect(data / "app.sqlite3")) as copy:
                original.backup(copy)

    candidate_migrations = candidate / migrations.relative_to(site)
    forward = candidate_migrations / "003_release_probe.sql"
    down = candidate_migrations / "down/003_release_probe.sql"
    down.write_text("DROP TABLE release_probe;\n")
    forward.write_text("CREATE TABLE release_probe(id INTEGER); INVALID SQL;\n")
    run(exe, "build", candidate, env=env)
    run(exe, "migrate", candidate, env=env, succeeds=False)
    pending = run(exe, "deploy", "--check", candidate, "--json", env=env, succeeds=False)
    assert json.loads(pending)["migrations"][-1]["status"] == "pending"
    forward.write_text("CREATE TABLE release_probe(id INTEGER);\n")
    # Reusing the same table name proves the failed migration left no partial DDL.
    run(exe, "migrate", candidate, env=env)
    run(exe, "deploy", "--check", candidate, env=env)
    with AUTH["process"](f"{backend}-v2", [exe, "serve", candidate], directory, env, port):
        assert request(port, "/_type-o/ready")[0] == 200
        assert request(port, "/release.txt") == (200, "v2")

    if postgres:
        run(exe, "rollback", candidate, env=env)
        assert run("psql", "-qAtc", "SELECT to_regclass('release_probe') IS NULL", env=env).strip() == "t"
        run(exe, "deploy", "--check", site, env=env)
        run("createdb", "recovered_release", env=env)
        recovery_env = {**env, "PGDATABASE": "recovered_release"}
        run("pg_restore", "--exit-on-error", "--dbname", "recovered_release", backup, env=env)
    else:
        recovery_env = env
        with closing(sqlite3.connect(site / ".type-o-data/app.sqlite3")) as db:
            assert db.execute("SELECT name FROM sqlite_schema WHERE name='release_probe'").fetchone() is None
    run(exe, "deploy", "--check", site, env=recovery_env)
    with AUTH["process"](f"{backend}-recovered", [exe, "serve", site], directory, recovery_env, port):
        status, body = request(port, "/release-records/", env=recovery_env)
        assert status == 200 and "Survives recovery" in body
        assert request(port, "/_type-o/ready")[0] == 200
        assert request(port, "/release.txt") == (200, "v1")
    print(f"{backend}: config, read-only preflight, readiness, failed migration, and recovery passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        for backend in ("SQLite", "PostgreSQL"):
            check_release(args.type_o.resolve(), directory, env, backend)

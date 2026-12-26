#!/usr/bin/env python3
"""Verify both tracker backends and DuckDB reports using disposable databases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
from pathlib import Path
import runpy
import secrets
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
AUTH = runpy.run_path(str(ROOT / "tools/check-auth.py"))
ORIGIN = "https://tracker.example.test"


def run(*args, env=None, cwd=None, succeeds=True):
    result = subprocess.run(args, env=env, cwd=cwd, text=True, capture_output=True, timeout=45)
    if (result.returncode == 0) != succeeds:
        raise RuntimeError(f"{args[0]} returned {result.returncode}: {result.stdout} {result.stderr}")
    return result.stdout


def configure_postgres(site, exe, env):
    migration = site / "migrations/postgres/002_probe.sql"
    migration.write_text("CREATE TABLE should_rollback (id INT); INVALID SQL;")
    run(exe, "migrate", site, env=env, succeeds=False)
    assert run("psql", "-qAtc", "SELECT to_regclass('should_rollback') IS NULL", env=env).strip() == "t"

    original = "CREATE TABLE migration_probe (id INT);"
    migration.write_text(original)
    assert "Applied 1 migration" in run(exe, "migrate", site, env=env)
    migration.write_text("CREATE TABLE changed (id INT);")
    run(exe, "migrate", site, env=env, succeeds=False)
    migration.write_text(original)

    run("psql", "-qc", """
        INSERT INTO projects(id, name) VALUES (1, 'Shared project'), (2, 'Private project');
        INSERT INTO members(project_id, actor, role) VALUES
            (1, 'alice', 'editor'), (1, 'bob', 'editor'), (1, 'viewer', 'viewer'), (2, 'alice', 'editor');
        """, env=env)


def tracker_client(port, key):
    def send(user, path, fields=None, *, live=False):
        headers = {"X-Type-O-Actor": user, "X-Type-O-Proxy-Key": key}
        if live:
            headers["X-Type-O-Live"] = "1"
        data = None
        if fields is not None:
            path = "/_actions/tracker"
            data = urlencode(fields).encode()
            headers.update({"Content-Type": "application/x-www-form-urlencoded", "Origin": ORIGIN})
        request = Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers)
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, response.read().decode()
        except HTTPError as error:
            return error.code, error.read().decode()
    return send


def check_concurrent_edits(exe, site, directory, env, first):
    port = AUTH["port"]()
    second = tracker_client(port, env["TYPE_O_AUTH_KEY"])
    change = {"board": 1, "ticket": 1, "revision": 2, "title": "Concurrent save", "status": "open"}
    with AUTH["process"]("postgres-worker-two", [exe, "serve", site, str(port)], directory, env, port):
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(client, actor, "/", change)
                       for client, actor in ((first, "alice"), (second, "bob"))]
            results = [future.result() for future in futures]
    assert sorted(status for status, _ in results) == [200, 409]
    assert "Concurrent save" in next(body for status, body in results if status == 409)


def check_backend(exe, directory, env, starter):
    postgres = starter == "tracker-postgres"
    site = directory / starter
    run(exe, "new", site, starter, env=env)
    assert "Applied 1 migration" in run(exe, "migrate", site, env=env)
    assert "Applied 0 migration" in run(exe, "migrate", site, env=env)
    if postgres:
        configure_postgres(site, exe, env)
    else:
        AUTH["seed_tracker"](site)

    assert run(exe, "report", site, env=env).strip() in ("", "day,project_id,created,edited")
    (site / "site.url").write_text(ORIGIN + "\n")
    run(exe, "build", site, env=env)
    port = AUTH["port"]()
    client = tracker_client(port, env["TYPE_O_AUTH_KEY"])
    with AUTH["process"](starter, [exe, "serve", site, str(port)], directory, env, port):
        AUTH["check_tracker"](client)
        if postgres:
            check_concurrent_edits(exe, site, directory, env, client)

    report = run(exe, "report", site, env=env)
    assert "day,project_id,created,edited" in report
    assert (",1,1,2" if postgres else ",1,1,1") in report and ",2,1,0" in report, report
    (site / "activity.csv").write_text(report)
    run("duckdb", "-batch", "-bail", "-c",
        "COPY (SELECT * FROM read_csv_auto('activity.csv')) TO 'activity.parquet' (FORMAT PARQUET);",
        env=env, cwd=site)
    assert run("duckdb", "-csv", "-noheader", "-c",
               "SELECT COUNT(*) FROM read_parquet('activity.parquet');", env=env, cwd=site).strip() == "2"
    print(f"{starter}: migrations, permissions, edits, DuckDB and Parquet passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    executable = args.type_o.resolve()
    library = "libpq.5.dylib" if sys.platform == "darwin" else "libpq.so.5"
    with tempfile.TemporaryDirectory(prefix="type-o-databases-") as temporary, ExitStack() as processes:
        directory = Path(temporary)
        cluster = directory / "cluster"
        # Do not inherit a connection to a developer or production cluster.
        env = {name: value for name, value in os.environ.items() if not name.startswith("PG")}
        env["TYPE_O_LIBPQ"] = (env.get("TYPE_O_LIBPQ")
                              or str(Path(run("pg_config", "--libdir").strip()) / library))
        env.update({"PGHOST": str(directory), "PGPORT": "5432", "PGDATABASE": "postgres",
                    "TYPE_O_AUTH_KEY": secrets.token_hex(24)})
        run("initdb", "-D", cluster, "--auth=trust", "--no-locale", "--encoding=UTF8", env=env)
        run("pg_ctl", "-w", "-D", cluster, "-l", directory / "postgres.log",
            "-o", f"-k '{directory}' -c listen_addresses=''", "start", env=env)
        processes.callback(run, "pg_ctl", "-w", "-D", cluster, "stop", "-m", "fast", env=env)
        for starter in ("tracker", "tracker-postgres"):
            check_backend(executable, directory, env, starter)


if __name__ == "__main__":
    main()

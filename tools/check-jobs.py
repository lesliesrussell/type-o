#!/usr/bin/env python3
"""Exercise real workers, retries and expired leases on disposable databases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import runpy
import sqlite3
import subprocess
import time

ROOT = Path(__file__).resolve().parent.parent
DATABASES = runpy.run_path(str(ROOT / "tools/check-databases.py"))
run = DATABASES["run"]

PAUSE = '''
            if std.sys.Env.var("TYPE_O_JOB_TEST_PAUSE") == .Some("1") {
                std.sys.write_text("job-started", "started")?
                while !std.sys.Fs.exists("job-release")? { std.sys.Clock.sleep(std.time.millis(20)) }
            }
            if std.sys.Env.var("TYPE_O_JOB_TEST_FAIL") == .Some("1") { return 1 }
'''


def wait_for_marker(marker, process):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        if marker.exists():
            return
        time.sleep(0.02)
    raise RuntimeError("Paused job handler did not start")


@contextmanager
def paused_worker(command, env, site):
    marker, release = site / "job-started", site / "job-release"
    marker.unlink(missing_ok=True)
    release.unlink(missing_ok=True)
    process = subprocess.Popen(command, env={**env, "TYPE_O_JOB_TEST_PAUSE": "1"},
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        wait_for_marker(marker, process)
        yield process, release
    finally:
        release.touch()
        try:
            process.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


def check_jobs(exe, directory, env, backend):
    postgres = backend == "postgres"
    site = directory / backend
    run(exe, "new", site, "fieldnote", env=env)
    migrations = site / "migrations"
    if postgres:
        migrations /= "postgres"
        migrations.mkdir(parents=True)
    run(exe, "generate", "resource", "entries", "title:text", "--site", site, env=env)
    assert "already exists" in run(exe, "generate", "jobs", site, env=env)
    assert len(list(migrations.glob("*_typeo_job_queue.sql"))) == 1
    handler = site / "src/jobs/entries-saved/main.blood"
    package = handler.with_name("package.blood")
    package.write_text(package.read_text().replace("caps: [.Stdio]", "caps: [.Stdio, .Env, .Fs, .Clock]"))
    source = handler.read_text()
    hook = "            let job = type_o_job.read<type_o_resource_job.Saved>()?"
    assert source.count(hook) == 1
    handler.write_text(source.replace(hook, PAUSE + hook))
    run(exe, "build", site, env=env)
    run(exe, "migrate", site, env=env)

    def sql(statement):
        if postgres:
            return run("psql", "-XqAtc", statement, env=env).strip()
        with sqlite3.connect(site / ".type-o-data/app.sqlite3") as db:
            return "\n".join("|".join(map(str, row)) for row in db.execute(statement))

    def enqueue(revision, max_attempts=3):
        return int(sql(f"""INSERT INTO typeo_jobs (name, payload, max_attempts, available_at)
            VALUES ('entries-saved', '{{"record_id":1,"revision":{revision}}}', {max_attempts}, 0) RETURNING id"""))

    command = [exe, "jobs", "work", site, "--once"]

    def work(**overrides):
        return run(*command, env={**env, **overrides}).strip()

    def state(job):
        return sql(f"SELECT state, attempts, last_error FROM typeo_jobs WHERE id = {job}")

    def deliveries(job):
        return sql(f"SELECT COUNT(*) FROM typeo_processed_entries WHERE job_id = {job}")

    retry = enqueue(1)
    assert work(TYPE_O_JOB_TEST_FAIL="1") == f"{retry} retry"
    assert state(retry) == "queued|1|handler-exit" and deliveries(retry) == "0"
    assert int(sql(f"SELECT available_at FROM typeo_jobs WHERE id = {retry}")) > int(time.time())
    sql(f"UPDATE typeo_jobs SET available_at = 0 WHERE id = {retry}")
    assert work() == f"{retry} completed" and state(retry) == "completed|2|"

    killed = enqueue(2)
    with paused_worker(command, env, site) as (worker, release):
        assert state(killed) == "running|1|"
        # Terminate the queue process abruptly. Let the handler exit so no test process remains.
        worker.kill()
        worker.communicate(timeout=5)
        release.touch()
    deadline = time.monotonic() + 5
    while deliveries(killed) != "1" and time.monotonic() < deadline:
        time.sleep(0.02)
    assert deliveries(killed) == "1"
    sql(f"UPDATE typeo_jobs SET lease_until = 0 WHERE id = {killed}")
    assert work() == f"{killed} completed" and state(killed) == "completed|2|"
    assert deliveries(killed) == "1"

    stale = enqueue(3)
    with paused_worker(command, env, site) as (worker, release):
        sql(f"UPDATE typeo_jobs SET lease_until = 0 WHERE id = {stale}")
        assert work() == f"{stale} completed"
        release.touch()
        stdout, stderr = worker.communicate(timeout=8)
        assert worker.returncode == 0 and stdout.strip() == f"{stale} lease-lost", (stdout, stderr)
    assert state(stale) == "completed|2|" and deliveries(stale) == "1"

    exhausted = enqueue(4, max_attempts=1)
    assert work(TYPE_O_JOB_TEST_FAIL="1") == f"{exhausted} dead"
    assert state(exhausted) == "dead|1|handler-exit"
    expired = enqueue(5, max_attempts=1)
    sql(f"UPDATE typeo_jobs SET state = 'running', attempts = 1 WHERE id = {expired}")
    assert work() == "idle" and state(expired) == "dead|1|lease-expired"

    first, second = enqueue(6), enqueue(7)
    with ThreadPoolExecutor(2) as pool:
        outcomes = set(pool.map(lambda _: work(), range(2)))
    assert outcomes == {f"{first} completed", f"{second} completed"}
    assert deliveries(first) == deliveries(second) == "1"

    with subprocess.Popen(command[:-1], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as worker:
        try:
            background = enqueue(8)
            deadline = time.monotonic() + 8
            while state(background) != "completed|1|" and worker.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            assert state(background) == "completed|1|" and deliveries(background) == "1"
        finally:
            if worker.poll() is None:
                worker.terminate()
            worker.communicate(timeout=5)

    timeout = enqueue(9, max_attempts=1)
    # Fill the input pipe while the timeout fixture pauses before reading stdin.
    padding = " " * 32000
    sql(f"UPDATE typeo_jobs SET payload = payload || '{padding}' WHERE id = {timeout}")
    (site / "job-release").unlink(missing_ok=True)
    try:
        assert work(TYPE_O_JOB_TEST_PAUSE="1") == f"{timeout} dead"
        assert state(timeout).startswith("dead|1|handler-") and deliveries(timeout) == "0"
    finally:
        (site / "job-release").touch()
    print(f"{backend}: retries, concurrent claims, crash recovery, stale leases, and handler timeout passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        # Each backend has its own queue, so the timeout checks can run together.
        with ThreadPoolExecutor(2) as pool:
            for result in [pool.submit(check_jobs, args.type_o.resolve(), directory, env, backend)
                           for backend in ("sqlite", "postgres")]:
                result.result()

#!/usr/bin/env python3
"""Exercise generated project authorization over HTTP on disposable databases."""

import argparse
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent.parent
DATABASES = runpy.run_path(str(ROOT / "tools/check-databases.py"))
run = DATABASES["run"]


def check_policies(exe, directory, env, backend):
    site = directory / backend
    run(exe, "new", site, "fieldnote", env=env)
    migrations = site / "migrations"
    if backend == "postgres":
        migrations /= "postgres"
        migrations.mkdir(parents=True)

    # Check both paths for installing the shared migration and both field renderers.
    if backend == "postgres":
        run(exe, "generate", "policies", site, env=env)
        fields = ["points:integer", "title:text"]
    else:
        fields = ["title:text", "points:integer"]
    run(exe, "generate", "resource", "entries", *fields, "--site", site, "--project", env=env)
    assert len(list(migrations.glob("*_typeo_project_policy.sql"))) == 1
    assert "already exists" in run(exe, "generate", "policies", site, env=env)

    assert "1 request test(s) passed" in run(exe, "test", site, env=env)
    assert not (site / "dist").exists() and not (site / ".type-o-data").exists()
    print(f"{backend}: project membership, role changes, scoped pagination, and denied writes passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        for backend in ("sqlite", "postgres"):
            check_policies(args.type_o.resolve(), directory, env, backend)

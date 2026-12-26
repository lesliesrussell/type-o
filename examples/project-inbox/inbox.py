#!/usr/bin/env python3
"""Generate and evolve the Type-O project inbox comparison app."""

import argparse
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TYPE_O = HERE.parent.parent / "type-o"
CATEGORY_UP = """ALTER TABLE type_o_inbox ADD COLUMN category TEXT NOT NULL DEFAULT 'General' CHECK (length(trim(category)) > 0);
ALTER TABLE typeo_processed_inbox ADD COLUMN category TEXT NOT NULL DEFAULT 'General' CHECK (length(trim(category)) > 0);
"""
CATEGORY_DOWN = """ALTER TABLE typeo_processed_inbox DROP COLUMN category;
ALTER TABLE type_o_inbox DROP COLUMN category;
"""
SEED = """INSERT INTO typeo_projects (id, name) VALUES (1, 'Launch'), (2, 'Operations')
ON CONFLICT (id) DO NOTHING;
INSERT INTO typeo_project_members (project_id, actor, role) VALUES
    (1, 'editor', 'editor'), (1, 'viewer', 'viewer'), (2, 'outsider', 'editor')
ON CONFLICT (project_id, actor) DO NOTHING;
"""
ACTION = Path("src/actions/inbox/main.blood")
MODEL = Path("src/shared/app/record_inbox.blood")
PAYLOAD = Path("src/shared/app/saved_job.blood")
WORKER = Path("src/jobs/inbox-saved/main.blood")
REQUEST_TEST = Path("tests/requests/inbox/resource_test.blood")


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"Expected one occurrence of {before!r}. Start from the generated inbox baseline.")
    return source.replace(before, after, 1)


def new(args):
    destination = args.site.resolve()
    if destination.exists():
        raise ValueError(f"Choose a new directory: {destination}")
    if not re.fullmatch(r"https?://(?:[A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?", args.origin):
        raise ValueError("Use an HTTP or HTTPS origin without a path")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".inbox-", dir=destination.parent) as staging:
        site = Path(staging) / "app"
        subprocess.run([args.type_o, "new", site, "fieldnote"], check=True)
        if args.database == "postgres":
            (site / "migrations/postgres").mkdir(parents=True)
        subprocess.run([args.type_o, "generate", "resource", "inbox", "title:text",
                        "--project", "--attachments", "--site", site], check=True)

        (site / "src/pages/about.typo").unlink()
        (site / "public/site.css").unlink()
        shutil.copy2(HERE / "index.typo", site / "src/pages/index.typo")
        shutil.copy2(HERE / "inbox.css", site / "public/inbox.css")
        action = site / ACTION
        action.write_text(replace_once(action.read_text(), r'<title>$LABEL</title><main>',
            r'<title>$LABEL · Project Inbox</title><link rel=\"stylesheet\" href=\"/inbox.css\">'
            r'<header class=\"site-header\"><a class=\"site-brand\" href=\"/\">Project Inbox</a></header><main>'))

        config = site / "config"
        config.mkdir()
        (config / "package.blood").write_text('Package { name: "inbox_config" }\n')
        (config / "sdk.blood").write_text(subprocess.check_output([args.type_o, "config", "--sdk"], text=True))
        db = "SQLite" if args.database == "sqlite" else "PostgreSQL"
        (config / "app.blood").write_text(f'''namespace app_config

pub fn configure() -> type_o_config.AppConfig {{
    type_o_config.AppConfig {{
        origin: {json.dumps(args.origin)},
        database: .{db},
        authentication: .TrustedProxy,
        emit_browser_loader: false,
    }}
}}
''')
        site.rename(destination)
    print(f"Project Inbox source: {destination}")


def category_tests(source):
    for before, after in (
        ('        ]\n        fields.push(type_o_request.Field { name: "board"',
         '        type_o_request.Field { name: "category", value: "Support" },\n'
         '        ]\n        fields.push(type_o_request.Field { name: "board"'),
        ('        let created = type_o_request.post(client, endpoint, fields)?',
         '''        let missing_category = fields.clone()
        missing_category[1].value = ""
        let rejected = type_o_request.post(client, endpoint, missing_category)?
        type_o_request.expect_status(rejected, 422)?
        assert rejected.body.contains("category-error")
        assert type_o_request.queued_payloads<type_o_resource_job.Saved>("inbox-saved")?.is_empty()
        let created = type_o_request.post(client, endpoint, fields)?'''),
        ('        assert created_jobs.len() == 1', '        assert created_jobs.len() == 1 && created_jobs[0].category == "Support"'),
        ('        let edited = type_o_request.post(peer_editor, endpoint, fields)?',
         '        fields[1].value = "Operations"\n        let edited = type_o_request.post(peer_editor, endpoint, fields)?'),
        ('        assert saved_jobs.len() == 2', '        assert saved_jobs.len() == 2 && saved_jobs[1].category == "Operations"'),
        (r'        assert type_o_request.sql("SELECT revision FROM typeo_processed_inbox WHERE record_id = $id ORDER BY revision")? == "1\n2"',
         r'        assert type_o_request.sql("SELECT category FROM typeo_processed_inbox WHERE record_id = $id ORDER BY revision")? == "Support\nOperations"'),
    ):
        source = replace_once(source, before, after)
    return source


def add_category(args):
    site = args.site.resolve()
    migrations = site / "migrations"
    postgres = (migrations / "postgres").is_dir()
    if postgres:
        migrations /= "postgres"
    up = migrations / "005_inbox_category.sql"
    down = migrations / "down" / up.name
    if up.exists() or down.exists():
        raise ValueError("Category migration already exists")
    # Check every generated input before writing the application change.
    adapter = "type_o_postgres" if postgres else "type_o_sqlite"
    old = {path: (site / path).read_text() for path in (ACTION, MODEL, PAYLOAD, WORKER, REQUEST_TEST)}
    worker = replace_once(old[WORKER], '(job_id, record_id, revision) VALUES ($$1, $$2, $$3)',
                          '(job_id, record_id, revision, category) VALUES ($$1, $$2, $$3, $$4)')
    worker = replace_once(worker, '.Integer { value: job.payload.revision },',
                          '.Integer { value: job.payload.revision },\n                .Text { value: job.payload.category.clone() },')
    updated = {
        ACTION: replace_once(old[ACTION], 'Saved { record_id: saved.id, revision: saved.revision }',
                             'Saved { record_id: saved.id, revision: saved.revision, category: saved.category.clone() }'),
        MODEL: replace_once(old[MODEL], ' title: str = "",', f' title: str = "",\n    @{adapter}.Model(editable, max_bytes: 64) category: str = "",'),
        PAYLOAD: replace_once(old[PAYLOAD], '    revision: i64,', '    revision: i64,\n    category: str = "General",'),
        WORKER: worker,
        REQUEST_TEST: category_tests(old[REQUEST_TEST]),
        up.relative_to(site): CATEGORY_UP,
        down.relative_to(site): CATEGORY_DOWN,
    }
    written = []
    try:
        for path, content in updated.items():
            with tempfile.NamedTemporaryFile(mode="w", dir=site / path.parent, delete=False) as temporary:
                try:
                    temporary.write(content)
                    temporary.close()
                    Path(temporary.name).replace(site / path)
                finally:
                    Path(temporary.name).unlink(missing_ok=True)
            written.append(path)
    except (OSError, KeyboardInterrupt):
        for path in reversed(written):
            if path in old:
                (site / path).write_text(old[path])
            else:
                (site / path).unlink()
        raise

    for path, content in updated.items():
        diff = tuple(difflib.ndiff(old.get(path, "").splitlines(), content.splitlines()))
        added = sum(line.startswith("+ ") for line in diff)
        removed = sum(line.startswith("- ") for line in diff)
        print(f"+{added:<3} -{removed:<3} {path}")


def seed(args):
    site = args.site.resolve()
    if (site / "migrations/postgres").is_dir():
        if not os.environ.get("PGDATABASE"):
            raise ValueError("Set PGDATABASE to the inbox database before provisioning")
        subprocess.run(["psql", "--no-psqlrc", "--no-password", "--set", "ON_ERROR_STOP=1"],
                       input=f"BEGIN;\n{SEED}COMMIT;\n", text=True, check=True)
    else:
        database = site / ".type-o-data/app.sqlite3"
        with sqlite3.connect(database.as_uri() + "?mode=rw", uri=True) as connection:
            connection.executescript(f"PRAGMA foreign_keys = ON;\nBEGIN;\n{SEED}COMMIT;")
    print("Provisioned project 1 (editor, viewer) and project 2 (outsider).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=TYPE_O)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("new", help="Generate the baseline app")
    create.add_argument("site", type=Path)
    create.add_argument("--database", choices=("sqlite", "postgres"), default="sqlite")
    create.add_argument("--origin", default="http://127.0.0.1:4321")
    create.set_defaults(action=new)
    for name, action, help_text in (
        ("add-category", add_category, "Apply the measured required-field change"),
        ("seed", seed, "Provision the example projects and actors"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("site", type=Path)
        command.set_defaults(action=action)
    args = parser.parse_args()
    args.type_o = args.type_o.resolve()
    try:
        args.action(args)
    except (ValueError, OSError, subprocess.SubprocessError, sqlite3.Error) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()

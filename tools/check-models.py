#!/usr/bin/env python3
"""Check model query and resource pagination parity with disposable databases."""

import argparse
from http.client import HTTPConnection
from pathlib import Path
import re
import runpy
import sqlite3
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
DATABASES = runpy.run_path(str(ROOT / "tools/check-databases.py"))
run = DATABASES["run"]
AUTH = DATABASES["AUTH"]

MODEL_TEST = r'''
namespace DATABASE

extern service QueryCounter {
    fn calls() -> u64 = "COUNTER";
}

@derive(std.Json, Model)
struct Entry {
    id: i64 = 0,
    parent: i64 = 0,
    owner: str = "",
    title: str = "",
}

test "scoped pages and batched relationships" {
    provide { Native, QueryCounter } {
        let db = OPEN?
        defer close(move db)
        execute(db, "CREATE TABLE model_entries(id BIGINT PRIMARY KEY, parent BIGINT NOT NULL, owner TEXT NOT NULL, title TEXT NOT NULL)")?
        execute(db, "INSERT INTO model_entries VALUES (1, 2, 'alice', 'pct%_&'), (2, 0, 'alice', 'pct%_&'), (3, 2, 'bob', 'pct%_&'), (4, 2, 'alice', 'pctXY&')")?
        let scope = ModelPredicate { column: "owner", value: .Text { value: "alice" } }
        let search = ModelPredicate { column: "title", comparison: .Contains, value: .Text { value: "%_&" } }
        let order = ModelOrder { column: "title", descending: true }
        let first = query_models(db, "model_entries", Entry {}, ModelQuery {
            filters: [scope.clone(), search.clone()], order: order.clone(), limit: 1,
        })?
        assert first.rows.len() == 1 && first.rows[0].id == 2
        let .Some(cursor) = first.next else { assert false; return }
        let second = query_models(db, "model_entries", Entry {}, ModelQuery {
            filters: [scope.clone(), search], order, after: .Some(cursor), limit: 1,
        })?
        assert second.rows.len() == 1 && second.rows[0].id == 1 && second.next.is_none()
        let before_children = QueryCounter.calls()
        let children = has_many(db, "model_entries", Entry {}, "parent", [98, 2, 2], [scope.clone()])?
        assert QueryCounter.calls() - before_children == 1
        assert children.len() == 2 && children[0].key == 98 && children[0].rows.is_empty()
        assert children[1].key == 2 && children[1].rows.len() == 2
        assert children[1].rows[0].id == 1 && children[1].rows[1].id == 4
        let before_parents = QueryCounter.calls()
        let parents = belongs_to(db, "model_entries", Entry {}, [3, 2, 98, 2], [scope])?
        assert QueryCounter.calls() - before_parents == 1
        assert parents.len() == 3 && parents[0].key == 3 && parents[0].row.is_none()
        assert parents[2].key == 98 && parents[2].row.is_none()
        let .Some(parent) = parents[1].row else { assert false; return }
        assert parents[1].key == 2 && parent.id == 2
        let before_empty = QueryCounter.calls()
        assert has_many(db, "model_entries", Entry {}, "parent", [])?.is_empty()
        assert QueryCounter.calls() == before_empty
    }
}
'''


def check_models(exe, directory, env, backend):
    site = directory / backend
    postgres = backend == "postgres"
    run(exe, "new", site, "fieldnote", env=env)
    if postgres:
        (site / "migrations/postgres").mkdir(parents=True)
    run(exe, "generate", "resource", "entries", "title:text", "points:integer", "--site", site, env=env)
    action = site / "src/actions/entries"
    native = "type_o_pg" if postgres else "type_o_sqlite"
    counter = native + "_test_query_calls"
    bridge = action / f"{backend}_bridge.c"
    function = native + ("_run" if postgres else "_prepare")
    source, count = re.subn(
        rf"int32_t {function}\([^)]*\) \{{",
        lambda match: f"static uint64_t query_calls;\nuint64_t {counter}(void) {{ return query_calls; }}\n\n"
        f"{match[0]}\n    ++query_calls;",
        bridge.read_text(),
    )
    assert count == 1
    bridge.write_text(source)
    (action / "query_test.blood").write_text(
        MODEL_TEST.replace("DATABASE", f"type_o_{backend}").replace("COUNTER", counter)
        .replace("OPEN", "open()" if postgres else 'open(":memory:", true)')
    )
    main = action / "main.blood"
    source = main.read_text()
    hook = '        let event = if created'
    assert source.count(hook) == 1
    # Extend the generated transaction with a second application write.
    main.write_text(source.replace(hook,
        f'        type_o_{backend}.execute(db, "UPDATE resource_totals SET writes = writes + 1")?\n'
        + hook))
    migrations = site / ("migrations/postgres" if postgres else "migrations")
    up = next(migrations.glob("*_create_entries.sql"))
    down = migrations / "down" / up.name
    up.write_text(up.read_text() + "CREATE TABLE resource_totals(writes INTEGER NOT NULL);\n"
                  "INSERT INTO resource_totals VALUES (0);\n")
    down.write_text("DROP TABLE resource_totals;\n" + down.read_text())
    config = site / "config"
    config.mkdir()
    (config / "package.blood").write_text('Package { name: "models_config" }\n')
    (config / "sdk.blood").write_text(run(exe, "config", "--sdk", env=env))
    (config / "app.blood").write_text("""namespace app_config

pub fn configure() -> type_o_config.AppConfig {
    type_o_config.AppConfig {
        origin: "http://127.0.0.1",
        database: .BACKEND,
        authentication: .TrustedProxy,
        emit_browser_loader: false,
    }
}
""".replace("BACKEND", "PostgreSQL" if postgres else "SQLite"))
    declaration = action / "action_contract.blood"
    public_contract = declaration.read_text()
    declaration.write_text(public_contract.replace("authenticated: false", "authenticated: true"))
    assert "1 request test(s) passed" in run(exe, "test", site, env=env, timeout=180)
    assert not (site / "dist").exists() and not (site / ".type-o-data").exists()
    if postgres:
        assert run("psql", "-qAtc", "SELECT to_regclass('type_o_entries') IS NULL", env=env).strip() == "t"
    declaration.write_text(public_contract)

    # Add a field to an ordinary resource through its model and schema only.
    source = main.read_text()
    anchor = ' points: i64 = 0,'
    assert source.count(anchor) == 1
    main.write_text(source.replace(anchor, anchor +
        f'\n    @type_o_{backend}.Model(editable, label: "SKU", max_bytes: 12) sku: str = "",'))
    up.write_text(up.read_text() + "ALTER TABLE type_o_entries ADD COLUMN sku TEXT NOT NULL DEFAULT '';\n")

    run(exe, "migrate", site, env=env)
    seed = """
        WITH RECURSIVE numbers(n) AS (
            SELECT 1 UNION ALL SELECT n + 1 FROM numbers WHERE n < 51
        )
        INSERT INTO type_o_entries(id, owner, revision, title, points)
        SELECT n, '', 1, 'Visible ' || CAST(n AS TEXT), 0 FROM numbers;
        INSERT INTO type_o_entries(id, owner, revision, title, points) VALUES (52, 'other', 1, 'Hidden entry', 0);
    """
    def sql(statement):
        if postgres:
            return run("psql", "-qAtc", statement, env=env).strip()
        with sqlite3.connect(site / ".type-o-data/app.sqlite3") as db:
            return "\n".join("|".join(map(str, row)) for row in db.execute(statement))

    if postgres:
        sql(seed)
        sql("SELECT setval(pg_get_serial_sequence('type_o_entries', 'id'), 52)")
    else:
        with sqlite3.connect(site / ".type-o-data/app.sqlite3") as db:
            db.executescript(seed)

    run(exe, "build", site, env=env, timeout=180)
    assert not list((site / "dist").rglob("*.js"))
    port = AUTH["port"]()

    def get(path):
        with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
            return response.read().decode()

    def post(**fields):
        connection = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request("POST", "/_actions/entries", urlencode(fields), {
                "Origin": f"http://127.0.0.1:{port}",
                "Content-Type": "application/x-www-form-urlencoded",
            })
            response = connection.getresponse()
            return response.status, response.getheader("Location"), response.read().decode()
        finally:
            connection.close()

    with AUTH["process"](backend, [exe, "preview", site, str(port)], directory, env, port):
        first = get("/entries/")
        assert first.count(">Visible ") == 50 and "Hidden entry" not in first
        assert 'href="/entries/?before=2">Older records' in first
        second = get("/entries/?before=2")
        assert second.count(">Visible ") == 1 and ">Visible 1<" in second
        assert "Newest records" in second and "Older records" not in second
        assert '<label for="sku">SKU</label>' in first
        status, _, body = post(field1="Draft", field2="4", sku="&" * 13)
        assert status == 422 and 'aria-describedby="sku-error"' in body
        assert 'value="' + '&amp;' * 13 + '"' in body
        status, path, _ = post(field1="Created", field2="4", sku=" ITEM-1 ")
        assert (status, path) == (303, "/entries/53/")
        assert 'name="sku" value="ITEM-1"' in get(path)
        assert sql("SELECT sku FROM type_o_entries WHERE id = 53") == "ITEM-1"
        state = "SELECT title, points, revision FROM type_o_entries WHERE id = 53"
        audits = "SELECT revision, event FROM typeo_audit_entries WHERE record_id = 53 ORDER BY revision"
        totals = "SELECT writes FROM resource_totals"
        assert sql(state) == "Created|4|1" and sql(audits) == "1|created" and sql(totals) == "1"

        status, _, body = post(record=53, revision=1, field1="   ", field2="12", sku="ITEM-1")
        assert status == 422 and "Enter a value." in body and 'value="   "' in body and 'value="12"' in body
        assert 'aria-describedby="field1-error"' in body
        assert sql(state) == "Created|4|1" and sql(audits) == "1|created" and sql(totals) == "1"
        status, _, body = post(record=53, revision=1, field1="Draft", field2="bad", sku="ITEM-1")
        assert status == 422 and "Enter an integer." in body and 'value="Draft"' in body

        # Occupy the next audit key so its insert fails after both earlier writes.
        sql("INSERT INTO typeo_audit_entries VALUES (53, 2, '', 'block')")
        assert post(record=53, revision=1, field1="Rollback", field2="5", sku="ITEM-1")[0] == 500
        assert sql(state) == "Created|4|1" and sql(audits) == "1|created\n2|block" and sql(totals) == "1"
        sql("DELETE FROM typeo_audit_entries WHERE record_id = 53 AND revision = 2")

        assert post(record=53, revision=1, field1="Edited", field2="5", sku="ITEM-1")[0] == 303
        status, _, body = post(record=53, revision=1, field1="Stale", field2="6", sku="ITEM-2")
        assert status == 409 and 'value="ITEM-2"' in body and 'value="Stale"' in body
        assert sql(state) == "Edited|5|2" and sql(audits) == "1|created\n2|edited" and sql(totals) == "2"

    assert "Rolled back" in run(exe, "rollback", site, env=env)
    assert "Applied 1" in run(exe, "migrate", site, env=env)
    print(f"{backend}: scoped queries, batched relationships, generated validation, locking, and atomic writes passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type-o", type=Path, default=ROOT / "type-o")
    args = parser.parse_args()
    with DATABASES["disposable_postgres"]() as (directory, env):
        for backend in ("sqlite", "postgres"):
            check_models(args.type_o.resolve(), directory, env, backend)

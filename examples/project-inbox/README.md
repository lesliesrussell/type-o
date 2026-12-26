# Project Inbox

A Type-O reference app for the developer-workflow comparison with Rails. It uses
the generated project resource, native forms, a shared Blood workspace, private
attachments, and the durable save worker. The build omits the browser loader.

## Build the baseline

From the root of the Type-O repository:

```sh
blood build --release -o type-o
demo=examples/project-inbox/.local/project-inbox
python3 examples/project-inbox/inbox.py new "$demo"
./type-o test "$demo"
./type-o build "$demo"
./type-o migrate "$demo"
python3 examples/project-inbox/inbox.py seed "$demo"
```

For PostgreSQL, use a different app directory and pass `--database postgres`
to `new`. Configure libpq and set `PGDATABASE` before running the commands
against PostgreSQL. The helper provisions a project for `editor` and `viewer`,
and a separate project for `outsider`. It keeps existing memberships when rerun.

Set `TYPE_O_AUTH_KEY` for the web service and matching identity proxy, then run:

```sh
./type-o deploy --check "$demo"
./type-o serve "$demo"
```

Run `./type-o jobs work "$demo"` in a separate terminal with the same database
settings. For a local HTTP smoke check with the example identities:

```sh
curl -fsS -H "X-Type-O-Proxy-Key: $TYPE_O_AUTH_KEY" \
  -H "X-Type-O-Actor: editor" http://127.0.0.1:4321/projects/1/inbox/
```

For browser sign-in configure the [identity gateway](../../deploy/Caddyfile.auth)
and use `--origin` when generating the app to match its public URL. Editors can
create inbox entries and upload attachments. Viewers can open records and
download their files. Actors outside the project cannot access its records.

## Apply the measured change

Stop the app and worker, then add the required **Category** field:

```sh
python3 examples/project-inbox/inbox.py add-category "$demo"
./type-o test "$demo"
./type-o build "$demo"
./type-o migrate "$demo"
./type-o deploy --check "$demo"
```

Restart the same server and worker. New and edited entries require a category.
Existing entries receive `General` from the migration. Pending jobs written by
the baseline decode with the same default. The worker stores the category it
received alongside the record ID and revision.

The helper checks the expected source before making edits and prints the
line changes. The measured change adds 20 lines and removes five across seven
files, including the test and both migrations. The model declaration supplies
the form control, validation, draft recovery, and read-only detail.

| Files | Change |
|---|---|
| Shared model and shared job payload | Declare the field and the old-payload default |
| Action and worker | Enqueue and persist the category in the saved job |
| Blood request test | Exercise missing input and inspect the queued and processed category |
| Forward and reverse migrations | Store the category and give existing records a default |

Run `python3 tools/check-project-inbox.py` for the two-backend rehearsal. It
runs both versions through request tests and release checks, uploads a file
before the migration, downloads it afterward, and processes a queued job from
each version.


## Relate categories to projects

After applying the scalar Category change, stop the app and worker and run:

```sh
python3 examples/project-inbox/inbox.py relate-categories "$demo"
./type-o build "$demo"
./type-o migrate "$demo"
./type-o test "$demo"
./type-o deploy --check "$demo"
```

The migration creates an `inbox_categories` table, adds General to each existing
project, and links every entry to its project’s category of the same name.
Insert additional choices into `inbox_categories(project_id, name)`. The native
select shows only the authorized project’s categories. The saved job continues
to carry the name at the time of the save. To roll back, stop the app and worker,
run `./type-o rollback "$demo"`, then deploy the scalar Category version. The
down migration copies current category names into the scalar field before
dropping the relationship.

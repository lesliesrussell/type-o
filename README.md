# type-o

Type-o is an early full-stack web framework for Blood. It combines typed routes
and form actions, live HTML and WebAssembly islands, and database models for
SQLite and PostgreSQL. App authors write Blood, HTML, and CSS. Type-o generates
the browser glue for interactive pages, and static pages can run without scripts.

## Project documentation

The [public docs](https://lesliesrussell.github.io/type-o/) and [API reference](https://lesliesrussell.github.io/type-o/api/) are built with type-o. Edit the [site sources](website/)
and regenerate the [GitHub Pages output](docs/) from the repository root:

```sh
./tools/build-docs.sh
```

The script needs Blood and `rsync`. It builds the site, checks its links, and
synchronizes the generated `docs/` folder. The `.nojekyll` file tells GitHub
Pages to publish the prebuilt files. The site uses relative links so it works
at a repository subpath such as `/type-o/`. After the repository is on GitHub,
select **Deploy from a branch** in **Settings → Pages** and choose the branch
containing `docs/` and the `/docs` folder. [GitHub Pages publishing sources](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

To work on the documentation site locally, run `./type-o dev website`.

## Create a site

Build the standalone CLI from this repository, then scaffold a project:

```sh
blood build -o type-o
./type-o new my-site
./type-o dev my-site
```

Open `http://127.0.0.1:4321/`. The Fieldnote starter includes a responsive
home page, an about page, and a shared layout. Edit `my-site/public/site.css`
to change the palette, type, and spacing. The starter uses local HTML and CSS
with system fonts, and builds without a Wasm linker.

Run `./type-o help` to list commands. From this repository, you can also run:

```sh
./type-o build my-site
./type-o preview my-site
```

## Generate a migration

Run `./type-o generate migration add_issue_priority ./tracker` to create the
next SQL file in the site's migration directory. Write SQL in the draft before
running `./type-o migrate ./tracker`. The same command works with SQLite and
PostgreSQL projects.

Use `./type-o migrations ./tracker` to inspect migration history.
Add `--json --check` in CI to report drafts, pending changes, or files that
no longer match the applied history. The command does not change the database.

Pass `--reversible` to generate a matching file under `down/`. Fill in both
files before migrating. `./type-o rollback ./tracker` runs the SQL recorded
when the latest migration was applied. If there is no recorded down SQL,
the command stops.

## Generate an application resource

```sh
./type-o generate resource tasks title:text points:integer --site ./tracker
./type-o migrate ./tracker
```

The generator creates a model, named routes, native create and edit forms,
tests, and the paired migration. The collection shows 50 records per page
within the current actor’s scope. Create and edit return field errors with
submitted values intact. A successful write commits its audit entry in
the same transaction. Run `type-o routes ./tracker` after building
to inspect the generated endpoints. Start with the [resource guide](https://lesliesrussell.github.io/type-o/start/#generate-a-resource)
for the route, authentication settings, and backend requirements.

## Generate a project-scoped resource

```sh
type-o generate resource tasks title:text --project --site ./tracker
type-o migrate ./tracker
```

Project resources require a trusted identity proxy. Add rows to `typeo_projects`
and give actors `viewer` or `editor` membership in `typeo_project_members`.
Project members can read collections and records under `/projects/<project>/tasks/`.
Editors can create and edit records within their projects.

The generated request suite verifies both roles, cross-project isolation,
scoped pagination, and transactional denial. See the
[project authorization guide](https://lesliesrussell.github.io/type-o/reference/#project-authorization).

## Share a Blood definition across the app

Generated project resources use a Blood workspace. Models, project policies,
and job payloads live in `src/shared/app/`, and actions, workers, and request
tests depend on that package. A change to the attachment cleanup payload is
checked at the producer and worker when they build.

Commit `workspace.blood` and `src/shared/` with the app. See the
[shared modules guide](https://lesliesrussell.github.io/type-o/reference/#shared-modules)
for local dependencies and the release workflow.

## Attach files to project records

```sh
type-o generate resource documents title:text --project --attachments --site ./tracker
type-o build ./tracker
type-o migrate ./tracker
type-o jobs work ./tracker
```

Editors can upload files up to 256 KiB. Project viewers can download them.
Files live in the private `.type-o-data/attachments/` directory and are
served through the authorized record route. The worker removes abandoned
uploads. Managed SQLite backups preserve the files in a sibling
`.attachments` directory when the snapshot contains attachments.

See the [attachment guide](https://lesliesrussell.github.io/type-o/reference/#attachments)
for deployment and tests.

## Run background jobs

Generated resources enqueue a typed follow-up in the same transaction as the
record and its audit entry. Build and migrate the app, then run the worker
alongside the web service.

```sh
type-o build ./tracker
type-o migrate ./tracker
type-o jobs work ./tracker
```

Existing apps can add the shared schema with `type-o generate jobs ./tracker`.
Job handlers are Blood packages under `src/jobs/`. SQLite and PostgreSQL
workers retry failures and reclaim expired leases. Delivery is at least once,
so handlers can use the job ID to deduplicate their effects. See the
[background jobs guide](https://lesliesrussell.github.io/type-o/reference/#background-jobs)
for authoring, deployment, and request tests.

## Check a production release

Use `type-o config --sdk` to define a typed Blood app configuration for the
public origin, database, loopback port, and proxy authentication. Keep secrets
in the service environment. Build and migrate the candidate, then run
`type-o deploy --check ./tracker --json` before starting it. Probe
`/_type-o/ready` on the loopback server after startup.

`python3 tools/check-releases.py` rehearses a failed migration and recovery
on both databases. See the [deployment guide](https://lesliesrussell.github.io/type-o/deploy/#release-check)
for the release sequence and rollback procedures.

## Test an application over HTTP

Run `./type-o test ./tracker` to run its Blood action tests and the request
packages under `tests/requests/`. The resource generator includes a request
package that covers create, validation, stale edits, and rollback after an
audit write fails.

Each request package gets a temporary application build, a freshly migrated
database, and a loopback server. Request tests use `curl` and the selected
database tools on macOS or Linux. SQLite uses `sqlite3`. PostgreSQL uses
`initdb`, `pg_ctl`, `psql`, and libpq located through `pg_config` or
`TYPE_O_LIBPQ`. The PostgreSQL test cluster uses a private Unix socket.

See the [request testing guide](https://lesliesrussell.github.io/type-o/reference/#request-tests)
for the Blood client and fixture helpers.

## Inspect the compiled routes

Run `./type-o routes my-site` after building. It lists canonical HTML pages,
GET and HEAD action routes, and POST handlers. The output shows which actions
require a verified account and where a dynamic route takes precedence over a
static page. Add `--json` for scripts and editor tooling.

For links generated by Blood actions, declare named page routes, opt into
those names with `route_links`, and use the helper from `./type-o routes --sdk`.
Rebuilding after a path change updates consumers of the route name.
[Named route API](https://lesliesrussell.github.io/type-o/api/#named-routes)

## Create an app

```sh
./type-o new notebook app
./type-o dev notebook
```

The app starter includes a Notebook with typed actions, live form updates,
and SQLite storage. Building it needs the SQLite library and headers.
The running Notebook worker links to the library and keeps its connection
open across requests. The `sqlite3` command is used by the migration runner. Dev
applies pending migrations before the app starts and when migration files
change. Put SQL in ordered files such as `migrations/002_tags.sql`. Each file
runs inside a transaction supplied by type-o. Keep transaction commands and
SQLite shell directives out of the files. Applied files are kept in the
database's migration history and edits to them are rejected.

Run `type-o test notebook` to run the Blood tests in the action packages.

For production, set `site.url` and follow the [SQLite release workflow](https://lesliesrussell.github.io/type-o/deploy/#sqlite-releases) for deployment, backup, and rollback. The database lives outside `dist/` and survives rebuilds.

## Build the Project Inbox

The [Project Inbox example](examples/project-inbox/README.md) is the Type-O side
of the Rails workflow comparison. It includes project roles, private
attachments, and a durable worker. Follow the upgrades to add a required
Category field and then migrate it to a project-scoped relationship.

## Create a team issue tracker

```sh
./type-o new ./tracker tracker
```

The tracker uses SQLite, typed Blood actions, and authenticated project routes.
Editors create and update issues. Viewers read and search the projects they
belong to. The project list refreshes in the browser, and revision checks
reject stale edits. Issue activity records the verified account.

Set `tracker/site.url` to the app's HTTPS origin. Deploy behind the authenticated
Caddy configuration and provision projects and memberships as described in the
[team tracker deployment guide](https://lesliesrussell.github.io/type-o/deploy/#team-tracker).

Choose `./type-o new ./tracker tracker-postgres` for PostgreSQL. Its worker
uses libpq, and `type-o migrate` applies files in `migrations/postgres/`
using `psql`. Set `PGDATABASE` and the libpq connection settings for the
migration command and service. [PostgreSQL setup](https://lesliesrussell.github.io/type-o/deploy/#postgres-tracker)

With the DuckDB CLI on your path, run `./type-o report ./tracker` for daily
created and edited issue counts per project. It works with either tracker
database. The backend regression suite exercises both trackers and a
Parquet round-trip using disposable databases.
[DuckDB reporting](https://lesliesrussell.github.io/type-o/deploy/#duckdb-reports)

```sh
python3 tools/check-databases.py
```

## Map database rows to Blood models

The SQLite and PostgreSQL starters include model helpers for typed inserts, lookups, and
updates. Derive `std.Json` and `type_o_sqlite.Model` on a struct with an
`id: i64` and named `i64` or `str` columns. Use an `INTEGER PRIMARY KEY` named
`id` in the SQL migration. The tracker uses bound project and revision
filters for issue edits and writes activity in the same transaction.
Use `type_o_postgres.Model` with the PostgreSQL starter and an identity column in its migration. SQLite model writes require SQLite 3.35 or newer.
In a generated resource, declare a field with
`@type_o_sqlite.Model(editable, max_bytes: 64) category: str = ""` (or use
`type_o_postgres.Model`). Type-O accepts the field in the native form, validates
it, keeps the submitted draft when validation fails or a revision conflicts,
and shows the saved value in read-only details. Add a migration for the column.
If the field belongs in a queued job, update the payload and consumers explicitly.

For a foreign key, declare a required editable `i64` with
`belongs_to: "categories"` in the model annotation. Type-O renders a native
select using the resource’s owner or project scope, validates the submitted
ID in that scope, and displays the related name. Define the related table
and foreign key in a migration. See the
[scoped relationship guide](https://lesliesrussell.github.io/type-o/reference/#relationship-fields).

Use `query_models` for typed predicates, ordering, and cursor pagination.
Use `has_many` and `belongs_to` to batch integer relationship keys in one
query per nonempty call. Apply the relevant owner or project scope with
each query and relationship lookup. Run `python3 tools/check-models.py`
with PostgreSQL tools on PATH to check parity against disposable databases.

Use `insert_validated` and `update_validated` to run a Blood validator before
writing. Use `transaction` for a unit of work that includes the model,
related records, and audit entries. A database error returned from the
transaction callback rolls back every write inside it. The integration
suite verifies this through a generated edit on both databases.

[Database model guide](https://lesliesrussell.github.io/type-o/reference/#sqlite-models)
[SQLite RETURNING](https://sqlite.org/lang_returning.html)

## Build the framework fixture

The root `src/` and `public/` directories form an integration fixture for native
form actions and the Wasm compiler path. Build it with Blood and `wasm-ld`:

```sh
blood run -- build
```

Pass a site directory to build a different project:

```sh
blood run -- build path/to/site
```

Pages in `src/pages/` map to HTML in `dist`. For example, `index.typo`
produces `dist/index.html`, `guide/install.typo` produces
`dist/guide/install/index.html`, and `404.typo` produces `dist/404.html`.
Files in `public` are copied as-is. The build reports conflicting output
paths and preserves the last successful output if rendering fails.

The `.typo` format supports HTML with optional frontmatter. Frontmatter accepts
one declaration per line with double-quoted string literals. Use `{name}` for
HTML-escaped substitution and `<Name />` to render an imported template.

```html
---
import Notice from "../components/Notice.typo"
const title = "News & updates"
---
<h1>{title}</h1>
<Notice />
```

## Shared layouts

Declare a relative layout path in a page's frontmatter, for example
`layout "../layouts/Site.typo"`. The layout uses `<slot />` for the
rendered page body and can read the page's string constants, such as
`{title}`, with the same HTML escaping. The documentation pages share the layout in `website/src/layouts/Docs.typo`.

## Preview over HTTP

After building, run `blood run -- preview` and open
`http://127.0.0.1:4321/`. Preview serves the existing `dist/` directory,
including WebAssembly with the `application/wasm` content type. It listens
on loopback for local development. Directory URLs redirect to their canonical
trailing-slash form to keep relative links working. To preview another site or use another port,
run `blood run -- preview path/to/site 8080`.

Use `blood run -- dev` to build and start preview. On each request, dev checks
`src/`, `public/`, `migrations/`, `assets.json`, and `site.url` for changes, so reloading the page after an edit serves
the updated build. Failed rebuilds are reported in the terminal and the server
continues serving the last successful build. Keep templates and assets inside
the watched paths for changes to be picked up on reload.

## WebAssembly packages

Place a Blood package with an `entry` in `src/islands/<name>/`. The build
compiles each package in Blood's development mode for `wasm32-unknown-unknown`
and writes `dist/_islands/<name>.wasm` and the shared `dist/_islands/loader.js`.

Blood needs a compatible `wasm-ld` for these packages. Put it on `PATH` or
set `BLOOD_WASM_LD` to its absolute path. Sites without island packages can
build with the native Blood toolchain alone.

Add this markup to an opt-in page at your site root. For a nested page,
adjust the script URL relative to that page. The loader resolves the Wasm
URL relative to itself, so the site can also be served from a subpath.

```html
<section data-island="counter" aria-label="WebAssembly counter">
  <p>Count <output data-island-value aria-live="polite">0</output></p>
  <button type="button" data-island-call="counter_update"
          data-island-arg="1" disabled>Add one</button>
  <p data-island-error role="status" hidden>The counter could not start.</p>
</section>
<script type="module" src="./_islands/loader.js"></script>
```

`data-island` names the package directory. Each button names an `@export`
function with signature `(u32, u32) -> u32`. On click, the loader passes the
current value and the button's argument to the export, then displays the
returned value in the output. Each island has its own Wasm instance and
value. Counter modules instantiate without host imports. A direct child with
`data-island-error` is optional and becomes visible if startup fails.

The repository's home page demonstrates the counter. Run `./type-o build`
and `./type-o preview` from the repo root, then click **Add one** to see the
Blood export update the page.

Reactive islands use `data-island-reactive` to send text input and form
events to a Blood reducer and render keyed lists. The local issue editor
at `/issues/` demonstrates filtering, renaming, and reopening issues.
[Reactive island bindings](https://lesliesrussell.github.io/type-o/deploy/#reactive-islands)

Run `blood check` and `blood test` to verify changes to the generator.

## Components and template control flow

Import a component and pass quoted strings or page constants as props. Props
are available in the component as escaped bindings. Paired component tags
provide a default slot, and `<fill name="…">` supplies a named slot.

```html
---
import Card from "../components/Card.typo"
const heading = "Selected work"
const projects = ["Almanac", "Workshop"]
---
<Card title={heading}>
  <fill name="summary"><p>Two recent projects.</p></fill>
  <if name="heading">
    <ul><each in="projects" as="project"><li>{project}</li></each></ul>
  </if>
</Card>
```

The component can use `{title}`, `<slot name="summary" />`, and `<slot />`.
An `if` renders when its named string binding is nonempty. An `each` repeats
its children for the elements of a frontmatter string list.

## Markdown and content collections

Use a Markdown page under `src/pages/` for the same file-based routing as
templates. Put entries in `src/content/<collection>/<entry>.md` to build
both a collection index and one route per entry. For example,
`src/content/notes/tide.md` builds `/notes/tide/` and appears at `/notes/`.
Collection and entry names use lowercase letters, digits, and hyphens.

The Markdown renderer supports headings, paragraphs, unordered lists,
fenced code blocks, inline code, emphasis, and links to HTTP(S), site-root
paths, and fragments. Embedded HTML is escaped. The first level-one heading
supplies the document title. Add `src/layouts/Content.typo` to use a shared
layout for Markdown pages and collection indexes.

The dark **Waypoint** journal demonstrates these features and native HTML
disclosure. Create it with `./type-o new my-journal waypoint`.

### Collection metadata and custom indexes

An entry can start with a JSON object between two `---` lines:

```markdown
---
{"title":"At the tide line","date":"2026-06-12","summary":"An early walk at low tide.","tags":["coast"]}
---
# At the tide line
```

Metadata is optional. Entries sort by date from newest to oldest, then by
slug. A tag such as `coast` builds `/notes/topic/coast/`. Collection and topic
indexes show ten entries per page, with subsequent pages under `page/2/`,
`page/3/`, and so on.

Create `src/collections/notes.typo` to override the index and topic listing
for the `notes` collection. Iterate over `entries` with
`<each in="entries" as="entry">`. Each entry exposes `title`, `date`,
`summary`, `url`, and `tags`. Iterate over `entry.tags` to link to
individual topics. The template also gets `title`, `topic`, `page`,
`pageCount`, `previous`, `next`, and `feed`. Waypoint includes a working
custom index.

Put your public origin, such as `https://journal.example.org`, in
`site.url` to generate an RSS feed for each collection at `/notes/feed.xml`.
The value applies to all collections.

## Images and local fonts

Store image variants in `public/images/`. Scaffolded projects include
`src/components/ResponsiveImage.typo`, which passes through `srcset`, `sizes`,
intrinsic dimensions, and alternative text. Supply the variants you want the
browser to choose from:

```html
<ResponsiveImage src="/images/coast-800.webp" srcset="/images/coast-480.webp 480w, /images/coast-800.webp 800w" sizes="(max-width: 48rem) 100vw, 50vw" width="800" height="500" alt="Rocky coast at low tide" />
```

Import the component in frontmatter. Use `public/fonts/` for local font
files, and declare them in your stylesheet with `@font-face`:

```css
@font-face {
  font-family: "Journal Sans";
  src: url("/fonts/journal-sans.woff2") format("woff2");
  font-display: swap;
}
```

### Build-time assets

List assets in a site-root `assets.json`. Source paths are relative to
`public/`. Add `widths` to produce resized PNG variants from a PNG, JPEG,
or WebP image.

```json
[
  {"name":"theme","file":"site.css"},
  {"name":"cover","file":"images/cover.jpg","widths":[480,960]}
]
```

Use `{asset.theme.url}`, `{asset.cover.url}`, and
`{asset.cover.srcset}` in generated HTML. The build writes fingerprinted
files and a manifest under `dist/_assets/`. The local HTTP server gives
fingerprinted files an immutable cache header. Resize uses macOS
`sips` or ImageMagick's `magick` elsewhere. Fingerprinting alone needs
neither.

Run `type-o check my-site` after building to check local page links, image
sources, and responsive variants in the generated HTML. It reports missing
references and returns a nonzero exit code.

## Blood form actions

The local preview server accepts same-origin, URL-encoded POST forms under
`/_actions/<name>`. Put the handler in an independent Blood package such
as `src/actions/greet/`. The build compiles the native executable. At request
time, the handler reads the form body from stdin and writes HTML to stdout.
The root integration fixture demonstrates this workflow at `/guide/`. Use the loopback URL
printed by the CLI when submitting the form.

The repository also includes **Daymark**, a local work planner. Build and
preview the root site, then open `/todo/`. Use projects, priorities, due
dates, and notes to organize tasks. Search and filter the board, move
tasks into progress, and track completion. The board is shared by visitors
to that server and persists in `.type-o-todo.json` in the site directory.
Daymark uses the browser loader for live search, in-place form updates, and
drag-and-drop between workflow stages. The stage select and Move button
provide the same workflow through ordinary HTML forms.

### Run requests concurrently

Dev, preview, and serve use eight connection workers with a queue of up to
24 accepted connections. Slow request reads and actions can share the
server with independent requests. Dev publishes a rebuild after the prior
build's active requests finish.

An action's optional `execution` setting selects how its Blood program runs:

- `serial` is the default. One-shot actions that use this mode run one at
  a time on the site. Existing actions without a declaration retain this
  behavior.
- `parallel` runs a fresh process per request without the shared serial
  lock. Manage concurrent updates in the app, for example with database
  transactions.
- `worker` keeps one Blood process per action. Requests to that action
  run one at a time within that process. Different workers can run
  concurrently.

Workers require `"response": "page"`. A worker reads one typed JSON request
per line until stdin closes and writes one compact JSON page response per
line. Reserve stdout for the response protocol. The server caps each worker exchange at three
seconds and each response line at 1 MiB. An interrupted or invalid
exchange discards the process. The next request can start a fresh one.
The server does not replay the failed request because it may already
have changed data. A successful dev rebuild retires the previous workers.

The Notebook starter separates its typed `handle` function from the worker
loop in `worker.blood`. The worker opens SQLite once and passes that
connection to each handler.

### Use SQLite from Blood

The app starter includes the reusable `type_o_sqlite` module and a small
native adapter for SQLite’s C ABI. Copy `sqlite.blood` and
`sqlite_bridge.c` into another native Blood package and use the starter's
SQLite FFI and link settings in its `package.blood`.

Open a connection inside `provide { type_o_sqlite.Native }` and close it
once with `defer`. Pass values separately from the SQL text to `execute` or
`query`. Values support integers, reals, text, blobs, and NULL. Each call
prepares and finalizes one statement. Use `transaction` with a callback
returning `Result` to commit on success or roll back on failure.

```blood
let db = type_o_sqlite.open(".type-o-data/app.sqlite3")?
defer type_o_sqlite.close(move db)
let rows = type_o_sqlite.query(db, "SELECT note FROM notes WHERE owner = ?",
    [.Text { value: actor }])?
```

The API opens an existing database by default. Pass `true` to `open`
to create one explicitly. Run the app’s migrations before serving.
[SQLite prepared-statement parameters](https://sqlite.org/c3ref/bind_blob.html) ·
[SQLite transactions](https://sqlite.org/lang_transaction.html)

### Trace production requests

`type-o serve` writes one JSON record per connection to stderr. Each response
includes `X-Request-Id`, an ID generated by type-o. The record includes the
method, response status, elapsed time, and any matched action and route
pattern. Action failures include an error category and, when available, an
exit code or signal. Dev and preview report failures without routine access
logs.

Request records omit raw URLs, query strings, headers, and form bodies.
The server discards action stderr. It records failure categories instead.
The supplied Caddy configurations omit request URLs and headers from access
logs and keep the response request ID so it can be matched to a type-o log.
[Caddy log filtering](https://caddyserver.com/docs/caddyfile/directives/log)

Set `"trace": true` on a typed action to receive the server ID as
`request_id` in the handler’s JSON input. In a Blood-native declaration,
use `trace: true` on the contract and mark the input field as context.
The ID also reaches persistent workers on each request.

### Declare typed actions and pages

Daymark and the Notebook starter declare their inputs in Blood. Derive
`type_o_forms.Fields` alongside `std.Json`, and place route options in
`action_contract.blood`. The build runs that file’s
`type_o_action.main` metadata entry and validates the generated contract
before publishing the site. The request handler still receives typed
inputs through the existing runtime.

```blood
@derive(std.Json, type_o_forms.Fields)
pub struct Input {
    @type_o_forms.Fields(required, max_bytes: 560, binding: "composer")
    note: str = "",
}
```

The derive uses the Blood field name and type for server validation.
`query` and `path` mark URL inputs. `context` skips server-injected fields
such as `actor` and `live`. Use the field names as written in Blood for
JSON decoding. A stable `binding` key lets `form_binding` provide the form
control name, required flag, and inline error target when a field is renamed.
The scaffold includes the derive and metadata entry.

An existing action can continue to declare the same contract in
`action.json` beside its `package.blood`:

```json
{
  "page": "/notes/",
  "fields": [
    {"name": "search", "query": true, "max_bytes": 320},
    {"name": "note", "max_bytes": 560},
    {"name": "index", "type": "u64"}
  ]
}
```

With a declaration, the action reads a JSON object from stdin. Decode it
into a Blood struct with `@derive(std.Json)` and defaults for optional fields.
The server decodes the form, validates length and type, and returns a
field-specific error for invalid input. Text is the default type. Use
`required: true` for required POST fields. Forms still POST to
`/_actions/<name>`. An optional `page` maps GET and HEAD to the same action.
Only fields with `query: true` can arrive from GET. Keep mutations on POST
by declaring mutation fields without `query: true`. Actions without a
declaration keep receiving the original URL-encoded body.

Use `pages` to mount several routes with one action. A segment such as
`[id]` captures a value declared by a field such as
`{"name":"id","type":"u64","path":true}`. Path fields come from the URL
path. Literal segments take precedence over parameters. A build rejects
overlapping patterns of equal specificity.

Set `"response": "page"` to return a JSON object with `status` and `html`.
Supported statuses are 200, 201, 400, 403, 404, 409, and 422. This allows a
record route to return a real 404 while rendering an app page. The Notebook
starter uses a record route at `/notes/[id]/`.

An action can return status 422 with an `issue` object containing
`field` and `message`. The loader displays that business-rule error at
the same field used for input validation. Include the HTML page for
ordinary form submissions. Daymark uses this for blank titles and invalid
dates without discarding the live form draft.

### Return just the changed HTML

Set `"fragments": true` alongside `"response": "page"` to opt into
partial responses. Enhanced POST requests add a server-controlled
`live: true` to the typed input. In that branch, the action can return
`patches` instead of rendering a whole page:

```json
{
  "patches": [
    {"id":"saved-notes","mode":"prepend","html":"<li>One more note</li>"}
  ],
  "reset": true
}
```

Each patch targets an ID inside the submitting live region. The default
`replace` mode takes one element with the target ID. `prepend` takes one
or more elements and inserts them at the start of the target. The loader
validates all targets before applying any updates. `reset: true` clears
the submitted form after success if its fields have not changed while the
request was pending. Ordinary browser submissions and GET routes still
receive full HTML. You can also return full HTML in the live branch when
an update affects the whole region.

Use `append` to add rows at the end of a list. Notebook prepends newly
saved notes and appends older pages. Daymark replaces just its task panel
when the board revision still matches the search or filter form.

### Live GETs and background refresh

Set `"live_queries": true` with fragments enabled to let a dynamic route
return patches to enhanced GET requests. The typed input receives
`read: true` for GET and HEAD, and `live: true` for enhanced requests.
Declare URL query fields with `query: true`. Keep mutations on POST.

Mark a same-origin link with `data-live-get` to apply its response inside
the current region. It remains an ordinary link if the loader is absent
or the visitor opens it in a different tab. Daymark uses enhanced GET
forms for search and filtering.

To refresh a region, include an anchor marked `data-live-refresh`. Its
URL can carry a cursor so the server returns only newer rows. Set
`data-live-interval` on the region to a polling interval in milliseconds
(at least 5,000). Polling pauses while the page is hidden or the browser
reports it is offline. A live response can return status 204 when there
is nothing to apply.

For immediate invalidation between same-origin tabs, set the same
`data-live-channel` on their regions and put `data-live-notify` on forms
that change shared data. A successful POST sends a change signal, then
the other tabs fetch their own authorized view. Notebook combines this
with polling to pick up changes from other browsers.

### Use authenticated sessions

Set `"authenticated": true` in an action declaration to require a session
verified by an external identity gateway. type-o checks the proxy
credentials and injects the verified user ID as the JSON field `actor`.
Form and query data cannot supply this reserved field. The Notebook starter
uses it to scope both reads and writes per account when protected.

Run protected actions with `type-o serve` behind
[the authenticated Caddy configuration](deploy/Caddyfile.auth). Configure
`TYPE_O_AUTH_UPSTREAM` and `TYPE_O_AUTH_URI` for a gateway that verifies
sessions and returns `Remote-User`. Give Caddy and type-o the same randomly
generated `TYPE_O_AUTH_KEY` of at least 32 characters in their service
environments. Keep the loopback server private. Protected routes return
401 in local preview and when the proxy credentials or user ID are missing.
The identity gateway handles sign-in and session cookies.
[Caddy forward-auth documentation](https://caddyserver.com/docs/caddyfile/directives/forward_auth)

For Authelia, use `/api/authz/forward-auth` as `TYPE_O_AUTH_URI` and
configure its portal and the app under the same cookie domain. The test
below exercises the shipped Caddy config with two actual Authelia
accounts, HTTPS, and per-account Notebook data. It checks login, forged
headers, cross-origin writes, and logout against temporary credentials
and databases. It uses loopback and trusts its temporary CA only in
the test client. [Authelia’s Caddy integration](https://www.authelia.com/integration/proxies/caddy/)

```sh
python3 tools/check-auth.py --caddy /path/to/caddy --authelia /path/to/authelia
```

Build the type-o CLI first. The check also needs Blood, SQLite, and
`curl`. It stops the services and removes its temporary files when done.

Run the tracker scenario with actual Caddy and Authelia sessions. Add
`--chromium` with the Python Playwright package installed to verify sign-in,
live refresh, viewer permissions, and conflicting edits in separate browser
sessions.

```sh
python3 tools/check-auth.py --tracker --chromium /path/to/chromium
```

### Enhance forms in place

The build emits `_islands/loader.js` for sites with Blood actions or
WebAssembly islands. Put `<!-- type-o:live -->` in a `.typo` page or in
HTML returned by a native action. type-o generates the module tag once.
Existing explicit script tags still work on pages that omit the marker.

- Give a container a unique `id` and `data-live-region`. Put
  `data-live-form` on its same-origin GET or POST forms. Each action response must
  include a container with the same ID and attribute. The loader replaces
  that region with server-rendered HTML.
- Add `data-live-search` to a search input inside an enhanced form to submit
  the form after the user pauses typing.
- Add `data-live-drag` to a drag handle inside an enhanced form.
  A target in the same region with `data-live-drop="field"` and
  `data-live-value="value"` submits that form with the named field overridden.
  Provide an equivalent native form control for keyboard and touch users.
- Add a `data-live-error="field-name"` element beside an input, and
  reference its ID with the input's `aria-describedby`. On a typed input
  error the loader fills that element, marks the field invalid, preserves
  the form, and focuses the field. Without a slot, it uses the region's
  status element.
- Add `data-live-status` to a status element for request feedback. A
  focusable `data-live-focus` element receives focus when a control is
  replaced. A named `data-live-preserve` wrapper can keep draft controls
  on unrelated updates. Mark an action validation message with
  `data-live-feedback` to preserve the submitted draft too.

Blood actions still validate and persist changes. Live form updates
require a connection to the server.

A static host can publish the HTML, CSS, and Wasm files. Omit the private
`.type-o-actions/` directory from static deployments. Form submissions require
the Blood server.

### Deploy a site with actions

Build on the deployment platform so native action executables match the
host. Set `site.url` to the public HTTPS origin, build the site, and start
`type-o serve my-site 4321` under your service manager. The process binds
to loopback and uses that configured origin for form submissions. It logs
request methods and paths, omits query strings and bodies, limits form bodies
to 8 KiB, and gives request reads a five-second deadline.

The repository includes [a Caddy configuration](deploy/Caddyfile) for TLS
termination, access logs, upstream timeouts, and an upstream body limit.
Set `TYPE_O_HOST` to your site's hostname. If you choose a different
loopback port, set `TYPE_O_UPSTREAM` to the corresponding address and port. Keep the backend port private.
[Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) ·
[Caddy request limits](https://caddyserver.com/docs/caddyfile/directives/request_body) ·
[Caddy access logs](https://caddyserver.com/docs/caddyfile/directives/log)

For a GitHub Pages project site, use page-relative links and assets, as the
documentation site does. The generated collection and fingerprinted asset
URLs currently assume a site mounted at the origin root.

## Install and version

A source build needs the Blood toolchain:

```sh
blood build --release -o type-o
./type-o --version
```

The v0.3.0 packages target macOS arm64 and Linux x86-64. For a compatible
prebuilt archive, extract it and place the `type-o`
executable in a directory on your `PATH`. Projects with Wasm islands or native
actions also need the Blood compiler at build time. Wasm islands additionally
need `wasm-ld`.

# type-o application platform roadmap

Build a full-stack framework in the Rails category for teams writing Blood,
HTML, and CSS. The framework should cover the path from a new resource to a
deployed application. Use the example apps to verify shared features and catch
regressions.

## Framework priorities

- [x] Generate ordered SQL migration files for SQLite and PostgreSQL.
- [x] Expose read-only migration status, including drafts and differences from
  applied history, with JSON output and a CI check mode.
- [x] Generate paired SQL migrations and roll back the most recent recorded
  reversible migration on either database.
- [x] Generate a resource from field declarations with a Blood model, named
  routes, native forms, validation, and tests.
- [x] Share scoped model queries, cursor pagination, and batched relationships
  across SQLite and PostgreSQL. Use cursor pagination in generated resources.
- [x] Share model validation and transactional writes across both adapters.
  Generated create and edit actions return field errors, check revisions,
  and commit the record and its audit entry together.
- [x] Run Blood request tests through real HTTP routes and disposable SQLite
  and PostgreSQL databases. Generate coverage for validation, revision
  conflicts, and rollback.
- [x] Compile typed Blood application configuration and check migration state
  and database connectivity before starting a release.
- [x] Document and rehearse release checks, HTTP readiness, and recovery for
  SQLite and PostgreSQL.
- [x] Provide durable Blood jobs with transactional enqueue, concurrent claims,
  retries, lease recovery, and request-test helpers on both databases.
- [x] Share project membership policies across SQLite and PostgreSQL. Generate
  viewer and editor resources with scoped pagination and request coverage
  for denied writes.
- [x] Generate private project attachments with bounded multipart uploads,
  authorized downloads, and durable cleanup on both database adapters.
- [x] Derive native resource forms, typed validation, draft recovery, and
  read-only details from editable Blood model fields.
- [x] Derive native selects and read-only labels for scoped model relationships.
  Verify an in-place Category migration and reject choices from another project.
- [x] Share Blood application modules across HTTP actions, background workers,
  and tests so developers author each model, policy, and job payload once.
  - [x] Convert a generated project resource to shared definitions, including
    the attachment cleanup payload.
  - [x] Verify that changing a shared type surfaces compiler errors at callers
    that still use the old contract.
  - [x] Verify the generated resource from a fresh checkout through migrations,
    HTTP request tests, and deployment on SQLite and PostgreSQL.
  - [x] Compare the edit sites for a scalar job payload change with the
    conventional Rails Active Job workflow in the shared modules guide.
  - [ ] Compare the amount of application code in equivalent end-to-end
    Type-O and Rails project resource implementations.
    - [x] Build the Type-O Project Inbox and measure the required Category
      change through its form, migration, and worker.
    - [ ] Build the same project inbox and Category change in Rails.

## Blood-native authoring

- [x] Define Notebook’s routes and typed action fields in Blood. Generate
  the runtime metadata during the build and keep `action.json` and raw
  form handlers compatible.
- [x] Derive validation and the Notebook composer’s form binding from
  the input struct. Verified that a field rename changes the accepted form
  key, rendered control name, and inline error target.
- [x] Migrate Daymark to the Blood-native authoring path. Verified saved
  boards, native forms, inline errors, live search, drag-and-drop, and
  concurrent revision checks.

## Implemented

- [x] Static sites with file-based pages, components, layouts, Markdown
  collections, and asset processing.
- [x] Typed Blood actions and dynamic routes using Blood contracts or
  `action.json`, including
  validated query and path inputs and HTML responses with HTTP status codes.
- [x] One opt-in loader for Wasm button bindings, live GET and POST forms,
  inline errors, HTML patches, drag-and-drop, and background refresh.
- [x] Notebook with SQLite, ordered migrations, record pages, cursor
  pagination, and cross-tab updates. Daymark with search, filters, task
  editing, and workflow stages.
- [x] Protected actions that receive a verified account ID from an external
  identity gateway. Notebook scopes reads and writes to that account.
- [x] CLI scaffolding, dev rebuilds, action tests, migrations, builds, link
  checks, and serving behind a reverse proxy.
- [x] Bounded concurrent connections, opt-in parallel actions, and persistent
  Blood workers. Existing one-shot actions serialize by default.
- [x] Worker crash and timeout recovery, replacement after a dev rebuild,
  and preserved Daymark state under concurrent submissions.

## Production capabilities

- [x] Provide a reusable Blood SQLite API with bound parameters,
  transactions, and persistent connections. Notebook keeps one connection
  per worker. The separate migration runner still uses the SQLite CLI.
- [x] Verify sign-in against a real identity gateway. The Caddy and
  Authelia HTTPS test covers account isolation, spoofed identity headers,
  cross-origin writes, and session revocation.
- [x] Add structured request and action logs with request IDs and failure
  details. Verified concurrent JSON logs, worker correlation, and Caddy
  filtering of private request values.
- [x] Provide a documented SQLite deploy, restart, and rollback path. Verified
  failed builds and migrations, database backup, and restore with Notebook.

## Expand browser capabilities

- [x] Add script-free Notebook search with a typed GET query, per-account
  matching, and native cursor pagination.

- [x] Define reusable Blood Wasm bindings for text input, form events, and keyed lists.
- [x] Demonstrate a text-driven interaction in the local issue editor using
  Blood Wasm and the shared loader.
- [ ] Keep static pages script-free and retain native form fallbacks where
  they fit the interaction.
- [ ] Test keyboard navigation, focus recovery, and touch alternatives as
  part of each new interactive feature.

## Prove it on a team app

- [x] Build the SQLite team issue tracker using the public type-o APIs.
- [x] Add a Blood SQLite model derive for typed inserts, lookups, and updates.
  The tracker uses it for issues and keeps project scopes and revision checks.
- [x] Share model metadata across SQLite and PostgreSQL and scaffold a
  PostgreSQL tracker with its own migrations.
- [x] Run DuckDB activity reports from either tracker database.
- [x] Integrate gateway identities, project roles, search, issue activity, and
  live project lists.
- [x] Verify per-account access and conflicting edits in separate Chromium
  sessions through Caddy and Authelia. Checked viewer permissions, live
  project refresh, and attribution of the winning edit.
- [x] Redirect successful native tracker writes to the issue URL with 303.
  Validation errors and stale edits keep their error statuses.
- [x] Preserve tracker drafts after conflicting edits and show the latest
  saved values. Return inline feedback for blank titles and invalid status.
- [x] Page project issues with a cursor. Keep the search and cursor on
  automatic refresh and enforce project membership on every page.
- [ ] Put the tracker on a shared host using the public release workflow.
  The first release and restart were exercised on loopback.

## Make adoption easy

- [x] Expose the compiled route inventory with a CLI command and JSON output.
- [x] Resolve named route links at build time and generate URLs from typed
  path fields in Blood actions.

- [ ] Publish reusable components and maintained app starters.
- [ ] Add editor support for templates and typed action declarations.
- [ ] Document incremental migration from an existing site, one route at a
  time, and publish a release with the new authoring workflow.

## Resume notes

- Review `git status` before packaging or publishing changes.
- `forms.blood` handles action declarations and typed inputs. The Notebook
  scaffold in `app_starter.blood` includes the Blood derive and metadata entry.
  `actions.blood`, `action_runtime.blood`, and `preview.blood` handle
  dispatch, worker lifetimes, and HTTP connections.
- `islands.blood` contains the shared loader. Daymark lives in
  `src/actions/todo/` and `public/todo.css`. The Notebook starter is defined
  in `app_starter.blood` and the team tracker in `tracker_starter.blood`.
- Database regression coverage lives in `tools/check-databases.py`. Both
  tracker backends passed the permission and edit scenarios. The PostgreSQL
  runner rolled back a failed migration, and DuckDB reports passed the
  Parquet round-trip for both databases.
- Migration generation, history checks, rollback, and resource scaffolding
  have been exercised against disposable SQLite and PostgreSQL databases.
- The gateway and separate-browser-session checks live in
  `tools/check-auth.py --tracker --chromium /path/to/chromium`.
  The staging services were stopped after verification.
- After code changes, run `blood check`, `blood test`, and `./type-o test`.
  After public docs changes, run `./tools/build-docs.sh`. Benchmarking is
  deferred while the authoring and production gaps are addressed.

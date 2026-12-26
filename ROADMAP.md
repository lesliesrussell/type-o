# type-o application platform roadmap

Make type-o the shortest path from a typed Blood function to a deployed,
interactive application. App authors write Blood, HTML, and CSS. Pages that
need browser behavior opt into one framework-provided loader.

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

## Shipped in the working tree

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

## Where to pick up

Production workflow milestones verified. Continue with Blood-authored browser features.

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
- [ ] Demonstrate a text-driven interaction that runs locally in the browser
  using Blood Wasm and the shared loader.
- [ ] Keep static pages script-free and retain native form fallbacks where
  they fit the interaction.
- [ ] Test keyboard navigation, focus recovery, and touch alternatives as
  part of each new interactive feature.

## Prove it on a team app

- [ ] Build an issue tracker using the public type-o APIs.
- [ ] Ship accounts, project permissions, search, an activity history, and
  live updates in that app.
- [ ] Verify per-account access and conflicting edits through the normal
  browser and HTTP workflows.
- [ ] Deploy the issue tracker using the same instructions available to a
  new type-o user.

## Make adoption easy

- [ ] Publish reusable components and maintained app starters.
- [ ] Add editor support for templates and typed action declarations.
- [ ] Document incremental migration from an existing site, one route at a
  time, and publish a release with the new authoring workflow.

## Resume notes

- Current implementation lives in the working tree. Review `git status`
  before packaging or publishing changes.
- `forms.blood` handles action declarations and typed inputs. The Notebook
  scaffold in `app_starter.blood` includes the Blood derive and metadata entry.
  `actions.blood`, `action_runtime.blood`, and `preview.blood` handle
  dispatch, worker lifetimes, and HTTP connections.
- `islands.blood` contains the shared loader. Daymark lives in
  `src/actions/todo/` and `public/todo.css`. The Notebook starter is defined
  in `app_starter.blood`.
- Last runtime verification passed all 20 framework tests and the loopback
  tests for concurrency, worker recovery, and app compatibility. The test
  servers were stopped.
- After code changes, run `blood check`, `blood test`, and `./type-o test`.
  After public docs changes, run `./tools/build-docs.sh`. Benchmarking is
  deferred while the authoring and production gaps are addressed.

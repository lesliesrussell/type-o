# type-o

A Blood-first web framework with a static site generator written in Blood.
The project takes inspiration from Astro's static pages and interactive islands.
JavaScript is prohibited in project code, tooling, and generated sites, including
browser loaders and generated glue.
The build compiles Blood island packages to WebAssembly alongside the static site.

## Project documentation

The documentation site is built with type-o. Edit the [site sources](website/)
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
`src/`, `public/`, `assets.json`, and `site.url` for changes, so reloading the page after an edit serves
the updated build. Failed rebuilds are reported in the terminal and the server
continues serving the last successful build. Keep templates and assets inside
those directories for changes to be picked up on reload.

## WebAssembly packages

Place a Blood package with an `entry` in `src/islands/<name>/` and expose its
interface with Blood's `@export` attribute. The build targets
`wasm32-unknown-unknown` and writes `dist/_islands/<name>.wasm`. The included
counter demonstrates a freestanding module with an exported update function.

Blood needs `wasm-ld` for these packages. Put it on `PATH` or set
`BLOOD_WASM_LD` to the linker's absolute path. Sites without island packages
can build with the native Blood toolchain alone.

The generated site ships with zero JavaScript. The Wasm modules are ready to
instantiate in a host. A browser host would need to supply DOM and event
bindings before these modules could drive page interactions.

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

Store image variants in `public/images/`. Both starters include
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

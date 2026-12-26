This is a Blood package (`package.blood` + `.blood` files).
Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for all topics.
Run `blood check` and `blood test` after edits (both auto-sync disk).

## Language requirement

App authors must be able to build and use type-o features without writing
JavaScript. Framework-generated JavaScript is allowed in generated sites.
The framework browser runtime can instantiate Blood WebAssembly islands,
handle events, and enhance native HTML forms. Write application logic and
the framework's server and build logic in Blood. Keep tooling and tests
JavaScript-free, and retain native HTML fallbacks where they fit.

## Project documentation

Edit the public documentation in `website/src/` and `website/public/`.
Run `./tools/build-docs.sh` to build it with type-o, check local links, and
refresh the generated GitHub Pages files under `docs/`. Keep links and assets
relative so the Pages site works under a repository path.

Use [blood-lang.org](https://blood-lang.org/) as the visual reference for
GitHub Pages. Keep the near-black ground, Blood red accents, condensed
wordmark, monospace text, and flat documentation sections in the shared
`website/public/manual.css` and `website/src/layouts/Docs.typo`. Use those
same styles for new pages. When changing the shared design, compare the
homepage and a documentation page against the Blood site at desktop and
mobile widths.

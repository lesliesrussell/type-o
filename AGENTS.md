This is a Blood package (`package.blood` + `.blood` files).
Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for all topics.
Run `blood check` and `blood test` after edits (both auto-sync disk).

## Language requirement

The framework-provided browser loader is the only JavaScript permitted in
type-o and its generated sites. Pages explicitly opt in to the loader to
instantiate Blood WebAssembly islands or enhance native Blood forms. The loader
handles browser events, form transport, and DOM updates. Write application
logic and the framework’s server and build logic in Blood. Tooling, tests,
and pages that omit the loader must remain JavaScript-free.

## Project documentation

Edit the public documentation in `website/src/` and `website/public/`.
Run `./tools/build-docs.sh` to build it with type-o, check local links, and
refresh the generated GitHub Pages files under `docs/`. Keep links and assets
relative so the Pages site works under a repository path.

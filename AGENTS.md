This is a Blood package (`package.blood` + `.blood` files).
Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for all topics.
Run `blood check` and `blood test` after edits (both auto-sync disk).

## Language requirement

JavaScript is prohibited in type-o. Do not add handwritten, generated, inlined,
bundled, or third-party JavaScript to the project or its generated sites. This
also applies to tooling, tests, and browser loaders. Write application and
framework logic in Blood. Compile client modules to WebAssembly and keep
browser features within the zero-JavaScript requirement.

## Project documentation

Edit the public documentation in `website/src/` and `website/public/`.
Run `./tools/build-docs.sh` to build it with type-o, check local links, and
refresh the generated GitHub Pages files under `docs/`. Keep links and assets
relative so the Pages site works under a repository path.

#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
blood build --release -o type-o
./type-o build website
./type-o check website
# Keep every published HTML page on the shared documentation theme.
find website/dist -type f -name '*.html' -exec sh -ec '
    for page do
        if ! grep -Eq "<link rel=\"stylesheet\" href=\"(\\./|\\.\\./)+manual\\.css\">" "$page" ||
           [ "$(grep -Eo "<link[^>]*rel=\"stylesheet\"" "$page" | wc -l)" -ne 1 ] ||
           grep -Eq "<style([ >])|<[a-zA-Z][^>]*[[:space:]]style=\"" "$page"; then
            printf "%s\n" "$page must use only the shared manual.css theme." >&2
            exit 1
        fi
    done
' sh {} +
if [ -d docs ] && [ ! -f docs/.nojekyll ]; then
    printf '%s\n' 'Refusing to replace docs/: the generated Pages marker is missing.' >&2
    exit 1
fi
mkdir -p docs
rsync -a --delete --exclude '/.type-o' website/dist/ docs/

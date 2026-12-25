#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
blood build --release -o type-o
./type-o build website
./type-o check website
if [ -d docs ] && [ ! -f docs/.nojekyll ]; then
    printf '%s\n' 'Refusing to replace docs/: the generated Pages marker is missing.' >&2
    exit 1
fi
mkdir -p docs
rsync -a --delete --exclude '/.type-o' website/dist/ docs/

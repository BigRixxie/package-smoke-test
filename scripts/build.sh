#!/bin/sh
# Builds the wheel, the source archive and their checksums. Two builds of one commit are
# identical: hatchling takes all times from SOURCE_DATE_EPOCH.
# Usage: scripts/build.sh DIRECTORY
set -eu
cd "$(dirname "$0")/.."
SOURCE_DATE_EPOCH=$(git log -1 --format=%ct)
export SOURCE_DATE_EPOCH
venv=$(mktemp -d)
trap 'rm -rf "$venv"' EXIT
python3 -m venv "$venv"
"$venv/bin/pip" install --quiet build==1.3.0 hatchling==1.27.0
"$venv/bin/python" -m build --quiet --no-isolation --outdir "$1"
cd "$1"
sha256sum -- *.whl *.tar.gz > SHA256SUMS
cat SHA256SUMS

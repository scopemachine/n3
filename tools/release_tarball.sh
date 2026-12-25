#!/usr/bin/env bash
# The release's source tarball, n3-runtime-<version>.tar.gz, unpacking into one folder of that name: the C runtime
# with its tests, the spec with its golden vectors, and what their licences ask to travel with them. Tracked files only.
#
#   tools/release_tarball.sh <version> <out folder>
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "usage: $0 <version> <out folder>" >&2
    exit 2
fi

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly NAME="n3-runtime-$1"
readonly OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
# NOTICE credits the data in spec/vectors and points to fixtures/README.md for it.
readonly CONTENTS=(LICENSE NOTICE fixtures/README.md spec
    runtime/Makefile runtime/n3_flags.cmake runtime/n3 runtime/n3_plugins runtime/n3_reward runtime/ports
    runtime/tests)

git -C "${ROOT}" ls-files -z -- "${CONTENTS[@]}" \
    | tar -C "${ROOT}" --null --files-from=- --owner=0 --group=0 --transform="s,^,${NAME}/," -czf "${OUT}/${NAME}.tar.gz"

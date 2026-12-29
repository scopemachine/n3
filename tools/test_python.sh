#!/usr/bin/env bash
# The Python tests, N3_JOBS files at a time (4 when not set), each file in a pytest of its own and its lines together.
# Needs the tests' Python, and gcc and make for the library they load (tools/run.sh). Exits non-zero when any file fails;
# the others run regardless.
#
#   tools/test_python.sh [pytest option ...]
set -euo pipefail

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Built once here: the files would each find it missing, and build it over one another.
[[ -n "${N3_LIB_DIR:-}" ]] || make -s -C "${ROOT}/runtime" lib

one_file() { # file option...
    local file="$1" said status=0
    shift
    said="$(python -m pytest -q -p no:cacheprovider "$@" "${file}" 2>&1)" || status=$?
    printf '== %s\n%s\n' "${file##*/}" "${said}"
    return "${status}"
}
export -f one_file

# The largest files first, so that a long one is not left to run alone at the end.
find "${ROOT}/python/tests" -maxdepth 1 -name 'test_*.py' -size +0 -printf '%s %p\0' | sort -znr | cut -zd' ' -f2- |
    xargs -0 -P "${N3_JOBS:-4}" -I{} bash -c 'one_file "$@"' _ {} "$@"

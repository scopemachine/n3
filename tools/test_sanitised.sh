#!/usr/bin/env bash
# The Python tests against the C runtime built with the sanitisers. The C tests own their memory, so only this run
# watches what the binding allocates and C writes or reads. Needs gcc and the tests' Python (tools/run.sh).
#
#   tools/test_sanitised.sh                    every file, several at a time (tools/test_python.sh)
#   tools/test_sanitised.sh FILE [option ...]  one pytest, of what is named
set -euo pipefail

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

make -s -C "${ROOT}/runtime" lib-sanitised
export N3_LIB_DIR="${ROOT}/out/c-build/lib-sanitised"
# PYTHONMALLOC=malloc puts cffi's memory where AddressSanitizer sees it. Leaks are off: CPython keeps its own.
# --capture=sys leaves the C stderr alone: a sanitiser aborts the process, and captured output dies with it.
run=("${ROOT}/tools/test_python.sh" --capture=sys)
(( $# == 0 )) || run=(python -m pytest -q -p no:cacheprovider --capture=sys "$@")
LD_PRELOAD="$("${CC:-gcc}" -print-file-name=libasan.so)" PYTHONMALLOC=malloc ASAN_OPTIONS=detect_leaks=0 "${run[@]}"

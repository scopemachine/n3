#!/usr/bin/env bash
# The Python tests against the C runtime built with the sanitisers. The C tests own their memory, so only this run
# watches what the binding allocates and C writes or reads. Needs gcc and the tests' Python (tools/run.sh).
set -euo pipefail

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

make -s -C "${ROOT}/runtime" lib-sanitised
# PYTHONMALLOC=malloc puts cffi's memory where AddressSanitizer sees it. Leaks are off: CPython keeps its own.
# --capture=sys leaves the C stderr alone: a sanitiser aborts the process, and captured output dies with it.
LD_PRELOAD="$("${CC:-gcc}" -print-file-name=libasan.so)" PYTHONMALLOC=malloc ASAN_OPTIONS=detect_leaks=0 \
    N3_LIB_DIR="${ROOT}/out/c-build/lib-sanitised" python -m pytest -q -p no:cacheprovider --capture=sys "${ROOT}/python/tests" "$@"

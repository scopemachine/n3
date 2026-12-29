#!/usr/bin/env bash
# n³ in WebAssembly against n³ here: four projects' pages, each on the life its build played (web/check.mjs), and the device
# loop's golden vectors. Two steps, since the podman image has the Python and this machine clang, wasm-ld and node:
#
#   tools/run.sh web_build tools/web.sh build
#   tools/web.sh check
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# One without C of its own, whose page runs the vectors; an intake in C; an output that acts, with a critic in C; one
# that decides, with a reward.
declare -rA PROJECTS=([starter]=python/n3e/starter [pads]=python/tests/outside/project [driver]=python/tests/outside/driver
    [outcome]=out/web/outcome-project)

case "${1:-}" in
build)
    mkdir -p out/web/outcome-project                                       # the vectors' project, on the starter's recording
    sed 's/^kind = "photoresistor"/&\nrecording = "recording.txt"/' tools/vector_projects/outcome.toml > out/web/outcome-project/n3.toml
    cp python/n3e/starter/recording.txt out/web/outcome-project/
    for name in "${!PROJECTS[@]}"; do
        python -m n3e build "${PROJECTS[${name}]}/n3.toml" --firmware "out/web/${name}" --web
    done
    python tools/web_vectors.py
    ;;
check)
    failed=0
    for name in "${!PROJECTS[@]}"; do
        for script in "out/web/${name}"/*/web/compile.sh; do
            CFLAGS="-Wall -Werror" sh "${script}" && node "$(dirname "${script}")/check.mjs" || failed=1
        done
    done
    node tools/web_vectors.mjs out/web/starter/board/page || failed=1
    exit "${failed}"
    ;;
*)
    echo "usage: $0 build | check" >&2
    exit 2
    ;;
esac

#!/usr/bin/env bash
# Every check AGENTS.md lists ("How they are checked"), each to its own log, then one line per check.
#
#   tools/check.sh               all of them
#   tools/check.sh quick         without the long fuzz and the micro:bit build
#   tools/check.sh PART ...      only those of the parts named: c, python or rust (CI runs one on each machine)
#
# Within a check, N3_JOBS tests run at a time (4 when not set, the threads tools/run.sh gives).
# The C and Python checks run in the podman image (tools/run.sh), the Rust ones and the page's on the host, as AGENTS.md says.
# N3_NO_PODMAN=1 runs the C and Python checks directly (CI: a runner with the toolchain installed; same logs).
# Exits 1 when any check fails; every check runs regardless, so one failure does not hide another.
set -uo pipefail

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly LOGS="${ROOT}/out/logs"
readonly JOBS="${N3_JOBS:-4}"
readonly PARTS=(c python rust)
long=yes
if [[ "${1:-}" == quick ]]; then long=no; shift; fi
readonly long
chosen=("$@")
(( $# )) || chosen=("${PARTS[@]}")
for part in "${chosen[@]}"; do
    if [[ " ${PARTS[*]} " != *" ${part} "* ]]; then
        echo "usage: $0 [quick] [${PARTS[*]}]" >&2
        exit 2
    fi
done
mkdir -p "${LOGS}"

results=()
failed=0

record() { # name status seconds
    local mark=PASS
    if [[ "$2" -ne 0 ]]; then mark=FAIL; failed=1; fi
    results+=("$(printf '%-4s %-14s %5ss  out/logs/check_%s.log' "${mark}" "$1" "$3" "$1")")
}

in_image() { # name command...
    local name="$1" start status
    shift
    start=$(date +%s)
    if [[ -n "${N3_NO_PODMAN:-}" ]]; then
        (cd "${ROOT}" && PYTHONPATH="${ROOT}/python${PYTHONPATH:+:${PYTHONPATH}}" PYTHONDONTWRITEBYTECODE=1 "$@") \
            > "${LOGS}/check_${name}.log" 2>&1
    else
        "${ROOT}/tools/run.sh" "check_${name}" "$@" > /dev/null 2>&1
    fi
    status=$?
    record "${name}" "${status}" $(( $(date +%s) - start ))
}

on_host() { # name folder command...
    local name="$1" folder="$2" start status
    shift 2
    start=$(date +%s)
    (cd "${ROOT}/${folder}" && "$@") > "${LOGS}/check_${name}.log" 2>&1
    status=$?
    record "${name}" "${status}" $(( $(date +%s) - start ))
}

part_c() {
    in_image c_tests make -C runtime -j"${JOBS}" -O test
    in_image c_analyze make -C runtime analyze
    if [[ "${long}" == yes ]]; then
        in_image c_fuzz make -C runtime -j"${JOBS}" -O fuzz FUZZ_SEEDS="${FUZZ_SEEDS:-1 7}"
    fi
}

part_python() {
    in_image python env N3_JOBS="${JOBS}" tools/test_python.sh
    in_image python_san env N3_JOBS="${JOBS}" tools/test_sanitised.sh
    in_image vectors python -m n3e check
}

part_rust() { # and the page's, which clang compiles too
    on_host rust_test rust cargo test
    in_image built python -m n3e build python/tests/outside/project/n3.toml --firmware out/built
    on_host rust_built rust env N3_BUILT="${ROOT}/out/built/board" CARGO_TARGET_DIR="${ROOT}/out/rust-built" \
        cargo test -p n3e --test built
    in_image web_build tools/web.sh build
    on_host web . tools/web.sh check
    on_host rust_clippy rust cargo clippy --all-targets -- -D warnings
    on_host rust_fmt rust cargo fmt --check
    on_host rust_package rust env CARGO_TARGET_DIR="${ROOT}/out/rust-package" \
        cargo package --allow-dirty -p n3e
    if [[ "${long}" == yes ]]; then
        on_host microbit rust/apps/microbit cargo build --release
    fi
}

for part in "${chosen[@]}"; do
    "part_${part}"
done

printf '%s\n' "${results[@]}"
exit "${failed}"

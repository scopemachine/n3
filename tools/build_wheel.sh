#!/usr/bin/env bash
# The wheel of a release, for this machine's processor: any Linux with glibc 2.17 (2014) or newer, on any Python 3 the
# package takes. The tag is a promise, so the library inside is held to it: libc alone, and no symbol newer than that.
#
#   tools/build_wheel.sh DIR
#
# Needs setuptools>=77, gcc, make and objdump.
set -euo pipefail

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly DIR="${1:?usage: tools/build_wheel.sh DIR}"
readonly GLIBC="2.17"
readonly PLATFORM="manylinux_${GLIBC/./_}_$(uname -m)"
readonly TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}" "${ROOT}/build" "${ROOT}/python/n3_engine.egg-info"' EXIT

refuse() {
    echo "build_wheel: $*" >&2
    exit 1
}

mkdir -p "${DIR}"
python3 -m pip wheel --quiet --no-build-isolation --no-deps --wheel-dir "${TMP}/dist" \
    --config-settings="--build-option=--plat-name=${PLATFORM}" "${ROOT}"
wheel="$(ls "${TMP}"/dist/*.whl)"
[[ "${wheel}" == *"-py3-none-${PLATFORM}.whl" ]] || refuse "$(basename "${wheel}") is not tagged py3-none-${PLATFORM}"

python3 -m zipfile -e "${wheel}" "${TMP}/wheel"
library="${TMP}/wheel/n3/_lib/libn3.so"
needs="$(objdump -p "${library}" | awk '$1 == "NEEDED" {print $2}')"
[[ "${needs}" == "libc.so.6" ]] || refuse "libn3.so needs more than libc:" ${needs}
newest="$(objdump -T "${library}" | grep -o 'GLIBC_[0-9.]*' | sort -Vu | tail -n1)"
[[ "$(printf '%s\n' "GLIBC_${GLIBC}" "${newest}" | sort -V | tail -n1)" == "GLIBC_${GLIBC}" ]] ||
    refuse "libn3.so needs ${newest}, newer than the glibc ${GLIBC} its tag promises"

mv "${wheel}" "${DIR}/"
echo "build_wheel: $(basename "${wheel}"), needs ${newest} at most"

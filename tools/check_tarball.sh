#!/usr/bin/env bash
# The source tarball's acceptance: build it (tools/release_tarball.sh), unpack it into an empty folder and, from there
# alone, find one top folder and the licence files, and run `make -C runtime test lib`. In localhost/n3-env when
# podman has it, otherwise with the caller's gcc and make (CI).
#
#   tools/check_tarball.sh
set -euo pipefail

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly NAME="n3-runtime-check"
readonly TMP="$(mktemp -d)"
readonly UNPACKED="${TMP}/unpacked"
trap 'rm -rf "${TMP}" || true' EXIT

refuse() {
    echo "check_tarball: $*" >&2
    exit 1
}

"${ROOT}/tools/release_tarball.sh" check "${TMP}"
mkdir "${UNPACKED}"
tar -xzf "${TMP}/${NAME}.tar.gz" -C "${UNPACKED}"

[[ "$(ls -A "${UNPACKED}")" == "${NAME}" ]] || refuse "it does not unpack into one folder, ${NAME}/:" $(ls -A "${UNPACKED}")
for file in LICENSE NOTICE fixtures/README.md; do
    [[ -f "${UNPACKED}/${NAME}/${file}" ]] || refuse "${file} is missing"
done

if command -v podman >/dev/null && podman image exists localhost/n3-env:latest; then
    podman run --rm --network=none --userns=keep-id -v "${UNPACKED}/${NAME}:/unpacked" -w /unpacked \
        localhost/n3-env make -s -j"${N3_JOBS:-4}" -O -C runtime test lib
else
    make -s -j"${N3_JOBS:-4}" -O -C "${UNPACKED}/${NAME}/runtime" test lib
fi
echo "check_tarball: passed"

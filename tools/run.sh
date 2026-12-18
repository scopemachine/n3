#!/usr/bin/env bash
# Run a command for n3 inside the isolated podman image and keep its log.
#
#   tools/run.sh <log_name> <command...>
#   e.g. tools/run.sh tests python -m pytest -q -p no:cacheprovider python/tests
#
# Mounts (container view):
#   /work/n3        <- this repository             (read-only)
#   /work/n3/out    <- out/                        (read-write: logs, generated files)
#   /work/evidence  <- $N3_EVIDENCE, if set         (read-only; trained cores and task data for make_fixtures.py)
# No network. N3_EVIDENCE names the evidence folder; N3_IMAGE the image; N3_CPUS, N3_CPUSET and N3_MEM the
# threads, the CPUs pinned and the memory.
set -euo pipefail

if [[ $# -lt 2 ]]; then
    echo "usage: $0 <log_name> <command...>" >&2
    exit 2
fi

readonly ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly EVIDENCE="${N3_EVIDENCE:-}"
readonly IMAGE="${N3_IMAGE:-localhost/n3-env:latest}"
readonly LOG_FILE="${ROOT}/out/logs/$1.log"
shift
mkdir -p "${ROOT}/out/logs"

power_state() {
    local profile ac
    profile="$(cat /sys/firmware/acpi/platform_profile 2>/dev/null || echo unknown)"
    ac="$(cat /sys/class/power_supply/ADP*/online 2>/dev/null | head -n1)"
    echo "profile=${profile} charger=$([[ "${ac}" == 1 ]] && echo on || echo "${ac:-unknown}")"
}

readonly THREADS="${N3_CPUS:-4}"
{
    echo "# $(date -Iseconds)  cmd: $*"
    echo "# image: $(podman image inspect --format '{{.Id}}' "${IMAGE}" | cut -c1-12)"
    echo "# power: $(power_state)  cpus=${THREADS} cpuset=${N3_CPUSET:-any} mem=${N3_MEM:-5g}"
} | tee "${LOG_FILE}"

pin=()
[[ -n "${N3_CPUSET:-}" ]] && pin=(taskset -c "${N3_CPUSET}")
evidence=()
[[ -n "${EVIDENCE}" && -d "${EVIDENCE}" ]] && evidence=(-v "$(cd "${EVIDENCE}" && pwd):/work/evidence:ro")

start=$(date +%s)
# --init: the command is not the container's process 1, which cannot end itself by a signal: a stopped run would
# leave the container spinning.
set +e
"${pin[@]}" podman run --rm --init --network=none --userns=keep-id \
    --cpus="${THREADS}" --memory="${N3_MEM:-5g}" \
    -e OMP_NUM_THREADS="${THREADS}" -e OPENBLAS_NUM_THREADS="${THREADS}" \
    -e PYTHONPATH=/work/n3/python -e PYTHONDONTWRITEBYTECODE=1 \
    -v "${ROOT}:/work/n3:ro" -v "${ROOT}/out:/work/n3/out" "${evidence[@]}" \
    -w /work/n3 "${IMAGE}" "$@" 2>&1 | tee -a "${LOG_FILE}"
status=${PIPESTATUS[0]}
set -e
echo "# exit=${status}  elapsed=$(( $(date +%s) - start ))s" | tee -a "${LOG_FILE}"
exit "${status}"

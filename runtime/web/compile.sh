#!/bin/sh
# n³, and the C of the project's own that a device runs, compiled for a page: the folder that `n3 build --web` wrote -> its
# page/<device>.wasm. Needs clang and wasm-ld (Debian and Ubuntu: clang, lld).
#
#   sh out/<device>/web/compile.sh
set -eu

folder="$(cd "$(dirname "$0")/.." && pwd)"
for tool in clang wasm-ld; do
    command -v "${tool}" > /dev/null || { echo "compile.sh: ${tool} is not here (Debian and Ubuntu: clang, lld)" >&2; exit 1; }
done
bundle="$(ls "${folder}"/page/*.n3b)"

# What n3.js calls of n3.h, and n3_cores, which it opens the bundle with.
set --
for call in needs open press reset forget target side act_index did reward_index reward taught reference reference_input \
    feedback missed will_read hear snapshot load seen_node seen_output seen_word watch_word done would seen_output_said \
    seen_reward watch_reward; do
    set -- "$@" "-Wl,--export=n3_device_${call}"
done

# As runtime/Makefile compiles it, for WebAssembly: -fno-strict-aliasing is n³'s own (n3_flags.cmake).
clang --target=wasm32 -std=c11 -O2 -fno-strict-aliasing -ffreestanding -mbulk-memory -nostdlib ${CFLAGS:-} \
    -I"${folder}/web/libc" -I"${folder}/n3/include" -I"${folder}/n3/src" \
    -Wl,--no-entry -Wl,-z,stack-size=65536 -Wl,--strip-all -Wl,--export=n3_cores "$@" \
    -o "${bundle%.n3b}.wasm" \
    "${folder}"/web/*.c "${folder}"/n3/src/*.c "${folder}"/n3/cores/*.c $(ls "${folder}"/n3/cores/*/*.c 2> /dev/null || true)
echo "${bundle%.n3b}.wasm: $(wc -c < "${bundle%.n3b}.wasm") bytes"

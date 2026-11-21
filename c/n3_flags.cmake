# The host build's flags (c/Makefile), so every CMake build compiles n3 under the same rules.
set(N3_C ${CMAKE_CURRENT_LIST_DIR})                 # c/: the runtime (n3/), its tests (tests/), the apps (apps/)
set(N3_RUNTIME ${N3_C}/n3)
set(N3_WARNINGS -std=c99 -Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wcast-qual -Werror)
# The tests include libc headers, and ESP-IDF's stdio.h uses #include_next, which -Wpedantic rejects. The runtime
# includes no libc header that does, so it keeps the full set.
set(N3_TEST_WARNINGS ${N3_WARNINGS})
list(REMOVE_ITEM N3_TEST_WARNINGS -Wpedantic)
# An OS's port includes the OS's headers, written in GNU C (FreeRTOS's asm): n3's warnings in the build's own dialect.
set(N3_PORT_WARNINGS ${N3_TEST_WARNINGS})
list(REMOVE_ITEM N3_PORT_WARNINGS -std=c99)

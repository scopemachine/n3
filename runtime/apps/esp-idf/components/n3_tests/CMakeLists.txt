# The host tests (runtime/tests), unchanged: each one's main() is renamed test_<name>_main. Their buffers do not fit in
# internal RAM: linker.lf places the static ones in PSRAM, and the large ones come from the heap there (tests/check.h).
include(${CMAKE_CURRENT_LIST_DIR}/../../../../n3_flags.cmake)
set(n3_tests front liveness view ops resolver acting robust slice port health device handoff device_reward outcome)
set(test_sources "")
foreach(name ${n3_tests})
    list(APPEND test_sources ${N3_C}/tests/test_${name}.c)
endforeach()
idf_component_register(SRCS ${test_sources} PRIV_REQUIRES n3 n3_port pthread LDFRAGMENTS linker.lf)
foreach(name ${n3_tests})
    set_source_files_properties(${N3_C}/tests/test_${name}.c PROPERTIES COMPILE_DEFINITIONS main=test_${name}_main)
endforeach()
target_include_directories(${COMPONENT_LIB} PRIVATE ${N3_C}/tests ${N3_RUNTIME}/src)
target_compile_options(${COMPONENT_LIB} PRIVATE ${N3_TEST_WARNINGS})

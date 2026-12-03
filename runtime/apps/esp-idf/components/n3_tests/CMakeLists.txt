# The host tests (runtime/tests), unchanged: each one's main() is renamed test_<name>_main. Their vector buffers (about
# 400 KB for test_node) do not fit in internal RAM, so linker.lf places this component's static buffers in PSRAM.
include(${CMAKE_CURRENT_LIST_DIR}/../../../../n3_flags.cmake)
set(n3_tests front liveness node plugins resolver robust slice port health device)
set(test_sources "")
foreach(name ${n3_tests})
    list(APPEND test_sources ${N3_C}/tests/test_${name}.c)
endforeach()
idf_component_register(SRCS ${test_sources} PRIV_REQUIRES n3 n3_plugins n3_port LDFRAGMENTS linker.lf)
foreach(name ${n3_tests})
    set_source_files_properties(${N3_C}/tests/test_${name}.c PROPERTIES COMPILE_DEFINITIONS main=test_${name}_main)
endforeach()
target_include_directories(${COMPONENT_LIB} PRIVATE ${N3_C}/tests ${N3_RUNTIME}/src)
target_compile_options(${COMPONENT_LIB} PRIVATE ${N3_TEST_WARNINGS})

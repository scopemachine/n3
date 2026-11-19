# The n3 runtime, unchanged (c/src). It has no static RAM: its states live wherever the caller puts them.
include(${CMAKE_CURRENT_LIST_DIR}/../../n3_flags.cmake)
file(GLOB n3_sources ${N3_C}/src/*.c)
idf_component_register(SRCS ${n3_sources} INCLUDE_DIRS ${N3_C}/include PRIV_INCLUDE_DIRS ${N3_C}/src)
target_compile_options(${COMPONENT_LIB} PRIVATE ${N3_WARNINGS})

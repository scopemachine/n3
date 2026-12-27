# n³'s C runtime as one portable library, for any target and any CMake build:
#   ESP-IDF, any ESP chip:  a component named after this folder, n3 (EXTRA_COMPONENT_DIRS <n3>/runtime/n3, or a path
#                           dependency in idf_component.yml); the chip comes from idf.py set-target
#   any other CMake build:  add_subdirectory(<n3>/runtime/n3), then link the static library n3; or build this folder alone
# A device's block (deployment.md, "A device's block"): -DN3_PROJECT=<absolute path of the project's n3.toml>
# -DN3_DEVICE=<the device's name> define N3_DEVICE_BYTES for every target that links n3, for the firmware's static
# N3_DEVICE_BLOCK; with neither set nothing is defined. The folder `n3 build` writes for a device holds this one, laid out
# as here, and knows its device: point the firmware's build at that folder and set neither.
# Zephyr comes here too when it is needed (decision 18). The runtime has no static RAM and no platform code: its
# states live wherever the caller puts them, and the platform's part is the port layer's.
if(NOT ESP_PLATFORM AND CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    cmake_minimum_required(VERSION 3.22)
    project(n3 VERSION 0.4.0 LANGUAGES C)
endif()
include(${CMAKE_CURRENT_LIST_DIR}/../n3_flags.cmake)
file(GLOB n3_sources ${N3_RUNTIME}/src/*.c ${N3_RUNTIME}/cores/*.c ${N3_RUNTIME}/cores/*/*.c)
if(NOT CMAKE_SCRIPT_MODE_FILE)      # it names each core: when it changes, look for them again
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${N3_RUNTIME}/cores/cores.c)
endif()
n3_device_bytes()
if(ESP_PLATFORM)
    idf_component_register(SRCS ${n3_sources} INCLUDE_DIRS include PRIV_INCLUDE_DIRS src)
    set(n3_target ${COMPONENT_LIB})
else()
    add_library(n3 STATIC ${n3_sources})
    target_include_directories(n3 PUBLIC ${N3_RUNTIME}/include PRIVATE ${N3_RUNTIME}/src)
    set(n3_target n3)
endif()
target_compile_options(${n3_target} PRIVATE ${N3_WARNINGS})
if(DEFINED N3_DEVICE_BYTES)
    target_compile_definitions(${n3_target} PUBLIC N3_DEVICE_BYTES=${N3_DEVICE_BYTES})
endif()

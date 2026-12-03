# The port layer's shared logic (n3_port.h): portable like the runtime, an ESP-IDF component named after this folder
# (n3_port) or a static library for any other CMake build. Each OS's port (ports/n3_freertos, later ports/n3_zephyr)
# builds on it. Folders here are named n3_*: ESP-IDF names a component after its folder, and a project's component
# replaces ESP-IDF's of the same name (a folder called freertos would replace FreeRTOS).
if(NOT ESP_PLATFORM AND CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    cmake_minimum_required(VERSION 3.22)
    project(n3_port C)
endif()
include(${CMAKE_CURRENT_LIST_DIR}/../../n3_flags.cmake)
if(ESP_PLATFORM)
    idf_component_register(SRCS n3_port.c INCLUDE_DIRS .)
    target_compile_options(${COMPONENT_LIB} PRIVATE ${N3_WARNINGS})
else()
    add_library(n3_port STATIC ${CMAKE_CURRENT_LIST_DIR}/n3_port.c)
    target_include_directories(n3_port PUBLIC ${CMAKE_CURRENT_LIST_DIR})
    target_compile_options(n3_port PRIVATE ${N3_WARNINGS})
endif()

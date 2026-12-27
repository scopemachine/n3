# What a runtime offers, as one set (n3_standard_plugins): the plug-in n³ ships (decision 51) and, in the folder
# `n3 build` writes for a firmware, the cores of the device's intakes, a folder each. An ESP-IDF component named after
# this folder (n3_plugins), or a static library for any other CMake build.
if(NOT ESP_PLATFORM AND CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    cmake_minimum_required(VERSION 3.22)
    project(n3_plugins C)
endif()
include(${CMAKE_CURRENT_LIST_DIR}/../n3_flags.cmake)
file(GLOB n3_cores ${CMAKE_CURRENT_LIST_DIR}/*/*.c)
if(NOT CMAKE_SCRIPT_MODE_FILE)      # the list names each of them: when it changes, look for them again
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${CMAKE_CURRENT_LIST_DIR}/n3_plugins.c)
endif()
if(ESP_PLATFORM)
    idf_component_register(SRCS n3_plugins.c ${n3_cores} INCLUDE_DIRS . REQUIRES n3)
    target_compile_options(${COMPONENT_LIB} PRIVATE ${N3_WARNINGS})
else()
    if(NOT TARGET n3)
        add_subdirectory(${N3_RUNTIME} ${CMAKE_CURRENT_BINARY_DIR}/n3)
    endif()
    add_library(n3_plugins STATIC ${CMAKE_CURRENT_LIST_DIR}/n3_plugins.c ${n3_cores})
    target_include_directories(n3_plugins PUBLIC ${CMAKE_CURRENT_LIST_DIR})
    target_link_libraries(n3_plugins PUBLIC n3)
    target_compile_options(n3_plugins PRIVATE ${N3_WARNINGS})
endif()

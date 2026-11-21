# n³'s port for FreeRTOS (docs/N3_Beyond.md 9.1): an ESP-IDF component named n3_freertos, on any ESP chip. The parts
# of FreeRTOS that differ between platforms (a microsecond clock, the watchdog) are three hooks in n3_freertos_hooks.h;
# esp_idf.c is ESP-IDF's. Another FreeRTOS platform adds its own hooks file and a branch here when a project needs it.
if(NOT ESP_PLATFORM)
    message(FATAL_ERROR "n3_freertos builds under ESP-IDF for now: another FreeRTOS platform needs its hooks file")
endif()
include(${CMAKE_CURRENT_LIST_DIR}/../../n3_flags.cmake)
idf_component_register(SRCS n3_freertos.c esp_idf.c
                       INCLUDE_DIRS .
                       REQUIRES n3_port freertos
                       PRIV_REQUIRES esp_timer esp_system)
# n3's warnings in ESP-IDF's GNU dialect: its headers use asm and #include_next (n3_flags.cmake).
target_compile_options(${COMPONENT_LIB} PRIVATE ${N3_PORT_WARNINGS})

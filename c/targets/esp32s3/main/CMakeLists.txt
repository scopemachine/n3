# Which firmware: conformance (the host tests on the board), bench (tick timing), soak (hours to days on two cores)
# or sensor (photoresistor).
#   idf.py ... -D N3_APP=bench build
# IDF resolves requirements in an early pass that does not see -D values, so every app shares one requirement list;
# only the source files differ (unreferenced libraries add nothing to the image).
set(N3_APP "conformance" CACHE STRING "n3 firmware: conformance, bench, soak or sensor")
set(N3_APPS conformance bench soak sensor)
if(NOT N3_APP IN_LIST N3_APPS)
    message(FATAL_ERROR "N3_APP must be one of ${N3_APPS}, not '${N3_APP}'")
endif()
set(N3_VECTORS ${CMAKE_CURRENT_LIST_DIR}/../../../../spec/vectors)
set(sources "${N3_APP}.c")
if(N3_APP STREQUAL "bench" OR N3_APP STREQUAL "soak")
    list(APPEND sources "golden.c")
endif()
idf_component_register(SRCS ${sources}
                       PRIV_REQUIRES n3 n3_tests spiffs esp_partition esp_timer esp_adc esp_driver_tsens)
if(NOT N3_APP STREQUAL "sensor")
    # The golden vectors, as they are in the repository, in their own flash partition (mounted at /v).
    spiffs_create_partition_image(vectors ${N3_VECTORS} FLASH_IN_PROJECT)
endif()
if(N3_APP STREQUAL "bench" OR N3_APP STREQUAL "soak")
    esptool_py_flash_to_partition(flash "bundle" ${N3_VECTORS}/node_v1/node.n3b)
endif()

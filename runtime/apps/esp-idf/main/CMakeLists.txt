# Which firmware: conformance (the host tests on the board), bench (tick timing) or soak (hours to days on two
# cores). Characterising a project's sensor is the project's (light-habit: its sensor app).
#   idf.py ... -D N3_APP=bench build
# IDF resolves requirements in an early pass that does not see -D values, so every app shares one requirement list;
# only the source files differ (unreferenced libraries add nothing to the image).
set(N3_APP "conformance" CACHE STRING "n3 firmware: conformance, bench or soak")
set(N3_APPS conformance bench soak)
if(NOT N3_APP IN_LIST N3_APPS)
    message(FATAL_ERROR "N3_APP must be one of ${N3_APPS}, not '${N3_APP}'")
endif()
set(N3_VECTORS ${CMAKE_CURRENT_LIST_DIR}/../../../../spec/vectors)
set(sources "${N3_APP}.c")
if(N3_APP STREQUAL "bench" OR N3_APP STREQUAL "soak")
    list(APPEND sources "golden.c")
endif()
idf_component_register(SRCS ${sources}
                       PRIV_REQUIRES n3 n3_freertos n3_tests pthread spiffs esp_partition esp_timer esp_adc
                                     esp_driver_tsens)
# The golden sets the board's tests read (conformance.c), copied as they are into their own flash partition (mounted
# at /v); the rest of spec/vectors does not fit the flash. test_conformance.py checks this list against the tests.
set(N3_BOARD_SETS act_v1 conv_v1 device_act_v1 device_day_v1 device_frame_v1 device_label_v1 device_large_v1
                  device_outcome_v1 device_pace_v1 device_time_v1 device_v1 graph_v2 health_day_v1 health_v1 leaky_bank_v1 liveness_v1 reader_examples_v1
                  view_state_v1 view_v1 reader_v1 resolver_v1 slice_v1)
set(board_vectors ${CMAKE_CURRENT_BINARY_DIR}/vectors)
file(REMOVE_RECURSE ${board_vectors})
foreach(set IN LISTS N3_BOARD_SETS)
    file(GLOB files CONFIGURE_DEPENDS ${N3_VECTORS}/${set}/*)
    foreach(file IN LISTS files)
        get_filename_component(name ${file} NAME)
        configure_file(${file} ${board_vectors}/${set}/${name} COPYONLY)
    endforeach()
endforeach()
spiffs_create_partition_image(vectors ${board_vectors} FLASH_IN_PROJECT)
if(N3_APP STREQUAL "bench" OR N3_APP STREQUAL "soak")
    esptool_py_flash_to_partition(flash "bundle" ${N3_VECTORS}/view_v1/view.n3b)
endif()

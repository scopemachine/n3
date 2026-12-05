# n3's own firmware for ESP chips: conformance (the C runtime's host tests on the board, against the golden vectors),
# bench (tick timing) and soak (hours to days on two cores). One app for every ESP chip: the chip is chosen with
# set-target, its settings are in sdkconfig.defaults.<target>; build folders are per chip. From the repository:
#   source ~/.espressif/tools/activate_idf_v6.0.2.sh
#   idf.py -C runtime/apps/esp-idf -B out/esp32s3 -D SDKCONFIG=$PWD/out/esp32s3/sdkconfig set-target esp32s3
#   idf.py -C runtime/apps/esp-idf -B out/esp32s3 -D SDKCONFIG=$PWD/out/esp32s3/sdkconfig -D N3_APP=bench build flash monitor
# SDKCONFIG must be absolute: with -C, a relative one is taken from runtime/apps/esp-idf.
cmake_minimum_required(VERSION 3.22)
# The runtime, unchanged and portable (runtime/n3), the plug-in set n³ ships (runtime/n3_plugins) and n³'s FreeRTOS port
# (runtime/ports), as any project uses them.
set(n3_root ${CMAKE_CURRENT_LIST_DIR}/../../..)
set(EXTRA_COMPONENT_DIRS ${n3_root}/runtime/n3 ${n3_root}/runtime/ports/n3_port ${n3_root}/runtime/ports/n3_freertos
                         ${n3_root}/runtime/n3_plugins)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
idf_build_set_property(MINIMAL_BUILD ON)
project(n3_conformance)

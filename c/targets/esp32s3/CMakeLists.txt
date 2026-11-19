# n3 conformance firmware for the ESP32-S3: runs the C runtime's host tests on the board, against the golden vectors.
#   source ~/.espressif/tools/activate_idf_v6.0.2.sh
#   idf.py -C c/targets/esp32s3 -B out/esp32s3 -D SDKCONFIG=out/esp32s3/sdkconfig build flash monitor
cmake_minimum_required(VERSION 3.22)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
idf_build_set_property(MINIMAL_BUILD ON)
project(n3_conformance)

# Author: Rajib Dash
cmake_minimum_required(VERSION 3.20)
project(beam_core LANGUAGES C CXX)

option(BC_SANITIZE_THREAD "Stop at data races" OFF)
option(BC_SANITIZE "Stop at address errors and undefined behaviour" OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_C_STANDARD 11)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

add_compile_options(-Wall -Wextra -Wpedantic -Wshadow -Wconversion -Werror -ffp-contract=off)
if(BC_SANITIZE_THREAD)
  add_compile_options(-fsanitize=thread -g -DBM_CONTRACTS)
  add_link_options(-fsanitize=thread)
endif()
if(BC_SANITIZE)
  add_compile_options(-fsanitize=address,undefined -fno-sanitize-recover=all -g
                      -DBM_CONTRACTS)
  add_link_options(-fsanitize=address,undefined)
endif()

add_library(beam_core SHARED src/beam_core/timing.cpp src/beam_core/slot_timer.cpp src/beam_core/gru.cpp
            src/beam_core/probability.cpp src/beam_core/model_check.cpp src/beam_core/decide.cpp)
# L1, L2, and L3 messages. A library of its own, as the beam core does not need them
add_library(beam_messages SHARED src/messages/l1/beam_report.cpp src/messages/l1/dci.cpp src/messages/l2/mac.cpp
            src/messages/l3/rrc.cpp src/messages/l3/rrc_setup.cpp src/messages/units/internal.cpp
            src/messages/units/network.cpp)
foreach(library beam_core beam_messages)
  target_include_directories(${library} PUBLIC include PRIVATE src)
  # Only the functions of the C interface are visible, and no exception can leave them
  set_target_properties(${library} PROPERTIES CXX_VISIBILITY_PRESET hidden
                                              VISIBILITY_INLINES_HIDDEN ON)
  target_compile_options(${library} PRIVATE -fno-exceptions -fno-rtti)
endforeach()

enable_testing()
add_executable(test_beam_core tests/beam_core/test_beam_core.cpp)
target_include_directories(test_beam_core PRIVATE runtime)
target_link_libraries(test_beam_core PRIVATE beam_core)
add_test(NAME beam_core COMMAND test_beam_core)

add_executable(test_beam_messages tests/messages/test_beam_messages.cpp)
target_link_libraries(test_beam_messages PRIVATE beam_messages)
add_test(NAME beam_messages COMMAND test_beam_messages)

# The header must also work for a compiler of plain C
add_executable(test_c_interface tests/interface/test_c_interface.c)
target_link_libraries(test_c_interface PRIVATE beam_core beam_messages)
add_test(NAME c_interface COMMAND test_c_interface)

find_package(Threads REQUIRED)
add_executable(test_beam_decision tests/beam_core/test_beam_decision.cpp)
target_include_directories(test_beam_decision PRIVATE runtime)
target_link_libraries(test_beam_decision PRIVATE beam_core Threads::Threads)
add_test(NAME beam_decision COMMAND test_beam_decision)

# Real-time loop with a second thread for the forecast. It is not part of the core
add_executable(test_latest tests/runtime/test_latest.cpp)
target_include_directories(test_latest PRIVATE runtime)
target_link_libraries(test_latest PRIVATE Threads::Threads)
add_test(NAME latest COMMAND test_latest)
add_executable(slot_loop runtime/slot_loop.cpp)
target_link_libraries(slot_loop PRIVATE beam_core Threads::Threads)
add_test(NAME slot_loop COMMAND slot_loop 0.3)

add_executable(test_forecast_pool tests/runtime/test_forecast_pool.cpp)
target_include_directories(test_forecast_pool PRIVATE runtime)
target_link_libraries(test_forecast_pool PRIVATE beam_core Threads::Threads)
add_test(NAME forecast_pool COMMAND test_forecast_pool)
add_executable(measure_pool measurements/measure_pool.cpp)
target_include_directories(measure_pool PRIVATE runtime)
target_link_libraries(measure_pool PRIVATE beam_core Threads::Threads)

add_executable(measure_gru measurements/measure_gru.cpp)
target_link_libraries(measure_gru PRIVATE beam_core)
add_executable(measure_decision measurements/measure_decision.cpp)
target_include_directories(measure_decision PRIVATE runtime)
target_link_libraries(measure_decision PRIVATE beam_core)

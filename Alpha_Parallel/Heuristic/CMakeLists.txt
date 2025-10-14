cmake_minimum_required(VERSION 3.16)
project(heuristica LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

include_directories(${CMAKE_CURRENT_SOURCE_DIR}/include)

file(GLOB HEURISTICA_SOURCES CONFIGURE_DEPENDS src/*.cpp)
add_library(heuristica_lib ${HEURISTICA_SOURCES})

add_executable(heuristica_app app/main.cpp)
target_link_libraries(heuristica_app heuristica_lib)

enable_testing()
file(GLOB TEST_DATA RELATIVE ${CMAKE_CURRENT_SOURCE_DIR} "test/*.*")

foreach(datafile ${TEST_DATA})
    get_filename_component(testname ${datafile} NAME_WE)
    add_test(NAME run_${testname}
             COMMAND $<TARGET_FILE:heuristica_app> ${CMAKE_CURRENT_SOURCE_DIR}/${datafile})
endforeach()

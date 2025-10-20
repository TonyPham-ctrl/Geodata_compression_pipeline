cmake_minimum_required(VERSION 3.16)
project(compress_parallel_bench LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# ----- OpenMP detection + Homebrew fallback (macOS) -----
find_package(OpenMP)

# If OpenMP::OpenMP_CXX wasn't found (common with AppleClang), wire Homebrew libomp manually.
if(NOT OpenMP_CXX_FOUND AND APPLE)
  message(STATUS "OpenMP not found by CMake; using Homebrew libomp fallback")
  set(HB_OMP_INC "/opt/homebrew/opt/libomp/include")
  set(HB_OMP_LIB "/opt/homebrew/opt/libomp/lib")

  add_library(OpenMP::OpenMP_CXX INTERFACE IMPORTED)
  target_compile_options(OpenMP::OpenMP_CXX INTERFACE -fopenmp)
  target_include_directories(OpenMP::OpenMP_CXX INTERFACE "${HB_OMP_INC}")
  target_link_directories(OpenMP::OpenMP_CXX INTERFACE "${HB_OMP_LIB}")
  target_link_libraries(OpenMP::OpenMP_CXX INTERFACE omp)

  # Ensure the dylib is found at runtime when running from the build tree
  set(CMAKE_BUILD_RPATH "${CMAKE_BUILD_RPATH};${HB_OMP_LIB}")
  set(CMAKE_INSTALL_RPATH "${CMAKE_INSTALL_RPATH};${HB_OMP_LIB}")
endif()

# ----- Executables -----
add_executable(compressor_seq     src/original/compressor.cpp)
add_executable(compressor_chatgpt src/original/chatgpt.cpp)
add_executable(compressor_chatgpt2 src/original/chatgpt2.cpp)
add_executable(compressor_grok    src/original/grok.cpp)
add_executable(compressor_grok2   src/original/grok2.cpp)

add_executable(compressor_parallel src/compressor_parallel.cpp)
# Link OpenMP (from CMake or the Homebrew fallback above)
if(TARGET OpenMP::OpenMP_CXX)
  target_link_libraries(compressor_parallel PUBLIC OpenMP::OpenMP_CXX)
endif()
target_compile_definitions(compressor_parallel PUBLIC DISCARD_OUTPUT=1)

add_executable(bench app/bench.cpp)

# ----- CTest: one benchmark per file in test/ -----
enable_testing()
file(GLOB TEST_MODELS RELATIVE ${CMAKE_CURRENT_SOURCE_DIR} "test/*.*")
foreach(model ${TEST_MODELS})
  get_filename_component(name ${model} NAME)
  add_test(NAME bench_${name}
           COMMAND bench ${CMAKE_CURRENT_SOURCE_DIR}/${model})
endforeach()

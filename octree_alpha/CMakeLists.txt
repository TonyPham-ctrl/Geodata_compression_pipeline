cmake_minimum_required(VERSION 3.16)
project(octree_alpha_refactor LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(octree_alpha
    src/LZcompression.cpp
    src/stream_processor.cpp
    src/octree_node.cpp
    src/compression.cpp
    src/dp_compression.cpp
    src/Decomp3D.cpp
    src/octree_compression.cpp
    src/runlength_encoding.cpp
    src/runlength_encoding_3D.cpp
    src/simple_compression.cpp
)

target_include_directories(octree_alpha PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

add_executable(octree_alpha_app app/main.cpp)
target_link_libraries(octree_alpha_app PRIVATE octree_alpha)

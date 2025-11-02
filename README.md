# Semicolons

Semicolons is a C++-first project that implements a point-cloud / spatial-data compression pipeline (reader → structure → compression → merge/controller). The repository contains the core implementation in src/, small Python helpers under src/python_compressor, and build artifacts.

This README explains the solution implemented in src/, how the pieces fit together, and how to build and run the project.

Table of contents
- About the solution
- High-level architecture
- Source layout and responsibilities
- Build & run
- Example usage
- Tests & development notes
- License & contact

About the solution
This project reads spatial data (point cloud or similar), organizes it with spatial indexing (an octree), partitions data into blocks, and applies compression using a local (per-block) and global merging strategy. There is also an experimental neural-network–assisted algorithm (nnalgo) used as an internal component to support compression/approximation decisions.

High-level architecture
1. Input phase (reader): parse input files into an internal representation.
2. Spatial organization (octree / block): partition points into an octree and fixed-size blocks.
3. Compression context & algorithm (compressor, compressionContext, nnalgo): compress each block using local algorithms, assisted by heuristics or a learned model.
4. Coordination (compressorController, globalMerge): orchestrate parallel compression, then perform global merging to produce final compressed representation.
5. Utilities: helper functions for file I/O, logging, and data manipulation.

Source layout and responsibilities (src/)
- main.cpp
  - Program entry point. Parses command-line arguments, configures components, starts the reader and compressor controller, and orchestrates overall flow (build → compress → merge → output).
  - Location: src/main.cpp

- reader.h / reader.cpp
  - Responsible for reading input data files into memory (points or records). Provides parsing logic and exposes the raw data to later pipeline stages.
  - Location: src/reader.h, src/reader.cpp

- octree.h / octree.cpp
  - Implements a spatial octree used to partition 3D space. Used to group nearby points and accelerate neighborhood queries when forming blocks or computing compression contexts (quantization, prediction).
  - Location: src/octree.h, src/octree.cpp

- block.h / block.cpp
  - Represents a compression block (a subset of points belonging to a region in space). Handles block metadata and basic operations used by the compressor.
  - Location: src/block.h, src/block.cpp

- compressionContext.h / compressionContext.cpp
  - Holds per-block or per-region compression parameters and state. Encapsulates contextual statistics (e.g., distributions, quantization settings) used to adapt compression per-block.
  - Location: src/compressionContext.h, src/compressionContext.cpp

- compressor.h / compressor.cpp
  - Core compression algorithms. Takes blocks + context and produces compressed data for each block. This file contains the local strategies (entropy coding, delta coding, or proprietary binary packing) and integrates with the compressionContext and neural heuristics.
  - Location: src/compressor.h, src/compressor.cpp

- compressorController.h / compressorController.cpp
  - Coordinates compression across blocks. Responsible for scheduling (possibly multi-threaded), collecting block outputs, and invoking global merging when all local compressions finish.
  - Location: src/compressorController.h, src/compressorController.cpp

- globalMerge.h / globalMerge.cpp
  - Implements merging logic: after individual blocks are compressed, this stage combines outputs into the final archive/format. May apply cross-block deduplication or global entropy optimization to improve final compression.
  - Location: src/globalMerge.h, src/globalMerge.cpp

- nnalgo.cpp
  - Contains the neural/ML-assisted algorithm routines used to make local compression decisions (e.g., selecting quantization levels or prediction modes). This is an optional/experimental component that improves compression quality in some workloads.
  - Location: src/nnalgo.cpp

- utils.h / utils.cpp
  - Utility helpers for file system operations, logging, timers, and small data conversions used across the codebase.
  - Location: src/utils.h, src/utils.cpp

- src/python_compressor/
  - Python helper utilities (scripts) that assist with pre-processing, testing, or driving the compressor from Python. Useful for experiments or dataset preparation.
  - Location: src/python_compressor/ (directory)

- readme.md (src/readme.md)
  - Small per-src-folder note (keeps context for contributors).

Build & run
Requirements
- C++ toolchain supporting C++17 (g++/clang++/MSVC)
- make or CMake (project contains a Makefile; adapt if you prefer CMake)
- Python 3.x for helper scripts (optional)

Typical build (Makefile)
1. From repository root:
   make
2. Resulting binaries/object files are built under src/ (the repository currently contains several .o files in src/ — in a clean build these will be produced by the compiler).

If you prefer CMake, create a build directory and run cmake if CMake configuration is included.

Run
- The main binary name depends on the Makefile/CMake targets; common usage pattern:
  ./semicolons -i <input_file> -o <output_file> [--threads N] [--mode compress|decompress]

- Example (replace with your actual binary name if different):
  ./build/semicolons --input dataset.pcd --output compressed.scs --threads 8

Command-line flags are parsed in main.cpp. Review src/main.cpp to see exact flag names and behavior.

Example workflow
1. Prepare input (if using Python helpers):
   python3 src/python_compressor/prepare_input.py --in raw/ --out processed/

2. Build and run:
   make
   ./semicolons --input processed/data.bin --output out.comp --threads 4

3. Decompress / validate (if decompression implemented):
   ./semicolons --mode decompress --input out.comp --output out.reconstructed

Tests & development notes
- Unit tests: If present, they will likely live under tests/ (not present in the top-level src listing). You can also run small smoke tests by compressing and decompressing sample data and verifying a checksum or point-count equality.
- Profiling: To tune compression speed/quality, use the controller to vary thread counts and the compressor parameters found in compressionContext.
- Extending: To add a new compression strategy, implement a new module under src/ and register it in compressor.cpp or extend compressorController to pick strategies per-block (based on compressionContext or nnalgo output).
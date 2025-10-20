# Compress Parallel Bench

This project builds multiple compressor variants and a parallelized `compressor_parallel` and benchmarks runtimes on files in `test/`.

## Build
```bash
mkdir -p build && cd build
cmake ..
cmake --build . -j
```

## Run one benchmark
```bash
./bench ../test/<your_model_file>
```

## Run all tests (one per file in test/)
```bash
ctest --output-on-failure
```

### Notes
- `compressor_parallel` uses OpenMP (`#pragma omp parallel for collapse(3)`) over the parent-block loop and defines `-DDISCARD_OUTPUT=1` to skip producing output, focusing on compute time.
- The benchmark runner redirects stdout to `/dev/null` for the other executables to minimize I/O overhead.
- On macOS with Apple Clang, you may need to install and enable OpenMP (e.g., `brew install libomp`) and configure your compiler to use it.

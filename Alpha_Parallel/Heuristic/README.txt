mkdir -p build && cd build
cmake ..
cmake --build . -j

# run on one dataset
./heuristica_app ../test/data1.txt

# or run all datasets as tests
ctest --output-on-failure

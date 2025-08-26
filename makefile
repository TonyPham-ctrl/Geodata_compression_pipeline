//do it later when the code is ready
g++ src/main.cpp src/reader.cpp src/compressor.cpp src/utils.cpp -o ./build/main.out
./build/main.out < ./tests/input.txt > output.txt
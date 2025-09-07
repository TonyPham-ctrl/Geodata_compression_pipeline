# Compiler and flags
CXX = g++
CXXFLAGS = -Wall -O2

# Sources and objects
SRC = src/main.cpp src/reader.cpp src/compressor.cpp src/utils.cpp src/octree.cpp
OBJ = $(SRC:.cpp=.o)

# Output binary
OUT = ./build/main.out

# Default target
all: $(OUT)

# Linking
$(OUT): $(OBJ)
	@mkdir -p ./build
	$(CXX) $(CXXFLAGS) $(OBJ) -o $(OUT)

# Compiling
%.o: %.cpp
	$(CXX) $(CXXFLAGS) -c $< -o $@

# Run the program
run: $(OUT)
	./build/main.out < ./tests/input.txt > ./output/output.txt

# Clean build files
clean:
	rm -f $(OBJ) $(OUT) ./output/output.txt

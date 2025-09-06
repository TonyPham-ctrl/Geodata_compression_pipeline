#ifndef COMPRESSOR_H
#define COMPRESSOR_H

#include <iostream>
using namespace std;
#include "block.h"
#include <vector>
#include <string>

class Compressor {
private:

    int X, Y, Z;  // Grid dimensions

public:
    // Set grid dimensions
    void setDimensions(int x, int y, int z);
    
    // Compress grid into blocks
    std::vector<Block> compress(const std::vector<std::string>& grid);
};

#endif
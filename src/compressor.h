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
    
    // Expand block in X direction
    int expandX(const std::vector<std::string>& grid, const std::vector<bool>& used,
                int x, int y, int z, const std::string& label);
    
    // Expand block in Y direction  
    int expandY(const std::vector<std::string>& grid, const std::vector<bool>& used,
                int x, int y, int z, int dx, const std::string& label);
    
    // Expand block in Z direction
    int expandZ(const std::vector<std::string>& grid, const std::vector<bool>& used,
                int x, int y, int z, int dx, int dy, const std::string& label);
    
    // Mark region as used
    void markUsed(std::vector<bool>& used, int x, int y, int z, int dx, int dy, int dz);

public:
    // Set grid dimensions
    void setDimensions(int x, int y, int z);
    
    // Compress grid into blocks
    std::vector<Block> compress(const std::vector<std::string>& grid);
};

#endif
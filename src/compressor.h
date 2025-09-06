#ifndef COMPRESSOR_H
#define COMPRESSOR_H
#include <iostream>
#include <vector>
#include <string>
#include "block.h"
#include "octree.h"


class Compressor {
private:

    int expandX(Octree* octree,
                const std::vector<std::vector<std::vector<bool>>>& used,
                int x, int y, int z,
                const std::string& label);
    
    // Expand block in Y direction  
    int expandY(Octree* octree, 
                const std::vector<std::vector<std::vector<bool>>>& used,
                int x, int y, int z, int dx, 
                const std::string& label);
    
    // Expand block in Z direction
    int expandZ(Octree* octree, 
                const std::vector<std::vector<std::vector<bool>>>& used,
                int x, int y, int z, int dx, int dy,
                const std::string& label);
    
    // Mark region as used
    void markUsed(std::vector<std::vector<std::vector<bool>>>& used, int x, int y, int z, int dx, int dy, int dz);

    int X, Y, Z;  // Grid dimensions

public:
    // Set grid dimensions
    void setDimensions(int x, int y, int z);
    
    // Compress grid into blocks
    std::vector<Block> compress(const std::vector<std::string>& grid);
};

#endif
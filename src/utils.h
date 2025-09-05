#ifndef UTILS_H
#define UTILS_H

#include <iostream>
#include <string>
#include <vector>
using namespace std;
#include "block.h"
namespace Utils {
    // Output blocks in CSV format
    void outputBlocks(const std::vector<Block>& blocks);
    
    // Calculate compression ratio
    double getCompressionRatio(const std::vector<Block>& blocks, int totalVoxels);
    
    // Print statistics to stderr
    void printStats(const std::vector<Block>& blocks, int totalVoxels);

    // Print subparent block to be compressed
    void printSubParent(const std::vector<string>& grid, int X, int Y, int Z);
}
#endif
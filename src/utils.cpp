#include "utils.h"
#include <iostream>

void Utils::outputBlocks(const std::vector<Block>& blocks) {
    for (const Block& block : blocks) {
        std::cout << block.x << "," << block.y << "," << block.z << ","
                  << block.dx << "," << block.dy << "," << block.dz << ","
                  << block.label << std::endl;
    }
}

double Utils::getCompressionRatio(const std::vector<Block>& blocks, int totalVoxels) {
    return blocks.empty() ? 0.0 : (double)totalVoxels / blocks.size();
}

void Utils::printStats(const std::vector<Block>& blocks, int totalVoxels) {
    std::cerr << "Total blocks: " << blocks.size() << std::endl;
    std::cerr << "Total voxels: " << totalVoxels << std::endl;
    std::cerr << "Compression ratio: " << getCompressionRatio(blocks, totalVoxels) 
              << ":1" << std::endl;
}

void Utils::printSubParent(const std::vector<string>& grid, int X, int Y, int Z){
    for (int z = 0; z < Z; z++)
    {
        std::cout << "Slice z=" << z << "\n";
        for (int y = 0; y < Y; y++)
        {
            for (int x = 0; x < X; x++)
            {
                std::cout << grid[z * X * Y + y * X + x] << " ";
            }
            std::cout << "\n";
        }
        std::cout << "\n";
    }

}
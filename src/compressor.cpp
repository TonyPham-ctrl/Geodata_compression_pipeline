
#include"compressor.h"
#include "octree.h"

void Compressor::setDimensions(int x, int y, int z) {
    X = x; Y = y; Z = z;
}


std::vector<Block> Compressor::compress(const std::vector<std::string>& grid) {
    vector<Block> temp;
    Octree* octree = new Octree(grid, X, Y, Z);
    octree->printCube();
    octree->printDimension();
    return temp;
}
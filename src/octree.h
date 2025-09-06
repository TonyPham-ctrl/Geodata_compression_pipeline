#ifndef OCTREE_H
#define OCTREE_H
#include <iostream>
#include <vector>
struct Octree
{
    // Storing labels in the form of 3D cube of dimension X Y Z
    int X, Y, Z;
    std::vector<std::vector<std::vector<std::string>>> cube;

    // Constructor
    Octree(const std::vector<std::string> &grid, int x, int y, int z);

    // Print label in the cube
    void printCube();
    
    // Print the dimensions of the cube
    void printDimension();
};

#endif
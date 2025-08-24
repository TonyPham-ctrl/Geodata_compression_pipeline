#ifndef BLOCK_H
#define BLOCK_H


#include <iostream>
#include <vector>
#include <string>
using namespace std;

//intializing the Block structure
struct Block {
    int x, y, z;        // Position
    int dx, dy, dz;     // Dimensions  
    std::string label;  // Block label
    
    // Default constructor
    Block() = default;
    
    // Constructor with parameters
    Block(int x_, int y_, int z_, int dx_, int dy_, int dz_, const std::string& label_)
        : x(x_), y(y_), z(z_), dx(dx_), dy(dy_), dz(dz_), label(label_) {}
    
    // Calculate volume
    int volume() const {
        return dx * dy * dz;
    }
    
    // Check if block is valid (positive dimensions)
    bool isValid() const {
        return dx > 0 && dy > 0 && dz > 0;
    }
};
#endif
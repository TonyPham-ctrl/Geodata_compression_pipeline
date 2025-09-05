#ifndef COMPRESSOR_H
#define COMPRESSOR_H
#include <iostream>

struct OctreeNode{
    int x, y, z; // Position of the node
    int volume;
    std::string label;
    OctreeNode* children[8]; // Pointers to child octants
    bool isLeaf;
    OctreeNode(int _x, int _y, int _z, int _volume, const std::string& _label); 

    void subdivide(OctreeNode* node); // subdivide current Octree into 8 octants
    
};

#endif
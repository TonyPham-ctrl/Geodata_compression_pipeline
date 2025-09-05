#include "octree.h"

OctreeNode::OctreeNode(int _x, int _y, int _z, int _volume, const std::string &_label="")
{
    x = _x;
    y = _y;
    z = _z;
    volume = _volume;
    label = _label;
    for (int i = 0; i< 8;i++){
        children[i] = nullptr;
    }
    isLeaf = false;
}

void OctreeNode::subdivide(OctreeNode* node){
    int half = node->volume / 2;
    int childIndex = 0;
    for (int dz = 0; dz < 2; dz++){
        for (int dy = 0; dy < 2; dy++){
            for (int dx = 0; dx < 2; dx++){
                int childX = node->x + dx * half;
                int childY = node->y + dy * half;
                int childZ = node->z + dz * half;

                node->children[childIndex++] = new OctreeNode(childX, childY, childZ, node->volume / 2);
            }
        }
    }

}


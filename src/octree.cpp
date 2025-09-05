#include "octree.h"

OctreeNode::OctreeNode(int _x, int _y, int _z, int _volume, const std::string &_label)
{
    x = _x;
    y = _y;
    z = _z;
    volume = _volume;
    label = _label;
}


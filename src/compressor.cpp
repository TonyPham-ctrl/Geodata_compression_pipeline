
#include "compressor.h"

void Compressor::setDimensions(int x, int y, int z)
{
    X = x;
    Y = y;
    Z = z;
}

int Compressor::expandX(Octree* octree,
                        const std::vector<std::vector<std::vector<bool>>> &used,
                        int x, int y, int z,
                        const std::string &label)
{
    int dx = 1;
    while (x + dx < X &&
           !used[z][y][x + dx] &&
           octree->cube[z][y][x + dx] == label)
    {
        dx++;
    }
    return dx;
}

int Compressor::expandY(Octree* octree,
                        const std::vector<std::vector<std::vector<bool>>> &used,
                        int x, int y, int z, int dx,
                        const std::string &label)
{
    int dy = 1;
    bool can_extend_y = true;

    while (can_extend_y && y + dy < Y)
    {
        // Check if entire X-strip at this Y has same label
        for (int xi = x; xi < x + dx; xi++)
        {
            if (used[z][y + dy][xi] || octree->cube[z][y + dy][xi] != label)
            {
                can_extend_y = false;
                break;
            }
        }
        if (can_extend_y)
            dy++;
    }
    return dy;
}

int Compressor::expandZ(Octree* octree,
                        const std::vector<std::vector<std::vector<bool>>> &used,
                        int x, int y, int z, int dx, int dy,
                        const std::string &label)
{
    int dz = 1;
    bool can_extend_z = true;

    while (can_extend_z && z + dz < Z)
    {
        // Check if entire XY-plane at this Z has same label
        for (int yi = y; yi < y + dy; yi++)
        {
            for (int xi = x; xi < x + dx; xi++)
            {
                if (used[z + dz][yi][xi] || octree->cube[z + dz][yi][xi] != label)
                {
                    can_extend_z = false;
                    break;
                }
            }
            if (!can_extend_z)
                break;
        }
        if (can_extend_z)
            dz++;
    }
    return dz;
}

void Compressor::markUsed(std::vector<std::vector<std::vector<bool>>>& used, int x, int y, int z, int dx, int dy, int dz)
{
    for (int zi = z; zi < z + dz; zi++)
    {
        for (int yi = y; yi < y + dy; yi++)
        {
            for (int xi = x; xi < x + dx; xi++)
            {
                used[zi][yi][xi] = true;
            }
        }
    }
}

std::vector<Block> Compressor::compress(const std::vector<std::string> &grid)
{
    std::vector<Block> blocks;
    std::vector<std::vector<std::vector<bool>>> used(
        Z, std::vector<std::vector<bool>>(
               Y, std::vector<bool>(X, false)));
    vector<Block> temp;

    Octree* octree = new Octree(grid, X, Y, Z);
    for (int z = 0; z < Z; z++)
    {
        for (int y = 0; y < Y; y++)
        {
            for (int x = 0; x < X; x++)
            {

                if (used[z][y][x])
                    continue; // Skip if already processed

                std::string current_label = octree->cube[z][y][x];

                // Try to make the biggest block starting here
                int dx = expandX(octree, used, x, y, z, current_label);

                int dy = expandY(octree, used, x, y, z, dx, current_label);

                int dz = expandZ(octree, used, x, y, z, dx, dy, current_label);

                // Mark all voxels in this block as used
                markUsed(used, x, y, z, dx, dy, dz);

                // Create and store the block
                blocks.emplace_back(x, y, z, dx, dy, dz, current_label);
            }
        }
    }

    return blocks;
}

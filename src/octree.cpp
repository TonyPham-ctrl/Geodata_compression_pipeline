#include "octree.h"

Octree::Octree(const std::vector<std::string> &grid, int x, int y, int z)
{
    X = x;
    Y = y;
    Z = z;

    // Resize the cube [Z][Y][X]
    cube.resize(Z, std::vector<std::vector<std::string>>(Y, std::vector<std::string>(X)));

    // Fill from flat grid
    for (int z = 0; z < Z; z++)
    {
        for (int y = 0; y < Y; y++)
        {
            for (int x = 0; x < X; x++)
            {
                cube[z][y][x] = grid[z * X * Y + y * X + x];
            }
        }
    }
}

void Octree::printCube()
{
    std::cout << "Printing cube" << std::endl;
    for (size_t z = 0; z < cube.size(); z++)
    {
        for (size_t y = 0; y < cube[z].size(); y++)
        {
            for (size_t x = 0; x < cube[z][y].size(); x++)
            {
                std::cout << cube[z][y][x];
            }
            std::cout << std::endl;
        }
        std::cout << std::endl;
    }
}

void Octree::printDimension()
{
    std::cout << "X dimension: " << X << std::endl;
    std::cout << "Y dimension: " << Y << std::endl;
    std::cout << "Z dimension: " << Z << std::endl;
}

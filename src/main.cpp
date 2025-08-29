#include "reader.h"
#include "compressor.h"
#include "utils.h"
#include <iostream>
#include <string>
#include <vector>

int WINAPI WinMain(HINSTANCE, HINSTANCE, LPSTR, int) {

    // Readheader
    std::string line;
    std::getline(std::cin, line);
    
    int X, Y, Z, pX, pY, pZ;
    Reader reader;
    if (!reader.parseHeader(line, X, Y, Z, pX, pY, pZ)) {
        std::cerr << "Error: Invalid header format" << std::endl;
        return 1;
    }
    
    // Read labels
    reader.readLabels();
    
    // Read grid data
    std::vector<std::string> grid;
    reader.readGridData(grid, X, Y, Z);
    
    // Compress
    Compressor compressor;
    compressor.setDimensions(X, Y, Z);
    std::vector<Block> blocks = compressor.compress(grid);
    
    // Output results
    Utils::outputBlocks(blocks);
    
    return 0;

}
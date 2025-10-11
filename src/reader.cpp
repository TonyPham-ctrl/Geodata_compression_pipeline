#include "reader.h"
#include <cstdio>

bool Reader::parseHeader(const std::string& line, int& X, int& Y, int& Z, int& pX, int& pY, int& pZ) {
    int result = sscanf(line.c_str(), "%d,%d,%d,%d,%d,%d", &X, &Y, &Z, &pX, &pY, &pZ);
    return result == 6;
}

bool Reader::parseLabelLine(const std::string& line) {
    if (line.empty()) return false; // End of label section
    
    size_t comma_pos = line.find(',');
    if (comma_pos == std::string::npos || comma_pos == 0) {
        return false;
    }
    
    char tag = line[0];
    std::string label = line.substr(comma_pos + 1);
    labels[tag] = label;
    return true;
}

void Reader::readLabels() {
    std::string line;
    while (std::getline(std::cin, line) && !line.empty()) {
        parseLabelLine(line);
    }
}

std::string Reader::getLabel(char c) {
    if (labels.count(c)) {
        return labels[c];
    }
    // Auto-register unknown characters
    labels[c] = std::string(1, c);
    return labels[c];
}

void Reader::readGridData(std::vector<std::string>& grid, int X, int Y, int Z) {
    std::string line;
    grid.resize(X * Y * Z);
    
    for (int z = 0; z < Z; z++) {
        for (int y = 0; y < Y; y++) {
            std::getline(std::cin, line);
            while (line.empty()) std::getline(std::cin, line); // Skip empty lines
            
            for (int x = 0; x < X; x++) {
                char c = (x < (int)line.length()) ? line[x] : ' ';
                std::string label_name = getLabel(c);
                grid[z * X * Y + y * X + x] = label_name;
            }
        }
    }
}

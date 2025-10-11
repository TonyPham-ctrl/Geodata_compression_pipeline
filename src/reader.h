#ifndef READER_H
#define READER_H

#include <string>
#include <map>
#include <iostream>
#include <vector>

class Reader {
private:
    std::map<char, std::string> labels;
    
public:
    // Parse header line: "X,Y,Z,pX,pY,pZ"
    bool parseHeader(const std::string& line, int& X, int& Y, int& Z, int& pX, int& pY, int& pZ);
    
    // Parse single label line: "a,air"
    bool parseLabelLine(const std::string& line);
    
    // Read all label mappings from input
    void readLabels();
    
    // Get label for character, auto-create if unknown
    std::string getLabel(char c);
    
    // Read 3D grid data from input
    void readGridData(std::vector<std::string>& grid, int X, int Y, int Z);
};
#endif

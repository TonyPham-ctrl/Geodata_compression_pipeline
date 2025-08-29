#include <iostream>
#include <fstream>
#include <string>
using namespace std;

int main() {
    ifstream infile("output.csv");    // input CSV
    ofstream outfile("output1.csv");  // output CSV in array format

    if (!infile || !outfile) {
        cerr << "Error opening file.\n";
        return 1;
    }

    string line;
    bool first = true;

    while (getline(infile, line)) {
        if (line.empty()) continue; // skip empty lines

        if (!first) outfile << "\n"; // comma + newline between elements
        first = false;

        outfile << "        \"" << line << "\\n\"";
    }

    outfile << "\n"; // final newline
    infile.close();
    outfile.close();

    cout << "Conversion complete!\n";
    return 0;
}

// reconstruct.cpp - Rebuild a full input-style 3D model from compressed block lines.
// Build: g++ -O2 -std=c++17 reconstruct.cpp -o reconstruct
// Usage: see notes above.

#include <iostream>      // std::cin, std::cout, std::cerr
#include <vector>        // std::vector
#include <string>        // std::string
#include <sstream>       // std::istringstream (if needed)
#include <fstream>       // std::ifstream
#include <cctype>        // std::isspace, std::isdigit, std::tolower, std::toupper
#include <cstdlib>       // std::exit
#include <cstdint>       // std::uint8_t
#include <unordered_map> // std::unordered_map
#include <unordered_set> // std::unordered_set
#include <algorithm>     // std::max
#include <limits>        // std::numeric_limits
using namespace std;

//--------------------------- Small utilities ---------------------------

// trim(): remove leading and trailing spaces/tabs/newlines from a string
static inline string trim(const string& s) {
    size_t a = 0, b = s.size();
    while (a < b && isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && isspace(static_cast<unsigned char>(s[b-1]))) --b;
    return s.substr(a, b - a);
}

// splitCSV(): split a CSV line into tokens (no quotes support; labels are expected without commas)
static vector<string> splitCSV(const string& line) {
    vector<string> out;
    string cur;
    for (char c : line) {
        if (c == ',') {
            out.push_back(trim(cur));
            cur.clear();
        } else {
            cur.push_back(c);
        }
    }
    out.push_back(trim(cur));
    return out;
}

// isInteger(): check if a string is a non-negative integer
static bool isInteger(const string& s) {
    if (s.empty()) return false;
    for (char c : s) if (!isdigit(static_cast<unsigned char>(c))) return false;
    return true;
}

//--------------------------- Data structures ---------------------------

// Block: one compressed item (axis-aligned prism)
struct Block {
    int x, y, z;     // position (assumed 0-based)
    int sx, sy, sz;  // size (positive)
    string label;    // label name (as in tag table's right-hand side)
};

// Args: simple CLI parsing result
struct Args {
    // Optional dimensions; if any is -1, we will infer from blocks
    int X = -1, Y = -1, Z = -1;
    // Parent sizes; default to 1,1,1 if not provided
    int PX = 1, PY = 1, PZ = 1;
    // Optional paths
    string mapFile;             // file containing "tag,label"
    string defaultLabel;        // default fill label (optional)
};

//--------------------------- CLI parsing ---------------------------

// parseArgs(): parse command line options
static Args parseArgs(int argc, char** argv) {
    Args a;
    for (int i = 1; i < argc; ++i) {
        string s = argv[i];
        if (s == "--dims" && i + 3 < argc) {
            a.X = stoi(argv[++i]);
            a.Y = stoi(argv[++i]);
            a.Z = stoi(argv[++i]);
        } else if (s == "--parent" && i + 3 < argc) {
            a.PX = stoi(argv[++i]);
            a.PY = stoi(argv[++i]);
            a.PZ = stoi(argv[++i]);
        } else if (s == "--map" && i + 1 < argc) {
            a.mapFile = argv[++i];
        } else if (s == "--default-label" && i + 1 < argc) {
            a.defaultLabel = argv[++i];
        } else {
            cerr << "Unknown or incomplete option: " << s << "\n";
            exit(1);
        }
    }
    return a;
}

//--------------------------- Mapping (label <-> tag) ---------------------------

// readMapping(): load a tag table from file (lines: "tag, label")
static void readMapping(const string& path,
                        vector<pair<char,string>>& orderedTagLabel,
                        unordered_map<string,char>& labelToTag)
{
    if (path.empty()) return; // nothing to do
    ifstream fin(path);
    if (!fin) {
        cerr << "Failed to open mapping file: " << path << "\n";
        exit(1);
    }
    string line;
    int ln = 0;
    while (getline(fin, line)) {
        ++ln;
        line = trim(line);
        if (line.empty()) continue;
        auto tok = splitCSV(line);
        if (tok.size() != 2 || tok[0].size() != 1) {
            cerr << "Bad mapping line " << ln << ": expected \"<char>, <label>\" got: " << line << "\n";
            exit(1);
        }
        char tag = tok[0][0];
        string label = tok[1];
        if (labelToTag.count(label)) {
            cerr << "Duplicate label in mapping: " << label << "\n";
            exit(1);
        }
        orderedTagLabel.push_back({tag, label});
        labelToTag[label] = tag;
    }
}

// generateUniqueTags(): assign single-char tags to any labels not in mapping
static void generateUniqueTags(const vector<string>& labelsNeeded,
                               vector<pair<char,string>>& orderedTagLabel,
                               unordered_map<string,char>& labelToTag)
{
    // Build a set of already used tags
    unordered_set<char> used;
    for (auto &p : orderedTagLabel) used.insert(p.first);

    auto available = [&](char c){ return used.find(c) == used.end(); };

    // Helper to propose a tag: first try uppercase letters from label, then digits/letters fallback
    auto proposeTag = [&](const string& label)->char {
        // Try first alphabetic character (uppercased)
        for (char ch : label) {
            if (isalpha(static_cast<unsigned char>(ch))) {
                char cand = (char)toupper(static_cast<unsigned char>(ch));
                if (available(cand)) return cand;
            }
        }
        // Fallback pool: '0'..'9', 'A'..'Z', 'a'..'z', then some punctuation
        string pool;
        for (char c = '0'; c <= '9'; ++c) pool.push_back(c);
        for (char c = 'A'; c <= 'Z'; ++c) pool.push_back(c);
        for (char c = 'a'; c <= 'z'; ++c) pool.push_back(c);
        string extra = "!@#$%^&*+=/?~";
        pool += extra;
        for (char c : pool) if (available(c)) return c;
        // If we reach here, we ran out of single-char tags (extremely unlikely)
        return '\0';
    };

    // Assign missing ones in deterministic order of first appearance
    for (const string& L : labelsNeeded) {
        if (labelToTag.count(L)) continue; // already mapped
        char t = proposeTag(L);
        if (t == '\0') {
            cerr << "Unable to assign a unique single-character tag for label: " << L << "\n";
            exit(1);
        }
        orderedTagLabel.push_back({t, L});
        labelToTag[L] = t;
        used.insert(t);
    }
}

// findDefaultLabel(): choose default fill label
static string findDefaultLabel(const Args& args,
                               const vector<pair<char,string>>& orderedTagLabel,
                               const vector<string>& labelsSeen)
{
    // 1) If user provided, honor it
    if (!args.defaultLabel.empty()) return args.defaultLabel;

    // 2) If mapping contains "air" (case-insensitive), use it
    for (auto &p : orderedTagLabel) {
        string L = p.second; string U = L;
        for (char& c : U) c = (char)tolower(static_cast<unsigned char>(c));
        if (U == "air") return L;
    }

    // 3) Otherwise, use the first label encountered in the blocks
    if (!labelsSeen.empty()) return labelsSeen.front();

    // 4) As a last resort (should not happen), use first label from mapping if any
    if (!orderedTagLabel.empty()) return orderedTagLabel.front().second;

    // 5) Give up
    cerr << "No labels found to choose a default fill label.\n";
    exit(1);
}

//--------------------------- Block parsing ---------------------------

// parseBlocksFromStdin(): read all lines from stdin and parse blocks (7 csv fields)
static vector<Block> parseBlocksFromStdin(vector<string>& rawLines) {
    vector<Block> blocks;
    string line;
    while (true) {
        string in;
        if (!getline(cin, in)) break;
        rawLines.push_back(in);
    }
    for (const string& ln : rawLines) {
        string s = trim(ln);
        if (s.empty()) continue;               // skip blank lines
        if (s[0] == '#') continue;             // skip comments
        auto tok = splitCSV(s);

        // Accept either block lines (7 tokens) or ignore non-block lines
        if (tok.size() == 7
            && isInteger(tok[0]) && isInteger(tok[1]) && isInteger(tok[2])
            && isInteger(tok[3]) && isInteger(tok[4]) && isInteger(tok[5])) {
            Block b;
            b.x  = stoi(tok[0]);
            b.y  = stoi(tok[1]);
            b.z  = stoi(tok[2]);
            b.sx = stoi(tok[3]);
            b.sy = stoi(tok[4]);
            b.sz = stoi(tok[5]);
            b.label = tok[6];
            if (b.sx <= 0 || b.sy <= 0 || b.sz <= 0) {
                cerr << "Invalid block size in line: " << s << "\n";
                exit(1);
            }
            if (b.x < 0 || b.y < 0 || b.z < 0) {
                cerr << "Negative coordinates in line: " << s << "\n";
                exit(1);
            }
            blocks.push_back(std::move(b));
        } else {
            // Silently ignore lines that aren't 7-field numeric+label blocks
            // (keeps the file flexible if headers or notes are present)
        }
    }
    if (blocks.empty()) {
        cerr << "No valid 7-field block lines found on stdin.\n";
        exit(1);
    }
    return blocks;
}

//--------------------------- Main ---------------------------

int main(int argc, char** argv) {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    // Parse CLI arguments
    Args args = parseArgs(argc, argv);

    // Read all lines (for possible future use) and parse blocks
    vector<string> rawLines;
    vector<Block> blocks = parseBlocksFromStdin(rawLines);

    // Gather labels encountered (in first-seen order)
    vector<string> labelsSeen;
    {
        unordered_set<string> seen;
        for (const auto& b : blocks) {
            if (!seen.count(b.label)) {
                labelsSeen.push_back(b.label);
                seen.insert(b.label);
            }
        }
    }

    // Load mapping if provided (tag -> label), and build label -> tag
    vector<pair<char,string>> orderedTagLabel;      // to preserve table order in output
    unordered_map<string,char> labelToTag;          // label -> single-char tag
    readMapping(args.mapFile, orderedTagLabel, labelToTag);

    // Ensure all labels in blocks have a tag; auto-assign for missing ones
    generateUniqueTags(labelsSeen, orderedTagLabel, labelToTag);

    // Determine default fill label
    string defaultLabel = findDefaultLabel(args, orderedTagLabel, labelsSeen);

    // Determine model dimensions X,Y,Z:
    // If not provided, infer from blocks' (x+sx), (y+sy), (z+sz)
    int X = args.X, Y = args.Y, Z = args.Z;
    if (X < 0 || Y < 0 || Z < 0) {
        long long maxX = 0, maxY = 0, maxZ = 0;
        for (const auto& b : blocks) {
            maxX = max<long long>(maxX, (long long)b.x + b.sx);
            maxY = max<long long>(maxY, (long long)b.y + b.sy);
            maxZ = max<long long>(maxZ, (long long)b.z + b.sz);
        }
        if (X < 0) X = (int)maxX;
        if (Y < 0) Y = (int)maxY;
        if (Z < 0) Z = (int)maxZ;
    }

    // Sanity check on dimensions
    if (X <= 0 || Y <= 0 || Z <= 0) {
        cerr << "Inferred/provided dimensions must be positive; got "
             << X << "," << Y << "," << Z << "\n";
        return 1;
    }

    // Allocate 3D grid as a flat array of tags (char), filled with default label's tag
    auto it = labelToTag.find(defaultLabel);
    if (it == labelToTag.end()) {
        cerr << "Default label \"" << defaultLabel << "\" has no tag mapping.\n";
        return 1;
    }
    char defaultTag = it->second;

    size_t total = (size_t)X * (size_t)Y * (size_t)Z;
    if (total > (size_t)10'000'000'000ULL) {
        cerr << "Refusing to allocate a grid larger than 10 billion voxels. "
             << "Requested: " << total << "\n";
        return 1;
    }

    vector<char> grid(total, defaultTag);

    auto idx = [&](int x, int y, int z) -> size_t {
        // Layout: z-major slices of size (Y*X), each slice rows of size X
        // index = z*(Y*X) + y*(X) + x
        return (size_t)z * (size_t)Y * (size_t)X + (size_t)y * (size_t)X + (size_t)x;
    };

    // Paint all blocks into the grid
    for (const auto& b : blocks) {
        // Bounds check
        if (b.x < 0 || b.y < 0 || b.z < 0 ||
            b.x + b.sx > X || b.y + b.sy > Y || b.z + b.sz > Z) {
            cerr << "Block out of bounds: "
                 << b.x << "," << b.y << "," << b.z << ","
                 << b.sx << "," << b.sy << "," << b.sz << ","
                 << b.label << "\n";
            return 1;
        }
        auto it2 = labelToTag.find(b.label);
        if (it2 == labelToTag.end()) {
            cerr << "No tag mapping for label: " << b.label << "\n";
            return 1;
        }
        char t = it2->second;
        for (int zz = b.z; zz < b.z + b.sz; ++zz) {
            size_t baseZ = (size_t)zz * (size_t)Y * (size_t)X;
            for (int yy = b.y; yy < b.y + b.sy; ++yy) {
                size_t baseZY = baseZ + (size_t)yy * (size_t)X;
                for (int xx = b.x; xx < b.x + b.sx; ++xx) {
                    grid[baseZY + (size_t)xx] = t; // Overwrite; warns of overlap only implicitly
                }
            }
        }
    }

    // Output the reconstructed model in the requested format:
    // 1) Header: x_count,y_count,z_count,parent_x,parent_y,parent_z
    cout << X << "," << Y << "," << Z << ","
         << args.PX << "," << args.PY << "," << args.PZ << "\n";

    // 2) Tag table: lines "tag, label"
    for (auto &p : orderedTagLabel) {
        cout << p.first << ", " << p.second << "\n";
    }

    // 3) Blank line to terminate the tag table
    cout << "\n";

    // 4) Voxel data: for z in [0..Z-1], for each y row, print X characters
    for (int zz = 0; zz < Z; ++zz) {
        size_t baseZ = (size_t)zz * (size_t)Y * (size_t)X;
        for (int yy = 0; yy < Y; ++yy) {
            size_t baseZY = baseZ + (size_t)yy * (size_t)X;
            // Print exactly X characters (no commas)
            // We avoid building a temporary string of length X per row by writing directly
            for (int xx = 0; xx < X; ++xx) {
                cout << grid[baseZY + (size_t)xx];
            }
            cout << "\n";
        }
    }

    return 0;
}

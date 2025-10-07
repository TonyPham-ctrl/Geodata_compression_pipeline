#include <iostream>
#include <fstream>
#include <vector>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <map>
#include <cstdint>
#include <cstdlib>
#include <algorithm>
#include <sstream>
#include <cstdio>
#include <iomanip>
#include <chrono>
#include <random>
#include <omp.h>
#include <atomic>
#include <array>
// compressor.cpp — LNS + Exact set-packing compressor with tunable knobs.
// Build: g++ -O3 -std=gnu++17 -march=native -fopenmp -o compressor compressor.cpp
// Usage: ./compressor --model model.txt [params...] > compressed.csv
//
// Output lines: x,y,z,dx,dy,dz,label
using namespace std;
struct SpecFull { int X,Y,Z,PX,PY,PZ; };
struct Spec { int X,Y,Z,PX,PY,PZ; };
static inline string trim(const string& s){
    size_t a=0,b=s.size();
    while (a<b && isspace((unsigned char)s[a])) ++a;
    while (b>a && isspace((unsigned char)s[b-1])) --b;
    return s.substr(a,b-a);
}
// ---------------- CLI tuning ----------------
struct Tuning {
    int min_volume = 2;
    int min_tx = 1, min_ty=1, min_tz=1;
    int z_cap = 0; // 0 = unlimited; >0 means split prisms to chunks <= z_cap
    int timebox_ms = 120;
    int max_nodes = 120000;
    bool progress = true;
    uint32_t seed = 42;
    // bookkeeping for alias-warnings
    bool warned_ignored = false;
};
static void warn_ignored_once(Tuning& T, const string& flag){
    if (!T.warned_ignored){
        cerr << "[warn] ignoring policy-only flag(s) like " << flag
             << " (crusher doesn't use them)\n";
        T.warned_ignored = true;
    }
}
static bool parse_args(int argc, char** argv, string& modelPath, Tuning& T){
    for (int i=1;i<argc;++i){
        string a=argv[i];
        auto need=[&](const char* nm)->string{
            if (i+1>=argc){ cerr<<"Missing value for "<<nm<<"\n"; exit(1); }
            return string(argv[++i]);
        };
        if (a=="--model") modelPath = need("--model");
        else if (a=="--min-volume") T.min_volume = stoi(need("--min-volume"));
        else if (a=="--min-thick-x") T.min_tx = stoi(need("--min-thick-x"));
        else if (a=="--min-thick-y") T.min_ty = stoi(need("--min-thick-y"));
        else if (a=="--min-thick-z") T.min_tz = stoi(need("--min-thick-z"));
        else if (a=="--z-cap") T.z_cap = stoi(need("--z-cap"));
        else if (a=="--timebox-ms") T.timebox_ms = stoi(need("--timebox-ms"));
        else if (a=="--max-nodes") T.max_nodes = stoi(need("--max-nodes"));
        else if (a=="--seed") T.seed = (uint32_t)stoul(need("--seed"));
        else if (a=="--no-progress"||a=="--quiet") T.progress=false;
        // --- Policy-style aliases (accepted for GA compatibility) ---
        else if (a=="--min_volume_easy") {
            int v = stoi(need("--min_volume_easy"));
            T.min_volume = min(T.min_volume, v);
        } else if (a=="--min_volume_hard") {
            int v = stoi(need("--min_volume_hard"));
            T.min_volume = min(T.min_volume, v);
        } else if (a=="--timebox_exact_mix") {
            double mix = stod(need("--timebox_exact_mix"));
            mix = max(0.0, min(1.0, mix));
            T.timebox_ms = 20 + int(round(mix * 180.0)); // 20..200 ms
        } else if (a=="--band_t_easy" || a=="--band_t_hard" ||
                   a=="--run_thick_t" || a=="--fm_mix_t" ||
                   a=="--zcoh_full" || a=="--zcoh_cap4") {
            (void)need(argv[i]); // consume value
            warn_ignored_once(T, a);
        } else {
            cerr<<"Unknown arg: "<<a<<"\n";
            return false;
        }
    }
    if (modelPath.empty()){
        cerr<<"Usage: "<<argv[0]<<" --model model.txt [params...] > out.csv\n";
        return false;
    }
    // clamp
    T.min_volume = max(1, T.min_volume);
    T.min_tx = max(1, T.min_tx);
    T.min_ty = max(1, T.min_ty);
    T.min_tz = max(1, T.min_tz);
    T.timebox_ms = max(1, T.timebox_ms);
    T.max_nodes = max(1000, T.max_nodes);
    return true;
}
// -------------- model parsing ---------------
static bool read_header(ifstream& fin, SpecFull& sp){
    string line; if(!getline(fin,line)) return false;
    line
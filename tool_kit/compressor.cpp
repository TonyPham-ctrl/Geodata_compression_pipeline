// compressor.cpp — glue: read model + policies, generate candidates, solve, emit lines.
//
// Build:
//   g++ -O3 -std=gnu++17 -march=native -o compressor compressor.cpp
//
// Usage:
//   ./compressor --model model.txt --policies policies.csv > compressed.txt
//
// Output lines:
//   x_position,y_position,z_position,x_size,y_size,z_size,label
//
// Notes:
// - Uses the same robust parsing style we used earlier.
// - Processes only (block,label) pairs present in policies.csv (produced by policy.cpp).
// - Coalesces per block (x→y→x). You can add a final global coalesce if you like.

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

#include "candidates.hpp"
#include "solver.hpp"
#include "compress_label_block.hpp"

using namespace std;

struct SpecFull { int X,Y,Z,PX,PY,PZ; };

static inline string trim(const string& s){
    size_t a=0,b=s.size();
    while (a<b && isspace((unsigned char)s[a])) ++a;
    while (b>a && isspace((unsigned char)s[b-1])) --b;
    return s.substr(a,b-a);
}

static bool read_header(ifstream& fin, SpecFull& sp){
    string line; if(!getline(fin,line)) return false;
    line = trim(line);
    vector<int> v;
    { string tok; stringstream ss(line);
      while (getline(ss, tok, ',')) { tok=trim(tok); if(!tok.empty()) v.push_back(stoi(tok)); } }
    if (v.size()!=6){ cerr<<"[error] bad header: "<<line<<"\n"; return false; }
    sp = {v[0],v[1],v[2],v[3],v[4],v[5]};
    return true;
}

static bool read_tag_table(ifstream& fin, unordered_map<uint8_t,string>& tag2label, unordered_set<uint8_t>& allowed){
    string line;
    while(true){
        if(!getline(fin,line)){ cerr<<"[error] EOF in tag table\n"; return false; }
        while(!line.empty() && (line.back()=='\r'||line.back()=='\n')) line.pop_back();
        string s = trim(line);
        if (s.empty()) break;
        size_t p=s.find(',');
        if (p==string::npos){ cerr<<"[error] bad tag row: "<<s<<"\n"; return false; }
        string t = trim(s.substr(0,p));
        string lab = trim(s.substr(p+1));
        if (t.size()!=1){ cerr<<"[error] tag must be single char: "<<t<<"\n"; return false; }
        uint8_t tag = (uint8_t)t[0];
        auto it = tag2label.find(tag);
        if (it != tag2label.end()) {
            cerr << "[warn] duplicate tag '" << t
                << "' : overriding '" << it->second
                << "' with '" << lab << "'\n";
            it->second = lab;            // last one wins
        } else {
            tag2label[tag] = lab;
            allowed.insert(tag);
        }
    }
    return true;
}

static bool read_grid(ifstream& fin, const SpecFull& sp,
                      const unordered_set<uint8_t>& allowed,
                      vector<uint8_t>& grid,
                        bool progress=false)
{
    grid.assign((size_t)sp.X*sp.Y*sp.Z, 0);
    auto IDX = [&](int x,int y,int z)->size_t{
        return (size_t)z*(size_t)sp.Y*(size_t)sp.X + (size_t)y*(size_t)sp.X + (size_t)x;
    };
    string row;
    auto last = std::chrono::steady_clock::now();
    const int z_step = std::max(1, sp.Z/16); // ~16 updates
    for (int z=0; z<sp.Z; ++z){
        int rows=0;
        while(rows<sp.Y){
            if(!getline(fin,row)){ cerr<<"[error] EOF at z="<<z<<" y="<<rows<<"\n"; return false; }
            while(!row.empty() && (row.back()=='\r'||row.back()=='\n')) row.pop_back();
            if (row.empty()) continue;
            if ((int)row.size()!=sp.X){ cerr<<"[error] row len "<<row.size()<<" != X "<<sp.X<<" at z="<<z<<" y="<<rows<<"\n"; return false; }
            for (int x=0;x<sp.X;++x){
                uint8_t b=(uint8_t)row[x];
                if (!allowed.count(b)){
                    cerr<<"[error] unknown tag "<<(int)b<<" at z="<<z<<" y="<<rows<<" x="<<x<<"\n";
                    return false;
                }
                grid[IDX(x,rows,z)] = b;
            }
            ++rows;
        }

        if (progress && ((z+1)%z_step==0 || z+1==sp.Z)) {
            auto now = std::chrono::steady_clock::now();
            if (std::chrono::duration_cast<std::chrono::milliseconds>(now-last).count() >= 100) {
                double pct = 100.0*(z+1)/sp.Z;
                std::cerr << "\r[progress] parsing slices "
                         << (z+1) << "/" << sp.Z
                         << " (" << std::fixed << std::setprecision(1) << pct << "%)" << std::flush;
                last = now;
            }
       }
    }

    if (progress) std::cerr << "\r[progress] parsing slices "
                            << sp.Z << "/" << sp.Z << " (100.0%)" << std::endl;
    return true;
}

// ----------------- Policies CSV -----------------
struct PolicyRow {
    int ix,iy,iz, tx,ty,tz;
    string label; int tag;
    long long voxels; double frac;
    double FM_mix, run_x, run_y, run_z, zcoh;
    int band_t, z_cap, min_thick_x, min_thick_y, min_thick_z, min_volume;
    int shaved, timebox_exact;
    string seed;
};

static vector<string> split_csv(const string& line){
    vector<string> out; string cur; cur.reserve(line.size());
    for (char c: line){ if (c==','){ out.push_back(cur); cur.clear(); } else cur.push_back(c); }
    out.push_back(cur); return out;
}

static unordered_map<long long, vector<PolicyRow>>
read_policies(const string& path)
{
    ifstream f(path);
    if(!f){ cerr<<"[error] cannot open policies "<<path<<"\n"; exit(1); }
    string header; getline(f, header);
    unordered_map<long long, vector<PolicyRow>> M;
    string line;
    while (getline(f,line)){
        if (line.empty()) continue;
        auto v = split_csv(line);
        // policy.cpp outputs 24 columns; accept 24 or more
        if (v.size() < 24){ cerr<<"[warn] bad policy row: "<<line<<"\n"; continue; }
        // strip trailing CR on the last token (Windows newlines)
        if (!v.empty() && !v.back().empty() && v.back().back()=='\r') v.back().pop_back();
        PolicyRow r{};
        int k=0;
        r.ix=stoi(v[k++]); r.iy=stoi(v[k++]); r.iz=stoi(v[k++]);
        r.tx=stoi(v[k++]); r.ty=stoi(v[k++]); r.tz=stoi(v[k++]);
        r.label=v[k++]; r.tag=stoi(v[k++]);
        r.voxels=stoll(v[k++]); r.frac=stod(v[k++]);
        r.FM_mix=stod(v[k++]); r.run_x=stod(v[k++]); r.run_y=stod(v[k++]); r.run_z=stod(v[k++]); r.zcoh=stod(v[k++]);
        r.band_t=stoi(v[k++]); r.z_cap=stoi(v[k++]);
        r.min_thick_x=stoi(v[k++]); r.min_thick_y=stoi(v[k++]); r.min_thick_z=stoi(v[k++]);
        r.min_volume=stoi(v[k++]); r.shaved=stoi(v[k++]); r.timebox_exact=stoi(v[k++]);
        r.seed=v[k++];

        long long key = ((long long)r.iz<<40) | ((long long)r.iy<<20) | (unsigned long long)r.ix;
        M[key].push_back(std::move(r));
    }
    return M;
}

// ----------------- Coalescing (per block) -----------------
struct OutBox {
    int x0,y0,z0, dx,dy,dz;
    uint8_t tag;
};

static void coalesce_x(vector<OutBox>& v){
    sort(v.begin(), v.end(), [](const OutBox& a, const OutBox& b){
        if (a.tag!=b.tag) return a.tag<b.tag;
        if (a.y0!=b.y0) return a.y0<b.y0;
        if (a.dy!=b.dy) return a.dy<b.dy;
        if (a.z0!=b.z0) return a.z0<b.z0;
        if (a.dz!=b.dz) return a.dz<b.dz;
        if (a.x0!=b.x0) return a.x0<b.x0;
        return a.dx<b.dx;
    });
    vector<OutBox> out; out.reserve(v.size());
    for (const auto& b : v){
        if (!out.empty()){
            auto &L = out.back();
            if (L.tag==b.tag && L.y0==b.y0 && L.dy==b.dy && L.z0==b.z0 && L.dz==b.dz && (L.x0+L.dx)==b.x0){
                L.dx += b.dx; continue;
            }
        }
        out.push_back(b);
    }
    v.swap(out);
}
static void coalesce_y(vector<OutBox>& v){
    sort(v.begin(), v.end(), [](const OutBox& a, const OutBox& b){
        if (a.tag!=b.tag) return a.tag<b.tag;
        if (a.x0!=b.x0) return a.x0<b.x0;
        if (a.dx!=b.dx) return a.dx<b.dx;
        if (a.z0!=b.z0) return a.z0<b.z0;
        if (a.dz!=b.dz) return a.dz<b.dz;
        if (a.y0!=b.y0) return a.y0<b.y0;
        return a.dy<b.dy;
    });
    vector<OutBox> out; out.reserve(v.size());
    for (const auto& b : v){
        if (!out.empty()){
            auto &L = out.back();
            if (L.tag==b.tag && L.x0==b.x0 && L.dx==b.dx && L.z0==b.z0 && L.dz==b.dz && (L.y0+L.dy)==b.y0){
                L.dy += b.dy; continue;
            }
        }
        out.push_back(b);
    }
    v.swap(out);
}

// ----------------- Main -----------------
int main(int argc, char** argv){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    using clock = std::chrono::steady_clock;
    auto t_total_start = clock::now();

    bool show_progress = true;  // <-- new

    auto t_stage = t_total_start;
    string modelPath, policiesPath;

    for (int i=1;i<argc;++i){
        string a=argv[i];
        auto need=[&](const char* nm)->string{
            if (i+1>=argc){ cerr<<"Missing value for "<<nm<<"\n"; exit(1); }
            return string(argv[++i]);
        };
        if (a=="--model")    modelPath = need("--model");
        else if (a=="--policies") policiesPath = need("--policies");
        else if (a=="--no-progress" || a=="--quiet") show_progress = false;   // <-- new
        else { cerr<<"Unknown arg: "<<a<<"\n"; return 1; }
    }
    if (modelPath.empty() || policiesPath.empty()){
        cerr<<"Usage: "<<argv[0]<<" --model model.txt --policies policies.csv > out.txt\n";
        return 1;
    }

    ifstream fin(modelPath);
    if(!fin){ cerr<<"[error] cannot open model "<<modelPath<<"\n"; return 1; }

    SpecFull spf;
    if (!read_header(fin, spf)) return 1;


    unordered_map<uint8_t,string> tag2label;
    unordered_set<uint8_t> allowed;
    if (!read_tag_table(fin, tag2label, allowed)) return 1;

    vector<uint8_t> grid;
    if (!read_grid(fin, spf, allowed, grid, show_progress)) return 1;

    auto t_after_parse = clock::now();

    if (spf.X%spf.PX || spf.Y%spf.PY || spf.Z%spf.PZ){
        cerr<<"[error] parent size not dividing dimensions exactly\n"; return 1;
    }

    int NBX = spf.X / spf.PX;
    int NBY = spf.Y / spf.PY;
    int NBZ = spf.Z / spf.PZ;

    // Read policies
    auto byBlock = read_policies(policiesPath);

    auto t_after_policies = clock::now();

    // Emit compressed lines
    // (We stream per block; no header.)
    Spec spslim{spf.X, spf.Y, spf.Z, spf.PX, spf.PY, spf.PZ};

    long long lines_emitted = 0;
    long long blocks_processed = 0;
    const long long total_blocks = 1LL * NBX * NBY * NBZ;   // <-- add
    auto t_compress_start = clock::now();
    auto last_print = t_compress_start;

    for (int iz=0; iz<NBZ; ++iz){
        int tz = iz*spf.PZ;
        for (int iy=0; iy<NBY; ++iy){
            int ty = iy*spf.PY;
            for (int ix=0; ix<NBX; ++ix){
                int tx = ix*spf.PX;
                long long key = ((long long)iz<<40) | ((long long)iy<<20) | (unsigned long long)ix;
                auto it = byBlock.find(key);

                // Fallback if this block has no rows in policies.csv
                std::vector<PolicyRow> fallback;
                const std::vector<PolicyRow>* rowsPtr = nullptr;
                if (it == byBlock.end()) {
                    bool present[256]; std::fill(std::begin(present), std::end(present), false);
                    for (int z=0; z<spf.PZ; ++z){
                        size_t baseZ=(size_t)(tz+z)*spf.Y*spf.X;
                        for (int y=0; y<spf.PY; ++y){
                            size_t baseZY=baseZ + (size_t)(ty+y)*spf.X;
                            for (int x=0; x<spf.PX; ++x){
                                present[ grid[baseZY + (size_t)(tx+x)] ] = true;
                            }
                        }
                    }
                    for (int t=0; t<256; ++t) if (present[t]) {
                        PolicyRow r{};
                        r.ix=ix; r.iy=iy; r.iz=iz;
                        r.tx=tx; r.ty=ty; r.tz=tz;
                        r.label = (tag2label.count((uint8_t)t) ? tag2label[(uint8_t)t] : std::string(1,(char)t));
                        r.tag=t;
                        // conservative defaults that won’t miss coverage
                        r.band_t=2; r.z_cap=spf.PZ;
                        r.min_thick_x=1; r.min_thick_y=1; r.min_thick_z=1;
                        r.min_volume=1; r.shaved=0; r.timebox_exact=0;
                        r.seed="tall_stack_first";
                        fallback.push_back(r);
                    }
                    rowsPtr = &fallback;
                } else {
                    rowsPtr = &it->second;
                }
                const auto& rows = *rowsPtr;

                vector<OutBox> oboxes; oboxes.reserve(1024);

                for (const auto& pr : rows){
                    Policy P;
                    P.band_t = pr.band_t;
                    P.z_cap  = pr.z_cap;
                    P.min_thick_x = pr.min_thick_x;
                    P.min_thick_y = pr.min_thick_y;
                    P.min_thick_z = pr.min_thick_z;
                    P.min_volume  = pr.min_volume;
                    P.shaved = (pr.shaved!=0);
                    P.timebox_exact = (pr.timebox_exact!=0);

                    auto chosen = compress_label_in_block(grid, spslim, tx,ty,tz, (uint8_t)pr.tag, P);
                    // Convert to world coords & store
                    for (const auto& c : chosen){
                        OutBox b;
                        b.x0 = tx + c.x0; b.y0 = ty + c.y0; b.z0 = tz + c.z0;
                        b.dx = c.x1 - c.x0; b.dy = c.y1 - c.y0; b.dz = c.z1 - c.z0;
                        b.tag = c.tag;
                        oboxes.push_back(b);
                    }
                }

                // Coalesce within block
                coalesce_x(oboxes);
                coalesce_y(oboxes);
                coalesce_x(oboxes);

                // Emit
                ++blocks_processed;
                if (show_progress) {
                        auto now = clock::now();
                        // Print at most every ~200ms or at the end of a Z slab
                        bool time_hit = std::chrono::duration_cast<std::chrono::milliseconds>(now-last_print).count() >= 200;
                        bool end_of_iz = (ix == NBX-1 && iy == NBY-1);
                        if (time_hit || end_of_iz || blocks_processed==total_blocks) {
                            double pct = 100.0 * blocks_processed / std::max(1LL,total_blocks);
                            std::cerr << "\r[progress] compressing blocks "
                                        << blocks_processed << "/" << total_blocks
                                        << " (" << std::fixed << std::setprecision(1) << pct << "%)"
                                        << "  last=(" << ix << "," << iy << "," << iz << ")"
                                        << std::flush;
                            last_print = now;
                        }
                }
            }
        }
    }

    auto t_compress_end = clock::now();
    auto t_total_end = t_compress_end;
    if (show_progress) std::cerr << "\r[progress] compressing blocks "
                                 << total_blocks << "/" << total_blocks
                                 << " (100.0%)                                " << std::endl;

    auto ms = [](auto a, auto b){ return std::chrono::duration_cast<std::chrono::milliseconds>(b-a).count(); };
    long long parse_ms    = ms(t_total_start,    t_after_parse);
    long long policy_ms   = ms(t_after_parse,    t_after_policies);
    long long compress_ms = ms(t_compress_start, t_compress_end);
    long long total_ms    = ms(t_total_start,    t_total_end);

    // Throughput stats (voxels per second, lines per second)
    const long long voxels = 1LL*spf.X*spf.Y*spf.Z;
    double vps = (compress_ms>0) ? (1000.0*voxels / compress_ms) : 0.0;
    double lps = (compress_ms>0) ? (1000.0*lines_emitted / compress_ms) : 0.0;

    std::cerr << std::fixed << std::setprecision(2);
    std::cerr << "[timing] parse=" << parse_ms << " ms, "
              << "policies=" << policy_ms << " ms, "
              << "compress=" << compress_ms << " ms, "
              << "total=" << total_ms << " ms\n";
    std::cerr << "[timing] blocks=" << blocks_processed
              << " lines=" << lines_emitted
              << " voxels=" << voxels
              << " | throughput: " << vps << " vox/s, "
              << lps << " lines/s\n";
    return 0;
}

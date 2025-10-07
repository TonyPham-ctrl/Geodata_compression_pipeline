// profiler.cpp — tiny per–parent-block profiler (light metrics)
// - FM_mix (normalized entropy) per block
// - Per-label in each block: voxels, fraction, normalized runs (x,y,z), Z-slice coherence
//
// Build: clang++ -O3 -std=c++17 profiler.cpp -o profiler
// Usage: ./profiler model.txt --out-prefix stats
//
// Notes
// - Robust parser for your format (header, tag table, Z slices).
// - Memory: stores grid as bytes (Z*Y*X). 720*500*120 ~ 43.2M bytes (~41.2 MiB).

#include <iostream>
#include <fstream>
#include <vector>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <map>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <algorithm>
#include <sstream>
#include <iomanip>

using namespace std;

struct Spec { int X, Y, Z, PX, PY, PZ; };

static inline string trim(const string& s){
    size_t a=0, b=s.size();
    while (a<b && isspace((unsigned char)s[a])) ++a;
    while (b>a && isspace((unsigned char)s[b-1])) --b;
    return s.substr(a, b-a);
}

// ---------- Parsing ----------

static bool read_header(ifstream& fin, Spec& sp) {
    string line;
    if(!getline(fin, line)) return false;
    line = trim(line);
    vector<int> v;
    {
        string tok; stringstream ss(line);
        while (getline(ss, tok, ',')) {
            tok = trim(tok);
            if (!tok.empty()) v.push_back(stoi(tok));
        }
    }
    if (v.size()!=6) {
        cerr << "Bad header, expected 6 ints: " << line << "\n";
        return false;
    }
    sp = {v[0],v[1],v[2],v[3],v[4],v[5]};
    return true;
}

static bool read_tag_table(ifstream& fin, unordered_map<uint8_t,string>& tag2label, unordered_set<uint8_t>& allowed) {
    string line;
    while (true) {
        streampos pos = fin.tellg();
        if (!getline(fin, line)) { cerr << "EOF inside tag table\n"; return false; }
        // CRLF-safe strip
        while(!line.empty() && (line.back()=='\r' || line.back()=='\n')) line.pop_back();
        string s = trim(line);
        if (s.empty()) break; // blank line ends table
        size_t p = s.find(',');
        if (p==string::npos) { cerr << "Bad tag table line: " << s << "\n"; return false; }
        string t = trim(s.substr(0,p));
        string lab = trim(s.substr(p+1));
        if (t.size()!=1) { cerr << "Tag must be single char: " << t << "\n"; return false; }
        uint8_t tag = static_cast<uint8_t>(t[0]);
        if (tag2label.count(tag)) { cerr << "Duplicate tag in table: " << t << "\n"; return false; }
        tag2label[tag] = lab;
        allowed.insert(tag);
    }
    if (tag2label.empty()) { cerr << "Empty tag table\n"; return false; }
    return true;
}

static bool read_grid(ifstream& fin, const Spec& sp,
                      const unordered_set<uint8_t>& allowed,
                      vector<uint8_t>& grid)
{
    const int X=sp.X, Y=sp.Y, Z=sp.Z;
    grid.assign((size_t)X*Y*Z, 0);
    auto IDX = [&](int x,int y,int z)->size_t {
        return (size_t)z*(size_t)Y*(size_t)X + (size_t)y*(size_t)X + (size_t)x;
    };
    string row;
    for (int zz=0; zz<Z; ++zz) {
        int rows = 0;
        while (rows < Y) {
            if (!getline(fin, row)) {
                cerr << "Unexpected EOF at z="<<zz<<" row="<<rows<<"\n";
                return false;
            }
            // strip CR/LF only; keep other spaces as data would never be space unless in tags
            while(!row.empty() && (row.back()=='\r' || row.back()=='\n')) row.pop_back();
            if (row.empty()) continue; // allow blank separators
            if ((int)row.size() != X) {
                cerr << "Row length "<<row.size()<<" != X "<<X<<" at z="<<zz<<" y="<<rows<<"\n";
                return false;
            }
            // validate tags and copy
            for (int x=0; x<X; ++x) {
                uint8_t b = static_cast<uint8_t>(row[x]);
                if (!allowed.count(b)) {
                    cerr << "Unknown tag byte "<<(int)b<<" at z="<<zz<<" y="<<rows<<" x="<<x<<"\n";
                    return false;
                }
                grid[IDX(x,rows,zz)] = b;
            }
            ++rows;
        }
    }
    return true;
}

// ---------- Metrics (light) ----------

struct LabelLight {
    uint8_t tag{};
    int voxels=0;
    double frac=0.0;
    double run_x=0.0, run_y=0.0, run_z=0.0; // normalized [0,1]
    double z_coh=0.0;                       // [0,1]
};

struct BlockLight {
    int ix=0, iy=0, iz=0;
    int tx=0, ty=0, tz=0;
    double FM_mix=0.0;
    int labels_present=0;
    uint8_t dominant_tag=0;
    double dominant_frac=0.0;
    vector<LabelLight> labels; // present labels
};

static inline size_t LID(int lx,int ly,int lz,int BX,int BY){ // local index
    return (size_t)lz*(size_t)BY*(size_t)BX + (size_t)ly*(size_t)BX + (size_t)lx;
}

// average run length (in voxels) along axis, normalized by block extent.
// axis: 0=x, 1=y, 2=z (local block coordinates)
static double avg_run_norm(const vector<uint8_t>& mask, int BX,int BY,int BZ, int axis){
    long long runs=0, lenSum=0;
    if (axis==0) { // X
        for (int z=0; z<BZ; ++z)
            for (int y=0; y<BY; ++y) {
                int cur=0;
                for (int x=0; x<BX; ++x) {
                    if (mask[LID(x,y,z,BX,BY)]) ++cur;
                    else if (cur>0){ ++runs; lenSum+=cur; cur=0; }
                }
                if (cur>0){ ++runs; lenSum+=cur; }
            }
        if (runs==0) return 0.0;
        return (double)lenSum / (double)runs / (double)BX;
    } else if (axis==1) { // Y
        for (int z=0; z<BZ; ++z)
            for (int x=0; x<BX; ++x) {
                int cur=0;
                for (int y=0; y<BY; ++y) {
                    if (mask[LID(x,y,z,BX,BY)]) ++cur;
                    else if (cur>0){ ++runs; lenSum+=cur; cur=0; }
                }
                if (cur>0){ ++runs; lenSum+=cur; }
            }
        if (runs==0) return 0.0;
        return (double)lenSum / (double)runs / (double)BY;
    } else { // Z
        for (int y=0; y<BY; ++y)
            for (int x=0; x<BX; ++x) {
                int cur=0;
                for (int z=0; z<BZ; ++z) {
                    if (mask[LID(x,y,z,BX,BY)]) ++cur;
                    else if (cur>0){ ++runs; lenSum+=cur; cur=0; }
                }
                if (cur>0){ ++runs; lenSum+=cur; }
            }
        if (runs==0) return 0.0;
        return (double)lenSum / (double)runs / (double)BZ;
    }
}

// mean Jaccard between consecutive Z slices (union>0)
static double zslice_coherence(const vector<uint8_t>& mask, int BX,int BY,int BZ){
    double acc=0.0; int cnt=0;
    for (int z=0; z<BZ-1; ++z) {
        int inter=0, uni=0;
        for (int y=0; y<BY; ++y)
            for (int x=0; x<BX; ++x) {
                uint8_t a = mask[LID(x,y,z,BX,BY)];
                uint8_t b = mask[LID(x,y,z+1,BX,BY)];
                if (a|b) { ++uni; if (a&b) ++inter; }
            }
        if (uni>0) { acc += (double)inter / (double)uni; ++cnt; }
    }
    return (cnt>0) ? (acc / (double)cnt) : 0.0;
}

// entropy-based FM_mix (normalized)
static double fm_mix(const map<uint8_t,int>& counts){
    long long N=0; int K=0;
    for (auto &kv : counts) if (kv.second>0){ N+=kv.second; ++K; }
    if (N==0 || K<=1) return 0.0;
    double H=0.0;
    for (auto &kv : counts){
        int c = kv.second; if (c<=0) continue;
        double p = (double)c / (double)N;
        H -= p * log(p);
    }
    double Hmax = log((double)K);
    return (Hmax>0) ? (H/Hmax) : 0.0;
}

// ---------- Profiling per block ----------

static BlockLight profile_block_light(const vector<uint8_t>& grid, const Spec& sp,
                                      int tx,int ty,int tz,
                                      const vector<uint8_t>& present_tags_sorted)
{
    const int X=sp.X, Y=sp.Y;
    const int BX=sp.PX, BY=sp.PY, BZ=sp.PZ;
    auto IDX = [&](int x,int y,int z)->size_t {
        return (size_t)z*(size_t)Y*(size_t)X + (size_t)y*(size_t)X + (size_t)x;
    };

    // counts per tag (ordered map for deterministic csv)
    map<uint8_t,int> counts;
    for (uint8_t t: present_tags_sorted) counts[t]=0;
    for (int z=0; z<BZ; ++z){
        int gz = tz+z;
        size_t baseZ = (size_t)gz * (size_t)Y * (size_t)X;
        for (int y=0; y<BY; ++y){
            int gy = ty+y;
            size_t baseZY = baseZ + (size_t)gy*(size_t)X;
            for (int x=0; x<BX; ++x){
                uint8_t tag = grid[baseZY + (size_t)(tx+x)];
                counts[tag] += 1;
            }
        }
    }

    BlockLight bl;
    bl.tx=tx; bl.ty=ty; bl.tz=tz;
    // labels present & dominant
    int total = BX*BY*BZ;
    int maxc = -1; uint8_t dom=0; int K=0;
    for (auto &kv : counts) {
        if (kv.second>0) ++K;
        if (kv.second>maxc) { maxc=kv.second; dom=kv.first; }
    }
    bl.labels_present = K;
    bl.dominant_tag = dom;
    bl.dominant_frac = (total>0)? (double)maxc / (double)total : 0.0;
    bl.FM_mix = fm_mix(counts);

    // per-label light metrics
    for (auto &kv : counts) {
        uint8_t tag = kv.first;
        int vox = kv.second;
        if (vox==0) continue;

        // build a local mask for this tag
        vector<uint8_t> mask((size_t)BX*BY*BZ, 0);
        for (int z=0; z<BZ; ++z){
            int gz = tz+z;
            size_t baseZ = (size_t)gz * (size_t)Y * (size_t)X;
            for (int y=0; y<BY; ++y){
                int gy = ty+y;
                size_t baseZY = baseZ + (size_t)gy*(size_t)X;
                for (int x=0; x<BX; ++x){
                    uint8_t t = grid[baseZY + (size_t)(tx+x)];
                    if (t==tag) mask[LID(x,y,z,BX,BY)]=1;
                }
            }
        }

        LabelLight ll;
        ll.tag = tag;
        ll.voxels = vox;
        ll.frac = (double)vox / (double)total;
        ll.run_x = avg_run_norm(mask, BX,BY,BZ, 0);
        ll.run_y = avg_run_norm(mask, BX,BY,BZ, 1);
        ll.run_z = avg_run_norm(mask, BX,BY,BZ, 2);
        ll.z_coh = zslice_coherence(mask, BX,BY,BZ);

        bl.labels.push_back(ll);
    }

    return bl;
}

// ---------- CSV writers ----------

static void write_blocks_csv(const string& path,
                             const vector<BlockLight>& rows,
                             const unordered_map<uint8_t,string>& tag2label)
{
    ofstream f(path);
    f << "block_ix,block_iy,block_iz,tx,ty,tz,FM_mix,labels_present,dominant_label,dominant_tag,dominant_fraction\n";
    for (const auto& b : rows) {
        f << b.ix << "," << b.iy << "," << b.iz << ","
          << b.tx << "," << b.ty << "," << b.tz << ","
          << std::fixed << setprecision(12) << b.FM_mix << ","
          << b.labels_present << ","
          << (tag2label.count(b.dominant_tag)? tag2label.at(b.dominant_tag) : string(1,(char)b.dominant_tag)) << ","
          << (int)b.dominant_tag << ","
          << std::fixed << setprecision(12) << b.dominant_frac << "\n";
    }
}

static void write_labels_csv(const string& path,
                             const vector<BlockLight>& blocks,
                             const unordered_map<uint8_t,string>& tag2label)
{
    ofstream f(path);
    f << "block_ix,block_iy,block_iz,tx,ty,tz,label,tag,voxels,fraction_in_block,"
         "avg_run_x_norm,avg_run_y_norm,avg_run_z_norm,Zslice_coherence\n";
    for (const auto& b : blocks) {
        for (const auto& L : b.labels) {
            f << b.ix << "," << b.iy << "," << b.iz << ","
              << b.tx << "," << b.ty << "," << b.tz << ","
              << (tag2label.count(L.tag)? tag2label.at(L.tag) : string(1,(char)L.tag)) << ","
              << (int)L.tag << ","
              << L.voxels << ","
              << std::fixed << setprecision(12) << L.frac << ","
              << L.run_x << "," << L.run_y << "," << L.run_z << ","
              << L.z_coh << "\n";
        }
    }
}

// ---------- Main ----------

int main(int argc, char** argv){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    if (argc < 2) {
        cerr << "Usage: " << argv[0] << " model.txt [--out-prefix prefix]\n";
        return 1;
    }
    string inpath = argv[1];
    string prefix = "profile";
    for (int i=2;i<argc;++i){
        string a = argv[i];
        if (a=="--out-prefix" && i+1<argc) prefix = argv[++i];
        else { cerr << "Unknown arg: " << a << "\n"; return 1; }
    }

    ifstream fin(inpath, ios::in);
    if (!fin) { cerr << "Failed to open " << inpath << "\n"; return 1; }

    Spec sp;
    if (!read_header(fin, sp)) return 1;

    unordered_map<uint8_t,string> tag2label;
    unordered_set<uint8_t> allowed;
    if (!read_tag_table(fin, tag2label, allowed)) return 1;

    // Collect present tags in a deterministic order (by byte value)
    vector<uint8_t> tags_sorted;
    tags_sorted.reserve(tag2label.size());
    for (auto &kv : tag2label) tags_sorted.push_back(kv.first);
    sort(tags_sorted.begin(), tags_sorted.end());

    vector<uint8_t> grid;
    if (!read_grid(fin, sp, allowed, grid)) return 1;

    // Check parent divisibility (as per spec: no remainder)
    if (sp.X % sp.PX || sp.Y % sp.PY || sp.Z % sp.PZ) {
        cerr << "Parent sizes do not divide model dimensions exactly.\n";
        return 1;
    }

    int NBX = sp.X / sp.PX;
    int NBY = sp.Y / sp.PY;
    int NBZ = sp.Z / sp.PZ;

    vector<BlockLight> blocks;
    blocks.reserve((size_t)NBX*NBY*NBZ);

    for (int iz=0; iz<NBZ; ++iz){
        int tz = iz * sp.PZ;
        for (int iy=0; iy<NBY; ++iy){
            int ty = iy * sp.PY;
            for (int ix=0; ix<NBX; ++ix){
                int tx = ix * sp.PX;
                BlockLight bl = profile_block_light(grid, sp, tx,ty,tz, tags_sorted);
                bl.ix=ix; bl.iy=iy; bl.iz=iz;
                blocks.push_back(std::move(bl));
            }
        }
    }

    // Write CSVs
    string blocks_csv = prefix + "_blocks.csv";
    string labels_csv = prefix + "_labels.csv";
    write_blocks_csv(blocks_csv, blocks, tag2label);
    write_labels_csv(labels_csv, blocks, tag2label);

    cerr << "[ok] wrote " << blocks_csv << " and " << labels_csv << "\n";
    return 0;
}

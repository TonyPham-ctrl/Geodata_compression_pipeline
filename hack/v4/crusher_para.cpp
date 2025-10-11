#include <iostream>    // cin, cout, cerr
#include <vector>      // std::vector
#include <array>       // std::array
#include <string>      // std::string, std::stoi
#include <tuple>       // std::tuple
#include <sstream>     // std::stringstream
#include <algorithm>   // sort
#include <climits>     // INT_MAX
#include <cstdio>      // std::fwrite
#include <charconv>    // std::to_chars
#include <unordered_map>
#include <unordered_set>
#include <chrono>      // timing
#include <atomic>      // progress counter
#ifdef _OPENMP
  #include <omp.h>
#else
  inline int  omp_get_max_threads(){ return 1; }
  inline int  omp_get_num_threads(){ return 1; }
  inline int  omp_get_thread_num(){ return 0; }
#endif

using namespace std;

// ---- LNS + Exact set-packing solver (bitset-based) ----
struct Cand {
    int x0, x1, y0, y1, z0, z1;     // local coords inside current parent block
    int w;                          // weight = volume - 1
    std::vector<uint64_t> bits;     // bitset (voxels covered inside the block)
};

// Make a dense bitset covering PX*PY*PZ cells. Layout: z-major, then y, then x.
// idx(x,y,z) = z*(PY*PX) + y*PX + x
static inline size_t lidx(int x, int y, int z, int PX, int PY, int /*PZ*/) {
    return (size_t)z * (size_t)PY * (size_t)PX + (size_t)y * (size_t)PX + (size_t)x;
}

// OR dst |= src
static inline void or_bits(std::vector<uint64_t>& dst, const std::vector<uint64_t>& src){
    size_t n = dst.size();
    for (size_t i=0;i<n;++i) dst[i] |= src[i];
}

// (dst & src) == 0 ?
static inline bool bit_disjoint(const std::vector<uint64_t>& a, const std::vector<uint64_t>& b){
    size_t n = a.size();
    for (size_t i=0;i<n;++i) if (a[i] & b[i]) return false;
    return true;
}

struct Spec { int x,y,z,px,py,pz; };

static inline void rstrip_inplace(string &s){
    while(!s.empty()){
        char c = s.back();
        if (c==' '||c=='\t'||c=='\r'||c=='\n'||c=='\f'||c=='\v') s.pop_back();
        else break;
    }
}
static inline void trim_inplace(string &s){
    size_t b=0, e=s.size();
    while(b<e && (s[b]==' '||s[b]=='\t'||s[b]=='\r'||s[b]=='\n'||s[b]=='\f'||s[b]=='\v')) ++b;
    while(e>b && (s[e-1]==' '||s[e-1]=='\t'||s[e-1]=='\r'||s[e-1]=='\n'||s[e-1]=='\f'||s[e-1]=='\v')) --e;
    if (b==0 && e==s.size()) return;
    s.assign(s.begin()+b, s.begin()+e);
}

struct Rect2D { int x0, x1, y0, y1; };              // [x0,x1) × [y0,y1)
struct Prism3D { int x0, x1, y0, y1, z0, z1; bool touched=false; };
struct Box     { int x0, x1, y0, y1, z0, z1; unsigned char tag; };

struct PairHash {
    size_t operator()(const pair<int,int>& p) const noexcept {
        return (static_cast<size_t>(p.first) * 1000003u) ^ static_cast<size_t>(p.second);
    }
};
struct RectKey {
    int x0, x1, y0, y1;
    bool operator==(const RectKey& o) const noexcept {
        return x0==o.x0 && x1==o.x1 && y0==o.y0 && y1==o.y1;
    }
};
struct RectKeyHash {
    size_t operator()(const RectKey& k) const noexcept {
        size_t h = static_cast<size_t>(k.x0);
        h = h*1000003u ^ static_cast<size_t>(k.x1);
        h = h*1000003u ^ static_cast<size_t>(k.y0);
        h = h*1000003u ^ static_cast<size_t>(k.y1);
        return h;
    }
};

int main(){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    using clk = std::chrono::high_resolution_clock;
    auto t0 = clk::now();

    // --- Header ---
    string header;
    if (!getline(cin, header)) { cerr<<"empty input\n"; return 1; }
    rstrip_inplace(header);
    string tok; vector<int> v6;
    {
        stringstream ss(header);
        while (getline(ss, tok, ',')) { trim_inplace(tok); if(!tok.empty()) v6.push_back(stoi(tok)); }
    }
    if (v6.size()!=6) { cerr<<"bad header\n"; return 1; }
    Spec spec{v6[0],v6[1],v6[2],v6[3],v6[4],v6[5]};
    const int X=spec.x, Y=spec.y, Z=spec.z;
    const int PX=spec.px, PY=spec.py, PZ=spec.pz;

    // --- Tag -> label map (until blank line) ---
    array<string,256> labelByChar;
    for (int i=0;i<256;++i) labelByChar[i] = string(1, char(i));

    string line;
    while (getline(cin, line)){
        rstrip_inplace(line);
        if (line.empty()) break;
        auto p = line.find(',');
        if (p==string::npos) break;
        string t = line.substr(0,p), lab = line.substr(p+1);
        trim_inplace(t); trim_inplace(lab);
        if (t.size()!=1) break;
        labelByChar[(unsigned char)t[0]] = lab;
    }

    // --- Read voxel slices (robust: skip blank/whitespace lines; handle CRLF) ---
    vector<char> vox; vox.resize((size_t)X*Y*Z, '\0');
    auto IDX = [&](int x,int y,int z)->size_t { return (size_t)z*Y*X + (size_t)y*X + (size_t)x; };

    for (int zz=0; zz<Z; ++zz){
        int rows = 0;
        while (rows < Y) {
            string row;
            if (!getline(cin, row)) { cerr<<"unexpected EOF while reading slice "<<zz<<" row "<<rows<<"\n"; return 1; }
            rstrip_inplace(row);        // trims \r and whitespace
            if (row.empty()) continue;  // skip separator/blank lines
            if ((int)row.size()!=X){ cerr<<"Row len "<<row.size()<<" != x "<<X<<" at z="<<zz<<" y="<<rows<<"\n"; return 1; }
            for (int xx=0; xx<X; ++xx) vox[IDX(xx,rows,zz)] = row[xx];
            ++rows;
        }
        while (cin.peek()=='\n' || cin.peek()=='\r') { string dummy; getline(cin,dummy); }
    }

    auto t1 = clk::now(); // end parse

    // --- Parallel compression (tiling) ---
    // Prepare per-thread output buffers
    int chunks_cap = omp_get_max_threads();
    vector<string> out_chunks((size_t)chunks_cap);

    // Precompute block grid extents
    const int zBlocks = (Z + PZ - 1) / PZ;
    const int yBlocks = (Y + PY - 1) / PY;
    const int xBlocks = (X + PX - 1) / PX;
    const long long blocks_total = 1ll * zBlocks * yBlocks * xBlocks;

    // --- Progress reporting config ---
    constexpr double REPORT_FRACTION = 0.01; // 1% steps
    const long long report_every = std::max(1ll, (long long)(blocks_total * REPORT_FRACTION));
    std::atomic<long long> blocks_done{0};
    auto t_start = t1;

    // Parallel region
    #pragma omp parallel
    {
        const int tid = omp_get_thread_num();
        string &out = out_chunks[(size_t)tid];
        out.reserve(1ull<<20); // ~1MB

        auto append_int = [&](int v){
            char buf[24]; auto r = std::to_chars(buf, buf+24, v);
            out.append(buf, r.ptr);
        };
        auto append_char = [&](char c){ out.push_back(c); };
        auto append_str  = [&](const string& s){ out.append(s); };

        // Iterate over blocks in 3D; dynamic scheduling helps balance “hard” blocks
        #pragma omp for collapse(3) schedule(dynamic,1)
        for (int bz=0; bz<zBlocks; ++bz){
            for (int by=0; by<yBlocks; ++by){
                for (int bx=0; bx<xBlocks; ++bx){
                    const int tz = bz * PZ;
                    const int ty = by * PY;
                    const int tx = bx * PX;
                    const int zEnd = std::min(tz+PZ, Z);
                    const int yEnd = std::min(ty+PY, Y);
                    const int xEnd = std::min(tx+PX, X);

                    // ---------------------------------------------
                    // LNS window = current parent block
                    // ---------------------------------------------
                    array<bool,256> present{}; present.fill(false);
                    for (int zz=tz; zz<zEnd; ++zz)
                        for (int yy=ty; yy<yEnd; ++yy)
                            for (int xx=tx; xx<xEnd; ++xx)
                                present[(unsigned char)vox[(size_t)zz*Y*X + (size_t)yy*X + (size_t)xx]] = true;

                    const int PXloc = xEnd - tx, PYloc = yEnd - ty, PZloc = zEnd - tz;
                    const size_t LVOX = (size_t)PXloc * (size_t)PYloc * (size_t)PZloc;
                    const size_t W64 = (LVOX + 63) / 64;

                    vector<vector<pair<int,int>>> runs_by_row((size_t)PZloc * PYloc);
                    auto rowAt = [&](int zz,int yy)->vector<pair<int,int>>&{
                        return runs_by_row[(size_t)(zz - tz)*PYloc + (yy - ty)];
                    };

                    for (int lab=0; lab<256; ++lab) {
                        if (!present[lab]) continue;
                        const unsigned char L = (unsigned char)lab;
                        const string& label = labelByChar[L];

                        // ---------- STEP A: RLE ----------
                        for (int zz=tz; zz<zEnd; ++zz) {
                            for (int yy=ty; yy<yEnd; ++yy) {
                                auto &runs = rowAt(zz,yy);
                                runs.clear();
                                int start = -1;
                                for (int xx=tx; xx<xEnd; ++xx) {
                                    if (vox[(size_t)zz*Y*X + (size_t)yy*X + (size_t)xx] == (char)L) {
                                        if (start==-1) start = xx - tx;
                                    } else if (start!=-1) {
                                        runs.emplace_back(start, xx - tx);
                                        start = -1;
                                    }
                                }
                                if (start!=-1) runs.emplace_back(start, PXloc);
                            }
                        }

                        // ---------- STEP B: merge runs into 2D rects per z ----------
                        struct Rect2DL { int x0,x1,y0,y1; };
                        vector<vector<Rect2DL>> rects_by_z(PZloc);
                        struct PairHashL { size_t operator()(const pair<int,int>& p) const noexcept { return (size_t)p.first*1000003u ^ (size_t)p.second; } };
                        for (int zz=tz; zz<zEnd; ++zz) {
                            unordered_map<pair<int,int>, Rect2DL, PairHashL> open;
                            for (int yy=ty; yy<yEnd; ++yy) {
                                unordered_set<pair<int,int>, PairHashL> seen;
                                auto &runs = rowAt(zz,yy);
                                for (auto &seg : runs) {
                                    pair<int,int> key = {seg.first, seg.second};
                                    seen.insert(key);
                                    auto it = open.find(key);
                                    if (it==open.end()) {
                                        Rect2DL r{ seg.first, seg.second, yy - ty, yy - ty + 1 };
                                        open.emplace(key, r);
                                    } else {
                                        it->second.y1 = yy - ty + 1;
                                    }
                                }
                                vector<pair<int,int>> toErase; toErase.reserve(open.size());
                                for (auto &kv : open) if (!seen.count(kv.first)) {
                                    rects_by_z[zz - tz].push_back(kv.second);
                                    toErase.push_back(kv.first);
                                }
                                for (auto &k : toErase) open.erase(k);
                            }
                            for (auto &kv : open) rects_by_z[zz - tz].push_back(kv.second);
                        }

                        // ---------- STEP C: stack rects across z ----------
                        struct RectKeyL { int x0,x1,y0,y1; bool operator==(const RectKeyL& o) const noexcept {
                            return x0==o.x0 && x1==o.x1 && y0==o.y0 && y1==o.y1; } };
                        struct RectKeyHashL {
                            size_t operator()(const RectKeyL& k) const noexcept {
                                size_t h = (size_t)k.x0; h = h*1000003u ^ (size_t)k.x1;
                                h = h*1000003u ^ (size_t)k.y0; h = h*1000003u ^ (size_t)k.y1; return h;
                            }
                        };
                        struct Prism3DL { int x0,x1,y0,y1,z0,z1; bool touched=false; };

                        vector<Prism3DL> prisms3d;
                        {
                            unordered_map<RectKeyL, Prism3DL, RectKeyHashL> open3D;
                            for (int lz=0; lz<PZloc; ++lz) {
                                for (auto &kv : open3D) kv.second.touched = false;
                                for (const Rect2DL& r : rects_by_z[lz]) {
                                    RectKeyL k{r.x0,r.x1,r.y0,r.y1};
                                    auto it = open3D.find(k);
                                    if (it==open3D.end()) {
                                        Prism3DL p{ r.x0,r.x1,r.y0,r.y1, lz, lz+1, true };
                                        open3D.emplace(k, p);
                                    } else {
                                        it->second.z1 = lz+1;
                                        it->second.touched = true;
                                    }
                                }
                                vector<RectKeyL> toErase;
                                for (auto &kv : open3D) if (!kv.second.touched) {
                                    prisms3d.push_back(kv.second); toErase.push_back(kv.first);
                                }
                                for (auto &k : toErase) open3D.erase(k);
                            }
                            for (auto &kv : open3D) prisms3d.push_back(kv.second);
                        }

                        // ---------- STEP D: candidates ----------
                        vector<Cand> cands; cands.reserve(prisms3d.size()*2 + 256);
                        auto push_bits = [&](Cand& c){
                            c.bits.assign(W64, 0);
                            for (int zz=c.z0; zz<c.z1; ++zz)
                                for (int yy=c.y0; yy<c.y1; ++yy)
                                    for (int xx=c.x0; xx<c.x1; ++xx) {
                                        size_t id = lidx(xx,yy,zz, PXloc, PYloc, PZloc);
                                        c.bits[id>>6] |= (uint64_t)1ULL << (id & 63);
                                    }
                        };
                        for (int lz=0; lz<PZloc; ++lz) {
                            for (const auto& r : rects_by_z[lz]) {
                                int vol = (r.x1 - r.x0) * (r.y1 - r.y0);
                                if (vol <= 1) continue;
                                Cand c{ r.x0,r.x1, r.y0,r.y1, lz,lz+1, vol - 1, {} };
                                push_bits(c);
                                cands.push_back(std::move(c));
                            }
                        }
                        for (const auto& p : prisms3d) {
                            int vol = (p.x1 - p.x0) * (p.y1 - p.y0) * (p.z1 - p.z0);
                            if (vol <= 1) continue;
                            Cand c{ p.x0,p.x1, p.y0,p.y1, p.z0,p.z1, vol - 1, {} };
                            push_bits(c);
                            cands.push_back(std::move(c));
                        }

                        if (!cands.empty()) {
                            sort(cands.begin(), cands.end(), [&](const Cand& a, const Cand& b){
                                if (a.w != b.w) return a.w > b.w;
                                int va = (a.x1-a.x0)*(a.y1-a.y0)*(a.z1-a.z0);
                                int vb = (b.x1-b.x0)*(b.y1-b.y0)*(b.z1-b.z0);
                                return va > vb;
                            });
                            vector<int> prefixW(cands.size()+1, 0);
                            for (size_t i=0;i<cands.size();++i) prefixW[i+1] = prefixW[i] + cands[i].w;

                            vector<uint64_t> used(W64, 0);
                            vector<int> bestPick, curPick;
                            long long bestW = -1;

                            { // greedy seed
                                vector<uint64_t> usedG(W64,0);
                                long long wsum = 0;
                                vector<int> pickG;
                                for (int i=0; i<(int)cands.size(); ++i) {
                                    if (bit_disjoint(usedG, cands[i].bits)) {
                                        or_bits(usedG, cands[i].bits);
                                        wsum += cands[i].w;
                                        pickG.push_back(i);
                                    }
                                }
                                bestW = max(bestW, wsum);
                                bestPick = pickG;
                            }

                            std::function<void(int,long long)> dfs = [&](int idx, long long wsum){
                                if (idx == (int)cands.size()) {
                                    if (wsum > bestW) { bestW = wsum; bestPick = curPick; }
                                    return;
                                }
                                long long ub = wsum + (prefixW[(int)cands.size()] - prefixW[idx]);
                                if (ub <= bestW) return;

                                if (bit_disjoint(used, cands[idx].bits)) {
                                    auto snapshot = used;
                                    or_bits(used, cands[idx].bits);
                                    curPick.push_back(idx);
                                    dfs(idx+1, wsum + cands[idx].w);
                                    curPick.pop_back();
                                    used = std::move(snapshot);
                                }
                                dfs(idx+1, wsum);
                            };
                            dfs(0, 0);

                            vector<uint64_t> covered(W64, 0);
                            for (int id : bestPick) or_bits(covered, cands[id].bits);

                            for (int id : bestPick) {
                                const Cand& c = cands[id];
                                int gx0 = tx + c.x0, gx1 = tx + c.x1;
                                int gy0 = ty + c.y0, gy1 = ty + c.y1;
                                int gz0 = tz + c.z0, gz1 = tz + c.z1;
                                int DX = gx1 - gx0, DY = gy1 - gy0, DZ = gz1 - gz0;

                                out.reserve(out.size() + 64);
                                append_int(gx0); append_char(',');
                                append_int(gy0); append_char(',');
                                append_int(gz0); append_char(',');
                                append_int(DX);  append_char(',');
                                append_int(DY);  append_char(',');
                                append_int(DZ);  append_char(',');
                                append_str(label); append_char('\n');
                            }

                            // leftover tiling
                            vector<uint8_t> left((size_t)PXloc*PYloc*PZloc, 0);
                            for (int lz=0; lz<PZloc; ++lz)
                                for (int ly=0; ly<PYloc; ++ly)
                                    for (int lx=0; lx<PXloc; ++lx) {
                                        int gx = tx + lx, gy = ty + ly, gz = tz + lz;
                                        if (vox[(size_t)gz*Y*X + (size_t)gy*X + (size_t)gx] == (char)L) {
                                            size_t id = lidx(lx,ly,lz, PXloc, PYloc, PZloc);
                                            bool cov = (covered[id>>6] >> (id & 63)) & 1ULL;
                                            if (!cov) left[id] = 1;
                                        }
                                    }
                            vector<vector<pair<int,int>>> Lruns_by_row((size_t)PZloc * PYloc);
                            auto LrowAt = [&](int zz,int yy)->vector<pair<int,int>>&{
                                return Lruns_by_row[(size_t)zz*PYloc + (size_t)yy];
                            };
                            for (int lz=0; lz<PZloc; ++lz) {
                                for (int ly=0; ly<PYloc; ++ly) {
                                    auto &runs = LrowAt(lz,ly);
                                    runs.clear();
                                    int start = -1;
                                    for (int lx=0; lx<PXloc; ++lx) {
                                        if (left[(size_t)lz*PYloc*PXloc + (size_t)ly*PXloc + (size_t)lx]) {
                                            if (start==-1) start = lx;
                                        } else if (start!=-1) {
                                            runs.emplace_back(start, lx);
                                            start = -1;
                                        }
                                    }
                                    if (start!=-1) runs.emplace_back(start, PXloc);
                                }
                            }
                            vector<vector<Rect2D>> Lrects_by_z(PZloc);
                            for (int lz=0; lz<PZloc; ++lz) {
                                unordered_map<pair<int,int>, Rect2D, PairHash> open;
                                for (int ly=0; ly<PYloc; ++ly) {
                                    unordered_set<pair<int,int>, PairHash> seen;
                                    auto &runs = LrowAt(lz,ly);
                                    for (auto &seg : runs) {
                                        pair<int,int> key = {seg.first, seg.second};
                                        seen.insert(key);
                                        auto it = open.find(key);
                                        if (it==open.end()) {
                                            Rect2D r{ seg.first, seg.second, ly, ly+1 };
                                            open.emplace(key, r);
                                        } else {
                                            it->second.y1 = ly+1;
                                        }
                                    }
                                    vector<pair<int,int>> er;
                                    for (auto &kv : open) if (!seen.count(kv.first)) {
                                        Lrects_by_z[lz].push_back(kv.second); er.push_back(kv.first);
                                    }
                                    for (auto &k : er) open.erase(k);
                                }
                                for (auto &kv : open) Lrects_by_z[lz].push_back(kv.second);
                            }
                            {
                                unordered_map<RectKey, Prism3D, RectKeyHash> open3D;
                                for (int lz=0; lz<PZloc; ++lz) {
                                    for (auto &kv : open3D) kv.second.touched = false;
                                    for (const Rect2D& r : Lrects_by_z[lz]) {
                                        RectKey k{r.x0,r.x1,r.y0,r.y1};
                                        auto it = open3D.find(k);
                                        if (it==open3D.end()) {
                                            Prism3D p{ r.x0,r.x1,r.y0,r.y1, lz, lz+1, true };
                                            open3D.emplace(k, p);
                                        } else { it->second.z1 = lz+1; it->second.touched = true; }
                                    }
                                    vector<RectKey> er;
                                    for (auto &kv : open3D) if (!kv.second.touched) {
                                        const auto& p = kv.second;
                                        int gx0 = tx + p.x0, gx1 = tx + p.x1;
                                        int gy0 = ty + p.y0, gy1 = ty + p.y1;
                                        int gz0 = tz + p.z0, gz1 = tz + p.z1;
                                        int DX = gx1 - gx0, DY = gy1 - gy0, DZ = gz1 - gz0;

                                        append_int(gx0); append_char(',');
                                        append_int(gy0); append_char(',');
                                        append_int(gz0); append_char(',');
                                        append_int(DX);  append_char(',');
                                        append_int(DY);  append_char(',');
                                        append_int(DZ);  append_char(',');
                                        append_str(label); append_char('\n');
                                        er.push_back(kv.first);
                                    }
                                    for (auto &k : er) open3D.erase(k);
                                }
                                for (auto &kv : open3D) {
                                    const auto& p = kv.second;
                                    int gx0 = tx + p.x0, gx1 = tx + p.x1;
                                    int gy0 = ty + p.y0, gy1 = ty + p.y1;
                                    int gz0 = tz + p.z0, gz1 = tz + p.z1;
                                    int DX = gx1 - gx0, DY = gy1 - gy0, DZ = gz1 - gz0;

                                    append_int(gx0); append_char(',');
                                    append_int(gy0); append_char(',');
                                    append_int(gz0); append_char(',');
                                    append_int(DX);  append_char(',');
                                    append_int(DY);  append_char(',');
                                    append_int(DZ);  append_char(',');
                                    append_str(label); append_char('\n');
                                }
                            }
                        } // if cands
                    } // per-label

                    // --- progress update (after finishing this block) ---
                    long long done = blocks_done.fetch_add(1, std::memory_order_relaxed) + 1;
                    if (done % report_every == 0 || done == blocks_total) {
                        auto now = clk::now();
                        double elapsed = std::chrono::duration<double>(now - t_start).count();
                        double pct = 100.0 * double(done) / double(blocks_total);
                        double eta = (done>0) ? elapsed * (double(blocks_total)/double(done) - 1.0) : 0.0;
                        #pragma omp critical(progress_print)
                        {
                            // re-check inside critical to avoid bursty prints
                            static long long last_reported = -1;
                            if (done > last_reported) {
                                last_reported = done;
                                std::cerr.setf(std::ios::fixed);
                                std::cerr.precision(1);
                                std::cerr << "[progress] " << pct << "%  (" << done << "/" << blocks_total
                                          << ")  elapsed=" << elapsed << "s  ETA~" << eta << "s\n";
                                std::cerr.unsetf(std::ios::fixed);
                            }
                        }
                    }
                } // bx
            } // by
        } // bz
    } // parallel

    // Concatenate per-thread outputs once
    string out;
    {
        size_t totalReserve = 0;
        for (auto &s : out_chunks) totalReserve += s.size();
        out.reserve(totalReserve);
        for (auto &s : out_chunks) out.append(s);
    }

    // Write
    fwrite(out.data(), 1, out.size(), stdout);

    auto t2 = clk::now(); // end compress
    using ms = std::chrono::milliseconds;
    auto parse_ms    = std::chrono::duration_cast<ms>(t1 - t0).count();
    auto compress_ms = std::chrono::duration_cast<ms>(t2 - t1).count();
    auto total_ms    = std::chrono::duration_cast<ms>(t2 - t0).count();
    std::cerr << "[timing] parse=" << parse_ms
              << " ms, compress=" << compress_ms
              << " ms, total=" << total_ms << " ms\n";
    return 0;
}
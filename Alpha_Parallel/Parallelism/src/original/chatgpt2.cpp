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
#include <charconv>   // NEW: for to_chars

using namespace std;

// ───────────────────────── Common structs ─────────────────────────
struct SpecFull { int X,Y,Z,PX,PY,PZ; };
struct Spec { int X,Y,Z,PX,PY,PZ; };

// NEW: global out-box we’ll coalesce later
struct OutBox {
    int x0,y0,z0, dx,dy,dz;
    uint8_t tag;             // raw tag (faster to store than label string)
};

// ───────────────────────── Helpers ─────────────────────────
static inline string trim(const string& s){
    size_t a=0,b=s.size();
    while (a<b && isspace((unsigned char)s[a])) ++a;
    while (b>a && isspace((unsigned char)s[b-1])) --b;
    return s.substr(a,b-a);
}

// ───────────────────────── CLI tuning ─────────────────────────
struct Tuning {
    int min_volume = 2;
    int min_tx = 1, min_ty=1, min_tz=1;
    int z_cap = 0; // 0 = unlimited; >0 split prisms to chunks <= z_cap
    int timebox_ms = 120;
    int max_nodes = 120000;
    bool progress = true;
    uint32_t seed = 42;
    string coalesce = "xyz";  // NEW: none|xy|xyz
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
        else if (a=="--coalesce") T.coalesce = need("--coalesce");                 // NEW

        // policy aliases
        else if (a=="--min_volume_easy") { int v = stoi(need("--min_volume_easy")); T.min_volume = min(T.min_volume, v); }
        else if (a=="--min_volume_hard") { int v = stoi(need("--min_volume_hard")); T.min_volume = min(T.min_volume, v); }
        else if (a=="--timebox_exact_mix") { double mix = stod(need("--timebox_exact_mix")); mix = max(0.0,min(1.0,mix)); T.timebox_ms = 20 + int(lround(mix*180.0)); }
        else if (a=="--band_t_easy" || a=="--band_t_hard" || a=="--run_thick_t" || a=="--fm_mix_t" || a=="--zcoh_full" || a=="--zcoh_cap4") {
            (void)need(argv[i]);
            warn_ignored_once(T, a);
        } else {
            cerr<<"Unknown arg: "<<a<<"\n";
            return false;
        }
    }
    if (modelPath.empty()){
        cerr<<"Usage: "<<argv[0]<<" --model model.txt [params...] [--coalesce none|xy|xyz] > out.csv\n";
        return false;
    }
    // clamp
    T.min_volume = max(1, T.min_volume);
    T.min_tx = max(1, T.min_tx);
    T.min_ty = max(1, T.min_ty);
    T.min_tz = max(1, T.min_tz);
    T.timebox_ms = max(1, T.timebox_ms);
    T.max_nodes = max(1000, T.max_nodes);
    if (T.coalesce!="none" && T.coalesce!="xy" && T.coalesce!="xyz") {
        cerr << "[warn] --coalesce must be none|xy|xyz; using xyz\n";
        T.coalesce = "xyz";
    }
    return true;
}

// ───────────────────────── model parsing ─────────────────────────
static bool read_header(ifstream& fin, SpecFull& sp){
    string line; if(!getline(fin,line)) return false;
    line = trim(line);
    vector<int> v; { string tok; stringstream ss(line);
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
            it->second = lab;
        } else {
            tag2label[tag]=lab;
            allowed.insert(tag);
        }
    }
    return true;
}

static bool read_grid(ifstream& fin, const SpecFull& sp,
                      const unordered_set<uint8_t>& allowed,
                      vector<uint8_t>& grid, bool progress=false)
{
    grid.assign((size_t)sp.X*sp.Y*sp.Z, 0);
    auto IDX = [&](int x,int y,int z)->size_t{
        return (size_t)z*(size_t)sp.Y*(size_t)sp.X + (size_t)y*(size_t)sp.X + (size_t)x;
    };
    string row;
    auto last = std::chrono::steady_clock::now();
    const int z_step = std::max(1, sp.Z/16);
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
                            << sp.Z << "/" << sp.Z << " (100.0%) \n";
    return true;
}

// ───────────────────────── bit utils ─────────────────────────
static inline size_t lidx(int x,int y,int z,int PX,int PY){ return (size_t)z*PY*PX + (size_t)y*PX + (size_t)x; }
static inline void or_bits(vector<uint64_t>& dst, const vector<uint64_t>& src){ for (size_t i=0;i<dst.size();++i) dst[i]|=src[i]; }
static inline bool bit_disjoint(const vector<uint64_t>& a, const vector<uint64_t>& b){
    for (size_t i=0;i<a.size();++i) if (a[i] & b[i]) return false; return true;
}

// ───────────────────────── Global coalescers (NEW) ─────────────────────────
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

static void coalesce_z(vector<OutBox>& v){
    sort(v.begin(), v.end(), [](const OutBox& a, const OutBox& b){
        if (a.tag!=b.tag) return a.tag<b.tag;
        if (a.x0!=b.x0) return a.x0<b.x0;
        if (a.dx!=b.dx) return a.dx<b.dx;
        if (a.y0!=b.y0) return a.y0<b.y0;
        if (a.dy!=b.dy) return a.dy<b.dy;
        if (a.z0!=b.z0) return a.z0<b.z0;
        return a.dz<b.dz;
    });
    vector<OutBox> out; out.reserve(v.size());
    for (const auto& b : v){
        if (!out.empty()){
            auto &L = out.back();
            if (L.tag==b.tag && L.x0==b.x0 && L.dx==b.dx && L.y0==b.y0 && L.dy==b.dy && (L.z0+L.dz)==b.z0){
                L.dz += b.dz; continue;
            }
        }
        out.push_back(b);
    }
    v.swap(out);
}

// ───────────────────────── per-block processor ─────────────────────────
struct R2 { int x0,x1,y0,y1; };
struct RectKey { int x0,x1,y0,y1; bool operator==(const RectKey& o) const noexcept {
    return x0==o.x0 && x1==o.x1 && y0==o.y0 && y1==o.y1; } };
struct RectKeyHash { size_t operator()(const RectKey& k) const noexcept {
    size_t h=(size_t)k.x0; h=h*1000003u ^ (size_t)k.x1; h=h*1000003u ^ (size_t)k.y0; h=h*1000003u ^ (size_t)k.y1; return h; } };
struct P3 { int x0,x1,y0,y1,z0,z1; bool touched=false; };

static string label_of(uint8_t tag, const unordered_map<uint8_t,string>& tag2label){
    auto it = tag2label.find(tag);
    if (it!=tag2label.end()) return it->second;
    return string(1, (char)tag);
}

string process_block(int ix, int iy, int iz, const SpecFull& spf, const vector<uint8_t>& grid,
                     const unordered_map<uint8_t,string>& tag2label, const Tuning& T,
                     atomic<long long>& blocks_processed, /*unused lines counter removed*/,
                     chrono::steady_clock::time_point& last_print, long long total_blocks,
                     chrono::steady_clock::time_point& t_start_timebox,
                     vector<OutBox>& outBoxes)                 // NEW: emit structured boxes
{
    auto block_start = chrono::steady_clock::now();
    int tx = ix * spf.PX, ty = iy * spf.PY, tz = iz * spf.PZ;

    auto IDX = [&](int x,int y,int z)->size_t{
        return (size_t)z*(size_t)spf.Y*(size_t)spf.X + (size_t)y*(size_t)spf.X + (size_t)x;
    };

    array<bool,256> present{}; present.fill(false);
    for (int zz=0; zz<spf.PZ; ++zz){
        size_t baseZ=(size_t)(tz+zz)*spf.Y*spf.X;
        for (int yy=0; yy<spf.PY; ++yy){
            size_t baseZY = baseZ + (size_t)(ty+yy)*spf.X;
            for (int xx=0; xx<spf.PX; ++xx)
                present[ grid[baseZY + (size_t)(tx+xx)] ] = true;
        }
    }

    const int PXloc=spf.PX, PYloc=spf.PY, PZloc=spf.PZ;
    const size_t LVOX=(size_t)PXloc*PYloc*PZloc, W64=(LVOX+63)/64;

    vector<vector<pair<int,int>>> runs_by_row((size_t)PZloc*PYloc);
    auto rowAt = [&](int lz,int ly)->vector<pair<int,int>>&{
        return runs_by_row[(size_t)lz*PYloc + (size_t)ly];
    };

    for (int lab=0; lab<256; ++lab){
        if (!present[lab]) continue;
        const uint8_t L = (uint8_t)lab;

        // ---------- RLE along X per (z,y) ----------
        for (int lz=0; lz<PZloc; ++lz){
            for (int ly=0; ly<PYloc; ++ly){
                auto& runs = rowAt(lz,ly);
                runs.clear();
                int start=-1;
                for (int lx=0; lx<PXloc; ++lx){
                    if (grid[IDX(tx+lx, ty+ly, tz+lz)] == L){
                        if (start==-1) start=lx;
                    } else if (start!=-1){
                        runs.emplace_back(start, lx);
                        start=-1;
                    }
                }
                if (start!=-1) runs.emplace_back(start, PXloc);
            }
        }

        // ---------- y-merge per z -> 2D rects ----------
        vector<vector<R2>> rects_by_z(PZloc);
        struct PHash { size_t operator()(const pair<int,int>& p) const noexcept {
            return (size_t)p.first*1000003u ^ (size_t)p.second; } };
        for (int lz=0; lz<PZloc; ++lz){
            unordered_map<pair<int,int>, R2, PHash> open;
            for (int ly=0; ly<PYloc; ++ly){
                unordered_set<pair<int,int>, PHash> seen;
                auto& runs = rowAt(lz,ly);
                for (auto& seg : runs){
                    pair<int,int> key{seg.first, seg.second};
                    seen.insert(key);
                    auto it=open.find(key);
                    if (it==open.end()){
                        open.emplace(key, R2{seg.first, seg.second, ly, ly+1});
                    }else{
                        it->second.y1 = ly+1;
                    }
                }
                vector<pair<int,int>> er;
                for (auto& kv: open) if (!seen.count(kv.first)){
                    rects_by_z[lz].push_back(kv.second); er.push_back(kv.first);
                }
                for (auto& k: er) open.erase(k);
            }
            for (auto& kv: open) rects_by_z[lz].push_back(kv.second);
        }

        // ---------- stack identical rects over z ----------
        vector<P3> prisms;
        {
            unordered_map<RectKey, P3, RectKeyHash> open3D;
            for (int lz=0; lz<PZloc; ++lz){
                for (auto& kv: open3D) kv.second.touched=false;
                for (const auto& r : rects_by_z[lz]){
                    RectKey k{r.x0,r.x1,r.y0,r.y1};
                    auto it=open3D.find(k);
                    if (it==open3D.end()) open3D.emplace(k, P3{r.x0,r.x1,r.y0,r.y1,lz,lz+1,true});
                    else { it->second.z1=lz+1; it->second.touched=true; }
                }
                vector<RectKey> er;
                for (auto& kv: open3D) if (!kv.second.touched){ prisms.push_back(kv.second); er.push_back(kv.first); }
                for (auto& k: er) open3D.erase(k);
            }
            for (auto& kv: open3D) prisms.push_back(kv.second);
        }

        // ---------- candidate pool ----------
        struct Cand { int x0,x1,y0,y1,z0,z1; int w; vector<uint64_t> bits; };
        vector<Cand> cands; cands.reserve(prisms.size()*2 + 256);
        auto push_bits = [&](Cand& c){
            c.bits.assign(W64, 0);
            for (int z= c.z0; z<c.z1; ++z)
                for (int y= c.y0; y<c.y1; ++y)
                    for (int x= c.x0; x<c.x1; ++x){
                        size_t id = lidx(x,y,z, PXloc, PYloc);
                        c.bits[id>>6] |= (uint64_t)1ULL << (id & 63);
                    }
        };
        auto accept_dims = [&](int dx,int dy,int dz)->bool{
            return dx>=T.min_tx && dy>=T.min_ty && dz>=T.min_tz;
        };

        // per-Z rectangles (dz=1)
        if (T.min_tz <= 1){
            for (int lz=0; lz<PZloc; ++lz){
                for (const auto& r: rects_by_z[lz]){
                    int dx=r.x1-r.x0, dy=r.y1-r.y0, dz=1;
                    int vol = dx*dy*dz;
                    if (vol < T.min_volume) continue;
                    if (!accept_dims(dx,dy,dz)) continue;
                    Cand c{r.x0,r.x1,r.y0,r.y1,lz,lz+1, vol-1,{}};
                    push_bits(c);
                    cands.push_back(std::move(c));
                }
            }
        }
        // stacked prisms (z_cap)
        for (const auto& p: prisms){
            int dx=p.x1-p.x0, dy=p.y1-p.y0, dz=p.z1-p.z0;
            if (T.z_cap>0 && dz>T.z_cap){
                for (int z0=p.z0; z0<p.z1; z0+=T.z_cap){
                    int z1 = min(z0+T.z_cap, p.z1);
                    int dzc = z1 - z0;
                    int vol = dx*dy*dzc;
                    if (vol < T.min_volume) continue;
                    if (!accept_dims(dx,dy,dzc)) continue;
                    Cand c{p.x0,p.x1,p.y0,p.y1,z0,z1, vol-1,{}};
                    push_bits(c);
                    cands.push_back(std::move(c));
                }
            }else{
                int vol = dx*dy*dz;
                if (vol < T.min_volume) continue;
                if (!accept_dims(dx,dy,dz)) continue;
                Cand c{p.x0,p.x1,p.y0,p.y1,p.z0,p.z1, vol-1,{}};
                push_bits(c);
                cands.push_back(std::move(c));
            }
        }

        sort(cands.begin(), cands.end(), [&](const Cand& a, const Cand& b){
            if (a.w != b.w) return a.w > b.w;
            int va=(a.x1-a.x0)*(a.y1-a.y0)*(a.z1-a.z0);
            int vb=(b.x1-b.x0)*(b.y1-b.y0)*(b.z1-b.z0);
            return va>vb;
        });

        vector<int> pref(cands.size()+1,0);
        for (size_t i=0;i<cands.size();++i) pref[i+1]=pref[i]+cands[i].w;

        // greedy lower bound
        vector<uint64_t> usedG(W64,0);
        long long bestW = -1, wsumG=0;
        vector<int> bestPick, curPick, pickG;
        for (int i=0;i<(int)cands.size();++i){
            if (bit_disjoint(usedG, cands[i].bits)){
                or_bits(usedG, cands[i].bits);
                wsumG += cands[i].w;
                pickG.push_back(i);
            }
        }
        bestW = max(bestW, wsumG);
        bestPick = pickG;

        // exact DFS with timebox + node limit
        vector<uint64_t> used(W64,0);
        long long nodes=0;
        t_start_timebox = chrono::steady_clock::now();
        function<void(int,long long)> dfs = [&](int idx, long long acc){
            if (nodes++ >= T.max_nodes) return;
            if ((int)cands.size()==idx){
                if (acc>bestW){ bestW=acc; bestPick=curPick; }
                return;
            }
            auto now = chrono::steady_clock::now();
            if (chrono::duration_cast<chrono::milliseconds>(now - t_start_timebox).count() > T.timebox_ms) return;

            long long ub = acc + (pref[(int)cands.size()] - pref[idx]);
            if (ub <= bestW) return;

            if (bit_disjoint(used, cands[idx].bits)){
                auto snap = used;
                or_bits(used, cands[idx].bits);
                curPick.push_back(idx);
                dfs(idx+1, acc + cands[idx].w);
                curPick.pop_back();
                used = std::move(snap);
            }
            dfs(idx+1, acc);
        };
        dfs(0, 0);

        // covered mask
        vector<uint64_t> covered(W64,0);
        for (int id: bestPick) or_bits(covered, cands[id].bits);

        // emit chosen prisms as OutBox
        for (int id: bestPick){
            const auto& c = cands[id];
            outBoxes.push_back(OutBox{
                tx + c.x0, ty + c.y0, tz + c.z0,
                c.x1 - c.x0, c.y1 - c.y0, c.z1 - c.z0,
                L
            });
        }

        // leftover tiling
        vector<uint8_t> left(LVOX, 0);
        for (int lz=0; lz<PZloc; ++lz){
            for (int ly=0; ly<PYloc; ++ly){
                for (int lx=0; lx<PXloc; ++lx){
                    if (grid[IDX(tx+lx,ty+ly,tz+lz)]==L){
                        size_t id = lidx(lx,ly,lz,PXloc,PYloc);
                        bool cov = (covered[id>>6] >> (id&63)) & 1ULL;
                        if (!cov) left[id]=1;
                    }
                }
            }
        }

        vector<vector<pair<int,int>>> Lruns_by_row((size_t)PZloc*PYloc);
        auto LrowAt = [&](int lz,int ly)->vector<pair<int,int>>&{
            return Lruns_by_row[(size_t)lz*PYloc + (size_t)ly];
        };
        for (int lz=0; lz<PZloc; ++lz){
            for (int ly=0; ly<PYloc; ++ly){
                auto& runs=LrowAt(lz,ly);
                runs.clear();
                int s=-1;
                for (int lx=0; lx<PXloc; ++lx){
                    if (left[lidx(lx,ly,lz,PXloc,PYloc)]){
                        if (s==-1) s=lx;
                    } else if (s!=-1){
                        runs.emplace_back(s,lx); s=-1;
                    }
                }
                if (s!=-1) runs.emplace_back(s,PXloc);
            }
        }
        vector<vector<R2>> Lrects_by_z(PZloc);
        struct PHash2 { size_t operator()(const pair<int,int>& p) const noexcept {
            return (size_t)p.first*1000003u ^ (size_t)p.second; } };
        for (int lz=0; lz<PZloc; ++lz){
            unordered_map<pair<int,int>, R2, PHash2> open;
            for (int ly=0; ly<PYloc; ++ly){
                unordered_set<pair<int,int>, PHash2> seen;
                auto& runs=LrowAt(lz,ly);
                for (auto& seg:runs){
                    pair<int,int> key{seg.first,seg.second};
                    seen.insert(key);
                    auto it=open.find(key);
                    if (it==open.end()) open.emplace(key, R2{seg.first,seg.second,ly,ly+1});
                    else it->second.y1=ly+1;
                }
                vector<pair<int,int>> er;
                for (auto& kv: open) if (!seen.count(kv.first)){
                    Lrects_by_z[lz].push_back(kv.second); er.push_back(kv.first);
                }
                for (auto& k: er) open.erase(k);
            }
            for (auto& kv: open) Lrects_by_z[lz].push_back(kv.second);
        }
        {
            unordered_map<RectKey, P3, RectKeyHash> open3D;
            for (int lz=0; lz<PZloc; ++lz){
                for (auto& kv: open3D) kv.second.touched=false;
                for (const auto& r: Lrects_by_z[lz]){
                    RectKey k{r.x0,r.x1,r.y0,r.y1};
                    auto it=open3D.find(k);
                    if (it==open3D.end()) open3D.emplace(k, P3{r.x0,r.x1,r.y0,r.y1,lz,lz+1,true});
                    else { it->second.z1=lz+1; it->second.touched=true; }
                }
                vector<RectKey> er;
                for (auto& kv: open3D) if (!kv.second.touched){
                    const auto& p=kv.second;
                    outBoxes.push_back(OutBox{
                        tx + p.x0, ty + p.y0, tz + p.z0,
                        p.x1 - p.x0, p.y1 - p.y0, p.z1 - p.z0,
                        L
                    });
                    er.push_back(kv.first);
                }
                for (auto& k: er) open3D.erase(k);
            }
            for (auto& kv: open3D){
                const auto& p=kv.second;
                outBoxes.push_back(OutBox{
                    tx + p.x0, ty + p.y0, tz + p.z0,
                    p.x1 - p.x0, p.y1 - p.y0, p.z1 - p.z0,
                    L
                });
            }
        }
    } // per label

    // progress printing
    auto block_end = chrono::steady_clock::now();
    long long block_ms = chrono::duration_cast<chrono::milliseconds>(block_end - block_start).count();
    long long current_blocks = blocks_processed.fetch_add(1) + 1;
    if (T.progress){
        auto now = chrono::steady_clock::now();
        static std::mutex mtx; // protect last_print + stderr formatting
        if (chrono::duration_cast<chrono::milliseconds>(now - last_print).count() >= 200
            || current_blocks == total_blocks)
        {
            double pct = 100.0 * current_blocks / max(1LL, total_blocks);
            lock_guard<std::mutex> lk(mtx);
            cerr << "\r[progress] compressing blocks "
                 << current_blocks << "/" << total_blocks
                 << " (" << fixed << setprecision(1) << pct << "%)"
                 << " last=(" << ix << "," << iy << "," << iz << ")"
                 << " | block time: " << block_ms << " ms" << flush;
            last_print = now;
        }
    }
    return {}; // string no longer used
}

// ───────────────────────── main ─────────────────────────
int main(int argc, char** argv){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    using clock = std::chrono::steady_clock;
    auto t0 = clock::now();

    string modelPath;
    Tuning T;
    if (!parse_args(argc, argv, modelPath, T)) return 1;
    std::mt19937 rng(T.seed);

    ifstream fin(modelPath);
    if(!fin){ cerr<<"[error] cannot open model "<<modelPath<<"\n"; return 1; }

    SpecFull spf;
    if (!read_header(fin, spf)) return 1;

    unordered_map<uint8_t,string> tag2label;
    unordered_set<uint8_t> allowed;
    if (!read_tag_table(fin, tag2label, allowed)) return 1;

    vector<uint8_t> grid;
    if (!read_grid(fin, spf, allowed, grid, T.progress)) return 1;

    auto t_parse = clock::now();

    if (spf.X%spf.PX || spf.Y%spf.PY || spf.Z%spf.PZ){
        cerr<<"[error] parent size not dividing dimensions exactly\n"; return 1;
    }

    const int NBX = spf.X/spf.PX, NBY = spf.Y/spf.PY, NBZ = spf.Z/spf.PZ;
    const long long total_blocks = 1LL*NBX*NBY*NBZ;

    int num_threads = omp_get_max_threads();
    vector<vector<OutBox>> thread_boxes(num_threads);    // NEW: per-thread boxes

    atomic<long long> blocks_processed{0};
    auto t_comp_start = clock::now();
    auto last_print = t_comp_start;
    clock::time_point t_start_timebox; // per block

    #pragma omp parallel private(t_start_timebox)
    {
        int tid = omp_get_thread_num();
        auto &myBoxes = thread_boxes[tid];
        myBoxes.reserve(8192); // reserve some

        #pragma omp for collapse(3) schedule(dynamic)
        for (int iz=0; iz<NBZ; ++iz){
            for (int iy=0; iy<NBY; ++iy){
                for (int ix=0; ix<NBX; ++ix){
                    process_block(ix, iy, iz, spf, grid, tag2label, T,
                                  blocks_processed,
                                  last_print, total_blocks, t_start_time
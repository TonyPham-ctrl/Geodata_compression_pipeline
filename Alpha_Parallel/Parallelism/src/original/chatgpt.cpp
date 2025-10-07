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
#include <thread>
#include <atomic>

#ifdef _OPENMP
  #include <omp.h>
#endif

// compressor.cpp — LNS + Exact set-packing compressor with tunable knobs, parallel per parent-block.
// Build (GCC/MSYS/Linux): g++ -O3 -std=gnu++17 -march=native -fopenmp -o compressor compressor.cpp
// Usage: ./compressor --model model.txt [params...] [--threads N] > compressed.csv
// Output lines: x,y,z,dx,dy,dz,label

using namespace std;

struct SpecFull { int X,Y,Z,PX,PY,PZ; };
struct Spec     { int X,Y,Z,PX,PY,PZ; };

static inline string trim(const string& s){
    size_t a=0,b=s.size();
    while (a<b && isspace((unsigned char)s[a])) ++a;
    while (b>a && isspace((unsigned char)s[b-1])) --b;
    return s.substr(a,b-a);
}

// ---------------- CLI tuning ----------------
struct Tuning {
    int min_volume   = 2;
    int min_tx       = 1, min_ty=1, min_tz=1;
    int z_cap        = 0;       // 0 = unlimited; >0 means split prisms to chunks <= z_cap
    int timebox_ms   = 120;
    int max_nodes    = 120000;
    bool progress    = true;
    uint32_t seed    = 42;
    int threads      = 0;       // 0 = auto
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
        else if (a=="--min-volume")      T.min_volume = stoi(need("--min-volume"));
        else if (a=="--min-thick-x")     T.min_tx     = stoi(need("--min-thick-x"));
        else if (a=="--min-thick-y")     T.min_ty     = stoi(need("--min-thick-y"));
        else if (a=="--min-thick-z")     T.min_tz     = stoi(need("--min-thick-z"));
        else if (a=="--z-cap")           T.z_cap      = stoi(need("--z-cap"));
        else if (a=="--timebox-ms")      T.timebox_ms = stoi(need("--timebox-ms"));
        else if (a=="--max-nodes")       T.max_nodes  = stoi(need("--max-nodes"));
        else if (a=="--seed")            T.seed       = (uint32_t)stoul(need("--seed"));
        else if (a=="--threads")         T.threads    = stoi(need("--threads"));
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
            T.timebox_ms = 20 + int(lround(mix * 180.0)); // 20..200 ms
        } else if (a=="--band_t_easy" || a=="--band_t_hard" ||
                   a=="--run_thick_t" || a=="--fm_mix_t" ||
                   a=="--zcoh_full"   || a=="--zcoh_cap4") {
            (void)need(argv[i]); // consume value
            warn_ignored_once(T, a);
        } else {
            cerr<<"Unknown arg: "<<a<<"\n";
            return false;
        }
    }
    if (modelPath.empty()){
        cerr<<"Usage: "<<argv[0]<<" --model model.txt [params...] [--threads N] > out.csv\n";
        return false;
    }
    // clamp
    T.min_volume = max(1, T.min_volume);
    T.min_tx = max(1, T.min_tx);
    T.min_ty = max(1, T.min_ty);
    T.min_tz = max(1, T.min_tz);
    T.timebox_ms = max(1, T.timebox_ms);
    T.max_nodes  = max(1000, T.max_nodes);
    T.threads    = max(0, T.threads);
    return true;
}

// -------------- model parsing ---------------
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
                            << sp.Z << "/" << sp.Z << " (100.0%)                     \n";
    return true;
}

// -------------- bit utils --------------
static inline size_t lidx(int x,int y,int z,int PX,int PY){ return (size_t)z*PY*PX + (size_t)y*PX + (size_t)x; }
static inline void or_bits(vector<uint64_t>& dst, const vector<uint64_t>& src){ for (size_t i=0;i<dst.size();++i) dst[i]|=src[i]; }
static inline bool bit_disjoint(const vector<uint64_t>& a, const vector<uint64_t>& b){
    for (size_t i=0;i<a.size();++i) if (a[i] & b[i]) return false; return true;
}

// -------------- compressor --------------
struct Cand {
    int x0,x1,y0,y1,z0,z1; // local coords in parent
    int w;                 // weight = volume - 1
    vector<uint64_t> bits; // coverage
};

// ---- per-block kernel (as a lambda so we can call from any thread) ----
struct BlockResult {
    string out;
    long long lines = 0;
};

int main(int argc, char** argv){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    using clock = std::chrono::steady_clock;
    auto t0 = clock::now();

    string modelPath;
    Tuning T;
    if (!parse_args(argc, argv, modelPath, T)) return 1;
    std::mt19937 rng(T.seed); // (not currently used; kept for future stochastic components)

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

    auto IDX = [&](int x,int y,int z)->size_t{
        return (size_t)z*(size_t)spf.Y*(size_t)spf.X + (size_t)y*(size_t)spf.X + (size_t)x;
    };

    // choose thread count
    int threads =
        (T.threads>0) ? T.threads :
        #ifdef _OPENMP
            omp_get_max_threads();
        #else
            1;
        #endif
    threads = max(1, threads);

    // per-thread outputs
    vector<string> out_by_thread(threads);
    vector<long long> lines_by_thread(threads, 0);

    // progress printer thread
    std::atomic<long long> blocks_done{0};
    std::thread prog;
    std::atomic<bool> stop_prog{false};
    if (T.progress){
        prog = std::thread([&](){
            auto last = clock::now();
            while (!stop_prog.load()){
                auto now = clock::now();
                if (std::chrono::duration_cast<std::chrono::milliseconds>(now-last).count() >= 250){
                    double pct = 100.0 * blocks_done.load() / std::max(1LL, total_blocks);
                    cerr << "\r[progress] compressing blocks "
                         << blocks_done << "/" << total_blocks
                         << " (" << fixed << setprecision(1) << pct << "%)" << flush;
                    last = now;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(50));
            }
            // final line
            double pct = 100.0 * blocks_done.load() / std::max(1LL, total_blocks);
            cerr << "\r[progress] compressing blocks "
                 << blocks_done << "/" << total_blocks
                 << " (" << fixed << setprecision(1) << pct << "%)                     \n";
        });
    }

    auto t_comp_start = clock::now();

    // ---------- PARALLEL REGION ----------
    #ifdef _OPENMP
    #pragma omp parallel num_threads(threads)
    #endif
    {
        #ifdef _OPENMP
        int tid = omp_get_thread_num();
        #else
        int tid = 0;
        #endif

        string& out = out_by_thread[tid];
        long long& lines_emitted = lines_by_thread[tid];

        auto append_int = [&](int v){ char buf[24]; auto r=to_chars(buf, buf+24, v); out.append(buf, r.ptr); };
        auto append_char=[&](char c){ out.push_back(c); };
        auto append_str=[&](const string& s){ out.append(s); };

        // local helpers reused per block
        auto lidx_local = [](int x,int y,int z,int PX,int PY){ return (size_t)z*PY*PX + (size_t)y*PX + (size_t)x; };
        auto or_bits_loc = [](vector<uint64_t>& dst, const vector<uint64_t>& src){ for (size_t i=0;i<dst.size();++i) dst[i]|=src[i]; };
        auto bit_disjoint_loc = [](const vector<uint64_t>& a, const vector<uint64_t>& b){
            for (size_t i=0;i<a.size();++i) if (a[i] & b[i]) return false; return true;
        };

        // schedule blocks dynamically
        #ifdef _OPENMP
        #pragma omp for collapse(3) schedule(dynamic,1)
        #endif
        for (int iz=0; iz<NBZ; ++iz){
            for (int iy=0; iy<NBY; ++iy){
                for (int ix=0; ix<NBX; ++ix){
                    int tz = iz*spf.PZ, ty = iy*spf.PY, tx = ix*spf.PX;

                    // Which tags appear in this parent?
                    array<bool,256> present{}; present.fill(false);
                    for (int zz=0; zz<spf.PZ; ++zz){
                        size_t baseZ=(size_t)(tz+zz)*spf.Y*spf.X;
                        for (int yy=0; yy<spf.PY; ++yy){
                            size_t baseZY = baseZ + (size_t)(ty+yy)*spf.X;
                            for (int xx=0; xx<spf.PX; ++xx)
                                present[ grid[baseZY + (size_t)(tx+xx)] ] = true;
                        }
                    }

                    // local dims
                    const int PXloc=spf.PX, PYloc=spf.PY, PZloc=spf.PZ;
                    const size_t LVOX=(size_t)PXloc*PYloc*PZloc, W64=(LVOX+63)/64;

                    // Pre-alloc runs buffer for this block
                    vector<vector<pair<int,int>>> runs_by_row((size_t)PZloc*PYloc);
                    auto rowAt = [&](int lz,int ly)->vector<pair<int,int>>&{
                        return runs_by_row[(size_t)lz*PYloc + (size_t)ly];
                    };

                    for (int lab=0; lab<256; ++lab){
                        if (!present[lab]) continue;
                        const uint8_t L = (uint8_t)lab;
                        const string& label = (tag2label.count(L)?tag2label.at(L):string(1,(char)L));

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
                        struct R2 { int x0,x1,y0,y1; };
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
                        struct RectKey { int x0,x1,y0,y1; bool operator==(const RectKey& o) const noexcept {
                            return x0==o.x0 && x1==o.x1 && y0==o.y0 && y1==o.y1; } };
                        struct RectKeyHash { size_t operator()(const RectKey& k) const noexcept {
                            size_t h=(size_t)k.x0; h=h*1000003u ^ (size_t)k.x1;
                            h=h*1000003u ^ (size_t)k.y0; h=h*1000003u ^ (size_t)k.y1; return h; } };
                        struct P3 { int x0,x1,y0,y1,z0,z1; bool touched=false; };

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
                        struct CandLoc { int x0,x1,y0,y1,z0,z1; int w; vector<uint64_t> bits; };
                        vector<CandLoc> cands; cands.reserve(prisms.size()*2 + 256);
                        auto push_bits = [&](CandLoc& c){
                            c.bits.assign(W64, 0);
                            for (int z= c.z0; z<c.z1; ++z)
                                for (int y= c.y0; y<c.y1; ++y)
                                    for (int x= c.x0; x<c.x1; ++x){
                                        size_t id = lidx_local(x,y,z, PXloc, PYloc);
                                        c.bits[id>>6] |= (uint64_t)1ULL << (id & 63);
                                    }
                        };
                        auto accept_dims = [&](int dx,int dy,int dz)->bool{
                            return dx>=T.min_tx && dy>=T.min_ty && dz>=T.min_tz;
                        };

                        // (a) per-Z rectangles (dz=1)
                        if (T.min_tz <= 1){
                            for (int lz=0; lz<PZloc; ++lz){
                                for (const auto& r: rects_by_z[lz]){
                                    int dx=r.x1-r.x0, dy=r.y1-r.y0, dz=1;
                                    int vol = dx*dy*dz;
                                    if (vol < T.min_volume) continue;
                                    if (!accept_dims(dx,dy,dz)) continue;
                                    CandLoc c{r.x0,r.x1,r.y0,r.y1,lz,lz+1, vol-1,{}};
                                    push_bits(c);
                                    cands.push_back(std::move(c));
                                }
                            }
                        }

                        // (b) stacked prisms (with z_cap splitting)
                        for (const auto& p: prisms){
                            int dx=p.x1-p.x0, dy=p.y1-p.y0, dz=p.z1-p.z0;
                            if (T.z_cap>0 && dz>T.z_cap){
                                for (int z0=p.z0; z0<p.z1; z0+=T.z_cap){
                                    int z1 = min(z0+T.z_cap, p.z1);
                                    int dzc = z1 - z0;
                                    int vol = dx*dy*dzc;
                                    if (vol < T.min_volume) continue;
                                    if (!accept_dims(dx,dy,dzc)) continue;
                                    CandLoc c{p.x0,p.x1,p.y0,p.y1,z0,z1, vol-1,{}};
                                    push_bits(c);
                                    cands.push_back(std::move(c));
                                }
                            }else{
                                int vol = dx*dy*dz;
                                if (vol < T.min_volume) continue;
                                if (!accept_dims(dx,dy,dz)) continue;
                                CandLoc c{p.x0,p.x1,p.y0,p.y1,p.z0,p.z1, vol-1,{}};
                                push_bits(c);
                                cands.push_back(std::move(c));
                            }
                        }

                        // sort candidates by weight desc (then volume)
                        sort(cands.begin(), cands.end(), [&](const CandLoc& a, const CandLoc& b){
                            if (a.w != b.w) return a.w > b.w;
                            int va=(a.x1-a.x0)*(a.y1-a.y0)*(a.z1-a.z0);
                            int vb=(b.x1-b.x0)*(b.y1-b.y0)*(b.z1-b.z0);
                            return va>vb;
                        });

                        // prefix weights for UB
                        vector<int> pref(cands.size()+1,0);
                        for (size_t i=0;i<cands.size();++i) pref[i+1]=pref[i]+cands[i].w;

                        // BnB: seed greedy LB
                        vector<uint64_t> usedG(W64,0);
                        long long bestW = -1, wsumG=0;
                        vector<int> bestPick, curPick, pickG;
                        for (int i=0;i<(int)cands.size();++i){
                            if (bit_disjoint_loc(usedG, cands[i].bits)){
                                or_bits_loc(usedG, cands[i].bits);
                                wsumG += cands[i].w;
                                pickG.push_back(i);
                            }
                        }
                        bestW = max(bestW, wsumG);
                        bestPick = pickG;

                        // exact DFS with timebox + node limit
                        vector<uint64_t> used(W64,0);
                        long long nodes=0;
                        auto t_start = clock::now();

                        function<void(int,long long)> dfs = [&](int idx, long long acc){
                            if (nodes++ >= T.max_nodes) return;
                            if ((int)cands.size()==idx){
                                if (acc>bestW){ bestW=acc; bestPick=curPick; }
                                return;
                            }
                            // timebox
                            auto now = clock::now();
                            if (std::chrono::duration_cast<std::chrono::milliseconds>(now - t_start).count() > T.timebox_ms){
                                return;
                            }
                            // UB prune
                            long long ub = acc + (pref[(int)cands.size()] - pref[idx]);
                            if (ub <= bestW) return;

                            // choose
                            if (bit_disjoint_loc(used, cands[idx].bits)){
                                auto snap = used;
                                or_bits_loc(used, cands[idx].bits);
                                curPick.push_back(idx);
                                dfs(idx+1, acc + cands[idx].w);
                                curPick.pop_back();
                                used = std::move(snap);
                            }
                            // skip
                            dfs(idx+1, acc);
                        };
                        dfs(0, 0);

                        // covered mask from picks
                        vector<uint64_t> covered(W64,0);
                        for (int id: bestPick) or_bits_loc(covered, cands[id].bits);

                        // Emit chosen prisms
                        for (int id: bestPick){
                            const auto& c = cands[id];
                            int gx0=tx+c.x0, gy0=ty+c.y0, gz0=tz+c.z0;
                            int DX=c.x1-c.x0, DY=c.y1-c.y0, DZ=c.z1-c.z0;
                            append_int(gx0); append_char(',');
                            append_int(gy0); append_char(',');
                            append_int(gz0); append_char(',');
                            append_int(DX);  append_char(',');
                            append_int(DY);  append_char(',');
                            append_int(DZ);  append_char(',');
                            append_str(label); append_char('\n');
                            ++lines_emitted;
                        }

                        // build leftover mask for this label
                        vector<uint8_t> left(LVOX, 0);
                        for (int lz=0; lz<PZloc; ++lz){
                            for (int ly=0; ly<PYloc; ++ly){
                                for (int lx=0; lx<PXloc; ++lx){
                                    if (grid[IDX(tx+lx,ty+ly,tz+lz)]==L){
                                        size_t id = lidx_local(lx,ly,lz,PXloc,PYloc);
                                        bool cov = (covered[id>>6] >> (id&63)) & 1ULL;
                                        if (!cov) left[id]=1;
                                    }
                                }
                            }
                        }

                        // tile leftovers: RLE -> y-merge -> stack over z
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
                                    if (left[lidx_local(lx,ly,lz,PXloc,PYloc)]){
                                        if (s==-1) s=lx;
                                    } else if (s!=-1){
                                        runs.emplace_back(s,lx); s=-1;
                                    }
                                }
                                if (s!=-1) runs.emplace_back(s,PXloc);
                            }
                        }

                        vector<vector<R2>> Lrects_by_z(PZloc);
                        for (int lz=0; lz<PZloc; ++lz){
                            unordered_map<pair<int,int>, R2, PHash> open;
                            for (int ly=0; ly<PYloc; ++ly){
                                unordered_set<pair<int,int>, PHash> seen;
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
                                    int gx0=tx+p.x0, gy0=ty+p.y0, gz0=tz+p.z0;
                                    int DX=p.x1-p.x0, DY=p.y1-p.y0, DZ=p.z1-p.z0;
                                    append_int(gx0); append_char(',');
                                    append_int(gy0); append_char(',');
                                    append_int(gz0); append_char(',');
                                    append_int(DX);  append_char(',');
                                    append_int(DY);  append_char(',');
                                    append_int(DZ);  append_char(',');
                                    append_str(label); append_char('\n');
                                    ++lines_emitted;
                                    er.push_back(kv.first);
                                }
                                for (auto& k: er) open3D.erase(k);
                            }
                            for (auto& kv: open3D){
                                const auto& p=kv.second;
                                int gx0=tx+p.x0, gy0=ty+p.y0, gz0=tz+p.z0;
                                int DX=p.x1-p.x0, DY=p.y1-p.y0, DZ=p.z1-p.z0;
                                append_int(gx0); append_char(',');
                                append_int(gy0); append_char(',');
                                append_int(gz0); append_char(',');
                                append_int(DX);  append_char(',');
                                append_int(DY);  append_char(',');
                                append_int(DZ);  append_char(',');
                                append_str(label); append_char('\n');
                                ++lines_emitted;
                            }
                        }
                    } // per label

                    blocks_done.fetch_add(1, std::memory_order_relaxed);
                }
            }
        }
    } // end parallel region

    auto t_comp_end = clock::now();

    // stop progress thread
    if (T.progress){
        stop_prog.store(true);
        prog.join();
    }

    // Stitch thread buffers and write once
    size_t total_bytes = 0;
    for (auto &s: out_by_thread) total_bytes += s.size();
    string out; out.reserve(total_bytes);
    for (auto &s: out_by_thread) out += std::move(s);
    fwrite(out.data(), 1, out.size(), stdout);

    long long lines_total = 0;
    for (auto v: lines_by_thread) lines_total += v;

    auto ms = [](auto a, auto b){ return std::chrono::duration_cast<std::chrono::milliseconds>(b-a).count(); };
    long long parse_ms = ms(t0, t_parse);
    long long comp_ms  = ms(t_comp_start, t_comp_end);
    long long total_ms = ms(t0, t_comp_end);

    const long long voxels = 1LL*spf.X*spf.Y*spf.Z;
    double vps = comp_ms>0 ? (1000.0*voxels/comp_ms) : 0.0;
    double lps = comp_ms>0 ? (1000.0*lines_total/comp_ms) : 0.0;

    cerr << fixed << setprecision(2);
    cerr << "[timing] parse="<<parse_ms<<" ms, compress="<<comp_ms<<" ms, total="<<total_ms<<" ms\n";
    cerr << "[timing] blocks="<< (1LL*NBX*NBY*NBZ)
         << " lines="<< lines_total
         << " voxels="<< voxels
         << " | throughput: "<< vps <<" vox/s, "<< lps <<" lines/s\n";
    cerr << "[params] threads="<<threads
         << " min_volume="<<T.min_volume
         << " min_thick=("<<T.min_tx<<","<<T.min_ty<<","<<T.min_tz<<")"
         << " z_cap="<<T.z_cap
         << " timebox_ms="<<T.timebox_ms
         << " max_nodes="<<T.max_nodes
         << " seed="<<T.seed << "\n";
    return 0;
}
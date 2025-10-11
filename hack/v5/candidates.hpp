#pragma once
#include <vector>
#include <array>
#include <cstdint>
#include <algorithm>
#include <unordered_set>
#include <unordered_map>

// ---------------------------- Types ----------------------------

struct Spec { int X, Y, Z, PX, PY, PZ; };

struct Policy {
    int band_t = 2;         // interface band thickness (voxels)
    int z_cap  = 4;         // max allowed stacking height along Z
    int min_thick_x = 1;
    int min_thick_y = 1;
    int min_thick_z = 1;
    int min_volume  = 4;    // candidates below this volume are dropped
    bool shaved     = true; // generate shaved variants near boundary/faces
    bool timebox_exact = false; // you’ll use this in solver, not here
};

struct Cand {
    int x0,x1,y0,y1,z0,z1;      // local coords in parent block [ )
    uint8_t tag;
    int weight;                 // default: volume - 1
    std::vector<uint64_t> bits; // coverage bitset (size = ceil(BX*BY*BZ / 64))
};

// (Block-local) linear index
static inline size_t lid(int x,int y,int z,int BX,int BY){
    return (size_t)z*(size_t)BY*(size_t)BX + (size_t)y*(size_t)BX + (size_t)x;
}

static inline int volume_local(int x0,int x1,int y0,int y1,int z0,int z1){
    return (x1-x0)*(y1-y0)*(z1-z0);
}

// Bit helpers
static inline void or_bits(std::vector<uint64_t>& dst, const std::vector<uint64_t>& src){
    size_t n = dst.size();
    for (size_t i=0;i<n;++i) dst[i] |= src[i];
}
static inline bool bit_disjoint(const std::vector<uint64_t>& a, const std::vector<uint64_t>& b){
    size_t n = a.size();
    for (size_t i=0;i<n;++i) if (a[i] & b[i]) return false;
    return true;
}

// ---------------------------- Masks ----------------------------

// Build label-only local mask (size BX*BY*BZ), values 0/1
inline void build_label_mask(const std::vector<uint8_t>& grid, const Spec& sp,
                             int tx,int ty,int tz, uint8_t tag,
                             std::vector<uint8_t>& mask)
{
    const int X=sp.X, Y=sp.Y;
    const int BX=sp.PX, BY=sp.PY, BZ=sp.PZ;
    mask.assign((size_t)BX*BY*BZ, 0);
    for (int z=0; z<BZ; ++z){
        int gz = tz+z; size_t baseZ=(size_t)gz*Y*X;
        for (int y=0; y<BY; ++y){
            int gy = ty+y; size_t baseZY = baseZ + (size_t)gy*X;
            for (int x=0; x<BX; ++x){
                uint8_t t = grid[baseZY + (size_t)(tx+x)];
                mask[lid(x,y,z,BX,BY)] = (t==tag) ? 1 : 0;
            }
        }
    }
}

// Builds an interface band mask (1 where label voxels lie within band_t of a label change
// OR within 1 voxel of the parent faces). This mask is already intersected with the label mask.
inline void build_interface_band(const std::vector<uint8_t>& grid, const Spec& sp,
                                 int tx,int ty,int tz, uint8_t tag, int band_t,
                                 std::vector<uint8_t>& band)
{
    const int X=sp.X, Y=sp.Y;
    const int BX=sp.PX, BY=sp.PY, BZ=sp.PZ;
    band.assign((size_t)BX*BY*BZ, 0);

    // 1) label mask
    std::vector<uint8_t> m; m.assign((size_t)BX*BY*BZ, 0);
    for (int z=0; z<BZ; ++z){
        int gz=tz+z; size_t baseZ=(size_t)gz*Y*X;
        for (int y=0; y<BY; ++y){
            int gy=ty+y; size_t baseZY = baseZ + (size_t)gy*X;
            for (int x=0; x<BX; ++x){
                uint8_t t = grid[baseZY + (size_t)(tx+x)];
                m[lid(x,y,z,BX,BY)] = (t==tag) ? 1 : 0;
            }
        }
    }

    // 2) label edge voxels (touching a different label or outside)
    auto inb=[&](int x,int y,int z)->bool{ return x>=0&&y>=0&&z>=0&&x<BX&&y<BY&&z<BZ; };
    std::vector<uint8_t> edge((size_t)BX*BY*BZ,0);
    const int dx[6]={+1,-1,0,0,0,0};
    const int dy[6]={0,0,+1,-1,0,0};
    const int dz[6]={0,0,0,0,+1,-1};
    for (int z=0; z<BZ; ++z) for (int y=0;y<BY;++y) for (int x=0;x<BX;++x){
        size_t id = lid(x,y,z,BX,BY);
        if (!m[id]) continue;
        for (int k=0;k<6;++k){
            int nx=x+dx[k], ny=y+dy[k], nz=z+dz[k];
            if (!inb(nx,ny,nz) || !m[lid(nx,ny,nz,BX,BY)]){ edge[id]=1; break; }
        }
    }

    // 3) Dilate edges by band_t; also include a 1-voxel shell near parent faces
    for (int z=0; z<BZ; ++z) for (int y=0;y<BY;++y) for (int x=0;x<BX;++x){
        if (!m[lid(x,y,z,BX,BY)]) continue;
        bool nearFace = (x==0||y==0||z==0||x==BX-1||y==BY-1||z==BZ-1);
        if (nearFace){ band[lid(x,y,z,BX,BY)] = 1; continue; }
        bool on=false;
        for (int dz2=-band_t; dz2<=band_t && !on; ++dz2)
          for (int dy2=-band_t; dy2<=band_t && !on; ++dy2)
            for (int dx2=-band_t; dx2<=band_t && !on; ++dx2){
                int nx=x+dx2, ny=y+dy2, nz=z+dz2;
                if (!inb(nx,ny,nz)) continue;
                if (edge[lid(nx,ny,nz,BX,BY)]) on=true;
            }
        if (on) band[lid(x,y,z,BX,BY)] = 1;
    }
}

// Convenience: build interior = labelMask & ~band
inline void build_interior_mask_from_band(const std::vector<uint8_t>& labelMask,
                                          const std::vector<uint8_t>& band,
                                          int BX,int BY,int BZ,
                                          std::vector<uint8_t>& interior)
{
    interior.resize(labelMask.size());
    for (size_t i=0;i<labelMask.size();++i) interior[i] = (labelMask[i] && !band[i]) ? 1 : 0;
}

// ---------------------------- Rectangles & Stacking ----------------------------

// Build XY rectangles per z layer from a mask (1=on), enforcing min_thick_x/min_thick_y.
// Return a vector per z: each rect = {x0,x1,y0,y1}
struct Rect2D { int x0,x1,y0,y1; };
inline void rectangles_per_z(const std::vector<uint8_t>& mask, int BX,int BY,int BZ,
                             int min_thick_x, int min_thick_y,
                             std::vector<std::vector<Rect2D>>& rects_by_z)
{
    rects_by_z.assign(BZ, {});
    // 1) RLE along X
    std::vector<std::vector<std::pair<int,int>>> runs_by_row; // per z*BY
    runs_by_row.assign((size_t)BZ*BY, {});
    auto rowAt = [&](int z,int y)->std::vector<std::pair<int,int>>&{
        return runs_by_row[(size_t)z*BY + (size_t)y];
    };
    for (int z=0; z<BZ; ++z){
        for (int y=0; y<BY; ++y){
            auto& runs = rowAt(z,y);
            runs.clear();
            int cur=-1;
            for (int x=0; x<BX; ++x){
                if (mask[lid(x,y,z,BX,BY)]){
                    if (cur==-1) cur=x;
                } else if (cur!=-1){
                    if (x-cur >= min_thick_x) runs.emplace_back(cur, x);
                    cur=-1;
                }
            }
            if (cur!=-1 && BX-cur >= min_thick_x) runs.emplace_back(cur, BX);
        }
    }
    // 2) Merge identical [x0,x1) vertically into 2D rects per z
    for (int z=0; z<BZ; ++z){
        std::unordered_map<long long, Rect2D> open; open.reserve(BY*2);
        auto key = [&](int x0,int x1)->long long { return ((long long)x0<<32) ^ (long long)x1; };
        for (int y=0; y<BY; ++y){
            std::unordered_set<long long> seen; seen.reserve(64);
            for (auto& seg : rowAt(z,y)){
                long long k = key(seg.first, seg.second);
                seen.insert(k);
                auto it = open.find(k);
                if (it==open.end()){
                    open.emplace(k, Rect2D{ seg.first, seg.second, y, y+1 });
                } else {
                    it->second.y1 = y+1;
                }
            }
            // close any not seen
            std::vector<long long> toErase; toErase.reserve(open.size());
            for (auto& kv : open) if (!seen.count(kv.first)) {
                if (kv.second.y1 - kv.second.y0 >= min_thick_y)
                    rects_by_z[z].push_back(kv.second);
                toErase.push_back(kv.first);
            }
            for (auto k2 : toErase) open.erase(k2);
        }
        // close remaining
        for (auto& kv: open){
            if (kv.second.y1 - kv.second.y0 >= min_thick_y)
                rects_by_z[z].push_back(kv.second);
        }
    }
}

// Stack identical rectangles along Z to make prisms, respecting z_cap and min_thick_z.
struct Prism { int x0,x1,y0,y1,z0,z1; };
inline void stack_rects_z(const std::vector<std::vector<Rect2D>>& rects_by_z,
                          int BZ, int z_cap, int min_thick_z,
                          std::vector<Prism>& prisms_out)
{
    prisms_out.clear();
    struct Key { int x0,x1,y0,y1; };
    struct KeyHash {
        size_t operator()(const Key& k) const noexcept {
            size_t h = (size_t)k.x0;
            h = h*1000003u ^ (size_t)k.x1;
            h = h*1000003u ^ (size_t)k.y0;
            h = h*1000003u ^ (size_t)k.y1;
            return h;
        }
    };
    struct KeyEq {
        bool operator()(const Key& a,const Key& b) const noexcept {
            return a.x0==b.x0 && a.x1==b.x1 && a.y0==b.y0 && a.y1==b.y1;
        }
    };

    std::unordered_map<Key, Prism, KeyHash, KeyEq> open;
    open.reserve(128);

    for (int z=0; z<BZ; ++z){
        // mark untouched
        for (auto& kv : open) kv.second.z1 = kv.second.z1; // noop, but we’ll track touch with a separate set
        std::unordered_set<Key,KeyHash,KeyEq> touched; touched.reserve(rects_by_z[z].size());
        for (const auto& r : rects_by_z[z]){
            Key k{r.x0,r.x1,r.y0,r.y1};
            auto it = open.find(k);
            if (it==open.end()){
                open.emplace(k, Prism{ r.x0,r.x1,r.y0,r.y1, z, z+1 });
            } else {
                it->second.z1 = z+1;
            }
            touched.insert(k);
        }
        // finalize any not touched this layer
        std::vector<Key> toErase; toErase.reserve(open.size());
        for (auto& kv : open){
            if (!touched.count(kv.first)){
                const Prism& p = kv.second;
                int h = p.z1 - p.z0;
                if (h >= min_thick_z){
                    // chop by z_cap
                    int cur = p.z0;
                    while (cur < p.z1){
                        int e = std::min(cur + z_cap, p.z1);
                        int hh = e - cur;
                        if (hh >= min_thick_z)
                            prisms_out.push_back(Prism{ p.x0,p.x1,p.y0,p.y1, cur,e });
                        cur = e;
                    }
                }
                toErase.push_back(kv.first);
            }
        }
        for (auto& k : toErase) open.erase(k);
    }
    // flush remaining
    for (auto& kv : open){
        const Prism& p = kv.second;
        int h = p.z1 - p.z0;
        if (h >= min_thick_z){
            int cur = p.z0;
            while (cur < p.z1){
                int e = std::min(cur + z_cap, p.z1);
                int hh = e - cur;
                if (hh >= min_thick_z)
                    prisms_out.push_back(Prism{ p.x0,p.x1,p.y0,p.y1, cur,e });
                cur = e;
            }
        }
    }
}

// ---------------------------- Shaved variants ----------------------------

// Check if a prism face touches a different label (or parent face). If yes, shaving that face is useful.
// side: 0=left(x0),1=right(x1),2=bottom(y0),3=top(y1),4=front(z0),5=back(z1)
inline bool face_touches_other(const Prism& p, int side,
                               const std::vector<uint8_t>& labelMask,
                               int BX,int BY,int BZ)
{
    auto ON = [&](int x,int y,int z)->uint8_t{
        return (x>=0 && y>=0 && z>=0 && x<BX && y<BY && z<BZ) ? labelMask[lid(x,y,z,BX,BY)] : 0;
    };
    if (side==0){ // x0 face → look at x0-1
        if (p.x0==0) return true; // parent face
        int nx = p.x0-1;
        for (int z=p.z0; z<p.z1; ++z) for (int y=p.y0; y<p.y1; ++y)
            if (!ON(nx,y,z)) return true;
        return false;
    } else if (side==1){ // x1 face → look at x1
        if (p.x1==BX) return true;
        int nx = p.x1;
        for (int z=p.z0; z<p.z1; ++z) for (int y=p.y0; y<p.y1; ++y)
            if (!ON(nx,y,z)) return true;
        return false;
    } else if (side==2){ // y0
        if (p.y0==0) return true;
        int ny = p.y0-1;
        for (int z=p.z0; z<p.z1; ++z) for (int x=p.x0; x<p.x1; ++x)
            if (!ON(x,ny,z)) return true;
        return false;
    } else if (side==3){ // y1
        if (p.y1==BY) return true;
        int ny = p.y1;
        for (int z=p.z0; z<p.z1; ++z) for (int x=p.x0; x<p.x1; ++x)
            if (!ON(x,ny,z)) return true;
        return false;
    } else if (side==4){ // z0
        if (p.z0==0) return true;
        int nz = p.z0-1;
        for (int y=p.y0; y<p.y1; ++y) for (int x=p.x0; x<p.x1; ++x)
            if (!ON(x,y,nz)) return true;
        return false;
    } else { // 5: z1
        if (p.z1==BZ) return true;
        int nz = p.z1;
        for (int y=p.y0; y<p.y1; ++y) for (int x=p.x0; x<p.x1; ++x)
            if (!ON(x,y,nz)) return true;
        return false;
    }
}

// Generate shaved variants (±1 on faces that touch other label or parent face).
// Respects min thickness & min volume and avoids duplicates.
inline void generate_shaved_variants(const Prism& base, uint8_t tag,
                                     const std::vector<uint8_t>& labelMask,
                                     int BX,int BY,int BZ,
                                     const Policy& P,
                                     std::unordered_set<long long>& seen,
                                     std::vector<Prism>& out)
{
    auto key64 = [&](const Prism& q)->long long{
        // compact (lossy) key: okay for duplicate filtering within one block
        long long k= q.x0; k = k*131 + q.x1; k = k*131 + q.y0; k=k*131+q.y1; k=k*131+q.z0; k=k*131+q.z1;
        return k;
    };
    auto push_if = [&](Prism q){
        if (q.x1-q.x0 < P.min_thick_x) return;
        if (q.y1-q.y0 < P.min_thick_y) return;
        if (q.z1-q.z0 < P.min_thick_z) return;
        if (volume_local(q.x0,q.x1,q.y0,q.y1,q.z0,q.z1) < P.min_volume) return;
        long long k = key64(q);
        if (seen.insert(k).second) out.push_back(q);
    };

    // Try each face independently (single-voxel shave)
    for (int side=0; side<6; ++side){
        if (!face_touches_other(base, side, labelMask, BX,BY,BZ)) continue;
        Prism q = base;
        if (side==0) ++q.x0;
        else if (side==1) --q.x1;
        else if (side==2) ++q.y0;
        else if (side==3) --q.y1;
        else if (side==4) ++q.z0;
        else              --q.z1;
        if (q.x0<q.x1 && q.y0<q.y1 && q.z0<q.z1) push_if(q);
    }

    // Optional: two-face corner shaves (keep at most a few)
    // Example: shave x0 and y0
    // (Uncomment if you want a bit more power for boundaries; keep explosion small.)
    /*
    const int pairs[8][2] = {{0,2},{0,3},{1,2},{1,3},{0,4},{1,4},{0,5},{1,5}};
    for (auto& pr : pairs){
        int a=pr[0], b=pr[1];
        if (!face_touches_other(base,a,labelMask,BX,BY,BZ)) continue;
        if (!face_touches_other(base,b,labelMask,BX,BY,BZ)) continue;
        Prism q = base;
        if (a==0) ++q.x0; if (a==1) --q.x1; if (a==2) ++q.y0; if (a==3) --q.y1; if (a==4) ++q.z0; if (a==5) --q.z1;
        if (b==0) ++q.x0; if (b==1) --q.x1; if (b==2) ++q.y0; if (b==3) --q.y1; if (b==4) ++q.z0; if (b==5) --q.z1;
        if (q.x0<q.x1 && q.y0<q.y1 && q.z0<q.z1) push_if(q);
    }
    */
}

// ---------------------------- Bitsets & Candidate assembly ----------------------------

inline void prism_to_bits(const Prism& p, int BX,int BY,int BZ, std::vector<uint64_t>& bits_out){
    size_t N = (size_t)BX*BY*BZ;
    size_t W = (N + 63) >> 6;
    bits_out.assign(W, 0);
    for (int z=p.z0; z<p.z1; ++z)
      for (int y=p.y0; y<p.y1; ++y)
        for (int x=p.x0; x<p.x1; ++x){
            size_t id = lid(x,y,z,BX,BY);
            bits_out[id>>6] |= (uint64_t)1ULL << (id & 63);
        }
}

// region_mask: 1 where **this region** should be tiled (e.g., interior or band), already intersected with label
// label_mask : 1 where label voxels exist (used by shaver to detect faces)
inline void generate_candidates_from_mask(uint8_t tag,
                                          const std::vector<uint8_t>& region_mask,
                                          const std::vector<uint8_t>& label_mask,
                                          int BX,int BY,int BZ,
                                          const Policy& P,
                                          bool allow_shaved,
                                          std::vector<Cand>& out)
{
    out.clear();

    // 1) rectangles per z (respect min_thick_x/y)
    std::vector<std::vector<Rect2D>> rects_by_z;
    rectangles_per_z(region_mask, BX,BY,BZ, P.min_thick_x, P.min_thick_y, rects_by_z);

    // 2) stack across z (respect z_cap and min_thick_z)
    std::vector<Prism> prisms;
    stack_rects_z(rects_by_z, BZ, P.z_cap, P.min_thick_z, prisms);

    // 3) filter by min_volume, assemble candidates
    std::unordered_set<long long> seen; seen.reserve(prisms.size()*2+16);
    auto key64 = [&](const Prism& q)->long long{
        long long k= q.x0; k = k*131 + q.x1; k = k*131 + q.y0; k=k*131+q.y1; k=k*131+q.z0; k=k*131+q.z1;
        return k;
    };

    std::vector<Cand> tmp; tmp.reserve(prisms.size()*2);

    for (const auto& pz : prisms){
        int vol = volume_local(pz.x0,pz.x1,pz.y0,pz.y1,pz.z0,pz.z1);
        if (vol < P.min_volume) continue;

        long long k = key64(pz);
        if (seen.insert(k).second){
            Cand c;
            c.x0=pz.x0; c.x1=pz.x1; c.y0=pz.y0; c.y1=pz.y1; c.z0=pz.z0; c.z1=pz.z1;
            c.tag=tag;
            c.weight = vol - 1;
            prism_to_bits(pz, BX,BY,BZ, c.bits);
            tmp.push_back(std::move(c));
        }

        // shaved variants (only if requested)
        if (allow_shaved && P.shaved){
            std::vector<Prism> shaves;
            generate_shaved_variants(pz, tag, label_mask, BX,BY,BZ, P, seen, shaves);
            for (const auto& q : shaves){
                Cand c2;
                c2.x0=q.x0; c2.x1=q.x1; c2.y0=q.y0; c2.y1=q.y1; c2.z0=q.z0; c2.z1=q.z1;
                c2.tag=tag;
                int vol2 = volume_local(q.x0,q.x1,q.y0,q.y1,q.z0,q.z1);
                c2.weight = vol2 - 1;
                prism_to_bits(q, BX,BY,BZ, c2.bits);
                tmp.push_back(std::move(c2));
            }
        }
    }

    // 4) (Optional) basic dominance: drop duplicates by identical bitset
    //    (Already deduped by geometry key64; this catches rare geometric-different-but-equal-coverage cases)
    struct BitsHash {
        size_t operator()(const std::vector<uint64_t>& v) const noexcept {
            size_t h=1469598103934665603ull;
            for (auto x: v){ h ^= x; h *= 1099511628211ull; }
            return h;
        }
    };
    std::unordered_map<std::vector<uint64_t>, size_t, BitsHash> uniq;
    uniq.reserve(tmp.size()*2+16);
    out.reserve(tmp.size());
    for (size_t i=0;i<tmp.size();++i){
        auto it = uniq.find(tmp[i].bits);
        if (it==uniq.end()){ uniq.emplace(tmp[i].bits, i); out.push_back(std::move(tmp[i])); }
        else {
            // keep the heavier one
            if (tmp[i].weight > out[it->second].weight){
                out[it->second] = std::move(tmp[i]);
            }
        }
    }

    // 5) sort by weight desc (good for greedy and BnB ordering)
    std::sort(out.begin(), out.end(), [](const Cand& a, const Cand& b){
        if (a.weight != b.weight) return a.weight > b.weight;
        // tie-breaker: larger volume first
        int va = (a.x1-a.x0)*(a.y1-a.y0)*(a.z1-a.z0);
        int vb = (b.x1-b.x0)*(b.y1-b.y0)*(b.z1-b.z0);
        if (va != vb) return va > vb;
        if (a.z0 != b.z0) return a.z0 < b.z0;
        if (a.y0 != b.y0) return a.y0 < b.y0;
        return a.x0 < b.x0;
    });
}

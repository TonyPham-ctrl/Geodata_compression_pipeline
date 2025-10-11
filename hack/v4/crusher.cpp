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

using namespace std;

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
        // optional: absorb extra blank lines between slices
        while (cin.peek()=='\n' || cin.peek()=='\r') { string dummy; getline(cin,dummy); }
    }

    // --- Output buffer ---
    string out; out.reserve(64ull*1024*1024);
    auto append_int = [&](int v){
        char buf[24]; auto r = std::to_chars(buf, buf+24, v);
        out.append(buf, r.ptr);
    };
    auto append_char = [&](char c){ out.push_back(c); };
    auto append_str  = [&](const string& s){ out.append(s); };

    // --- Coalescing helpers (merge adjacent boxes along X and Y) ---
    auto coalesce_x = [](vector<Box>& v){
        sort(v.begin(), v.end(), [](const Box& a, const Box& b){
            if (a.tag!=b.tag) return a.tag<b.tag;
            if (a.y0!=b.y0) return a.y0<b.y0;
            if (a.y1!=b.y1) return a.y1<b.y1;
            if (a.z0!=b.z0) return a.z0<b.z0;
            if (a.z1!=b.z1) return a.z1<b.z1;
            if (a.x0!=b.x0) return a.x0<b.x0;
            return a.x1<b.x1;
        });
        vector<Box> out; out.reserve(v.size());
        for (const auto& b : v) {
            if (!out.empty()) {
                Box& last = out.back();
                if (last.tag==b.tag && last.y0==b.y0 && last.y1==b.y1 &&
                    last.z0==b.z0 && last.z1==b.z1 && last.x1==b.x0) {
                    last.x1 = b.x1; continue;
                }
            }
            out.push_back(b);
        }
        v.swap(out);
    };
    auto coalesce_y = [](vector<Box>& v){
        sort(v.begin(), v.end(), [](const Box& a, const Box& b){
            if (a.tag!=b.tag) return a.tag<b.tag;
            if (a.x0!=b.x0) return a.x0<b.x0;
            if (a.x1!=b.x1) return a.x1<b.x1;
            if (a.z0!=b.z0) return a.z0<b.z0;
            if (a.z1!=b.z1) return a.z1<b.z1;
            if (a.y0!=b.y0) return a.y0<b.y0;
            return a.y1<b.y1;
        });
        vector<Box> out; out.reserve(v.size());
        for (const auto& b : v) {
            if (!out.empty()) {
                Box& last = out.back();
                if (last.tag==b.tag && last.x0==b.x0 && last.x1==b.x1 &&
                    last.z0==b.z0 && last.z1==b.z1 && last.y1==b.y0) {
                    last.y1 = b.y1; continue;
                }
            }
            out.push_back(b);
        }
        v.swap(out);
    };

    // --- Main tiling loop: works for any PX,PY,PZ ---
    for (int tz=0; tz<Z; tz+=PZ) {
        const int zEnd = min(tz+PZ, Z);
        for (int ty=0; ty<Y; ty+=PY) {
            const int yEnd = min(ty+PY, Y);
            for (int tx=0; tx<X; tx+=PX) {
                const int xEnd = min(tx+PX, X);

                // Which tags appear in this tile?
                array<bool,256> present{}; present.fill(false);
                for (int zz=tz; zz<zEnd; ++zz)
                    for (int yy=ty; yy<yEnd; ++yy)
                        for (int xx=tx; xx<xEnd; ++xx)
                            present[(unsigned char)vox[(size_t)zz*Y*X + (size_t)yy*X + (size_t)xx]] = true;

                // Per-tag processing (largest-first cuboid extraction)
                for (int lab=0; lab<256; ++lab) {
                    if (!present[lab]) continue;
                    const unsigned char L = (unsigned char)lab;

                    const int ZT = zEnd - tz, YT = yEnd - ty, XT = xEnd - tx;

                    // Build binary prefix for tile
                    vector<vector<vector<int>>> pre(ZT+1, vector<vector<int>>(YT+1, vector<int>(XT+1, 0)));
                    for (int zz = 1; zz <= ZT; ++zz) for (int yy = 1; yy <= YT; ++yy) for (int xx = 1; xx <= XT; ++xx) {
                        int v = (vox[IDX(tx+xx-1, ty+yy-1, tz+zz-1)] == L ? 1 : 0);
                        pre[zz][yy][xx] = v + pre[zz-1][yy][xx] + pre[zz][yy-1][xx] + pre[zz][yy][xx-1]
                            - pre[zz-1][yy-1][xx] - pre[zz-1][yy][xx-1] - pre[zz][yy-1][xx-1] + pre[zz-1][yy-1][xx-1];
                    }
                    auto sum_box = [&](int x0, int x1, int y0, int y1, int z0, int z1) -> int {
                        // 0-based, half-open
                        int A = pre[z1][y1][x1], B = pre[z1][y1][x0], C = pre[z1][y0][x1], D = pre[z0][y1][x1];
                        int E = pre[z1][y0][x0], F = pre[z0][y1][x0], G = pre[z0][y0][x1], H = pre[z0][y0][x0];
                        return A - B - C - D + E + F + G - H;
                    };

                    // Binary grid for clearing
                    vector<vector<vector<char>>> binary(ZT, vector<vector<char>>(YT, vector<char>(XT, 0)));
                    for (int zz = 0; zz < ZT; ++zz) for (int yy = 0; yy < YT; ++yy) for (int xx = 0; xx < XT; ++xx) {
                        binary[zz][yy][xx] = (vox[IDX(tx+xx, ty+yy, tz+zz)] == L ? 1 : 0);
                    }

                    vector<Box> boxes;
                    while (true) {
                        int max_vol = 0;
                        int best_x0 = -1, best_x1 = -1, best_y0 = -1, best_y1 = -1, best_z0 = -1, best_z1 = -1;
                        for (int z0 = 0; z0 < ZT; ++z0) for (int z1 = z0+1; z1 <= ZT; ++z1) {
                            for (int y0 = 0; y0 < YT; ++y0) for (int y1 = y0+1; y1 <= YT; ++y1) {
                                for (int x0 = 0; x0 < XT; ++x0) for (int x1 = x0+1; x1 <= XT; ++x1) {
                                    int vol = (x1-x0)*(y1-y0)*(z1-z0);
                                    if (vol <= max_vol) continue;
                                    if (sum_box(x0, x1, y0, y1, z0, z1) == vol) {
                                        max_vol = vol;
                                        best_x0 = x0; best_x1 = x1; best_y0 = y0; best_y1 = y1; best_z0 = z0; best_z1 = z1;
                                    }
                                }
                            }
                        }
                        if (max_vol == 0) break;
                        // Add box
                        boxes.push_back({tx + best_x0, tx + best_x1, ty + best_y0, ty + best_y1, tz + best_z0, tz + best_z1, L});
                        // Clear voxels
                        for (int zz = best_z0; zz < best_z1; ++zz) for (int yy = best_y0; yy < best_y1; ++yy) for (int xx = best_x0; xx < best_x1; ++xx) {
                            binary[zz][yy][xx] = 0;
                        }
                    }

                    // Lightweight coalescing passes
                    coalesce_x(boxes);
                    coalesce_y(boxes);
                    coalesce_x(boxes);

                    // Emit
                    for (const auto& b : boxes){
                        int DX = b.x1 - b.x0, DY = b.y1 - b.y0, DZ = b.z1 - b.z0;
                        const string& label = labelByChar[b.tag];
                        out.reserve(out.size() + 64);
                        append_int(b.x0); append_char(',');
                        append_int(b.y0); append_char(',');
                        append_int(b.z0); append_char(',');
                        append_int(DX);   append_char(',');
                        append_int(DY);   append_char(',');
                        append_int(DZ);   append_char(',');
                        append_str(label);append_char('\n');
                    }
                } // per tag
            }
        }
    }

    fwrite(out.data(), 1, out.size(), stdout);
    return 0;
}
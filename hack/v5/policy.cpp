// policy.cpp — derive per-(parent block, label) compression knobs from profiler CSVs.
//
// Input CSVs (from profiler.cpp):
//   blocks: block_ix,block_iy,block_iz,tx,ty,tz,FM_mix,labels_present,dominant_label,dominant_tag,dominant_fraction
//   labels: block_ix,block_iy,block_iz,tx,ty,tz,label,tag,voxels,fraction_in_block,
//           avg_run_x_norm,avg_run_y_norm,avg_run_z_norm,Zslice_coherence
//
// Output CSV (per block+label):
//   block_ix,block_iy,block_iz,tx,ty,tz,label,tag,voxels,fraction_in_block,
//   FM_mix,run_x,run_y,run_z,Zcoh,
//   band_t,z_cap,min_thick_x,min_thick_y,min_thick_z,min_volume,shaved,timebox_exact,seed
//
// Build: g++ -O3 -std=c++17 policy.cpp -o policy
// Usage example:
//   ./policy --blocks stats_blocks.csv --labels stats_labels.csv --pz 12 --out policies.csv
//
// Notes: No external deps. CSV parsing assumes no commas in 'label'. (Your labels like 'basement','sd_1' are fine.)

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

struct Args {
    string blocks, labels, out;
    int PX=0, PY=0, PZ=0;              // only PZ is required for z_cap max
    double fm_mix_t=0.80;              // high mixture threshold
    double zcoh_full=0.85;             // allow full-stack if >=
    double zcoh_cap4=0.60;             // cap Z to 4 if in [zcoh_cap4, zcoh_full)
    double run_thick_t=0.60;           // run below this => min_thick for that axis = 2
    int min_volume_easy=4;
    int min_volume_hard=8;
    int band_t_easy=2;
    int band_t_hard=3;
    double timebox_exact_mix=0.90;     // FM_mix >= this => timebox exact
};

static bool parse_args(int argc, char** argv, Args& a){
    if (argc<2){ cerr<<"Usage: policy --blocks blocks.csv --labels labels.csv --pz 12 --out policies.csv [thresholds]\n"; return false; }
    for (int i=1;i<argc;++i){
        string k = argv[i];
        auto need = [&](const char* name)->string{
            if (i+1>=argc){ cerr<<"Missing value for "<<name<<"\n"; exit(1); }
            return string(argv[++i]);
        };
        if      (k=="--blocks") a.blocks = need("--blocks");
        else if (k=="--labels") a.labels = need("--labels");
        else if (k=="--out")    a.out    = need("--out");
        else if (k=="--px")     a.PX     = stoi(need("--px"));
        else if (k=="--py")     a.PY     = stoi(need("--py"));
        else if (k=="--pz")     a.PZ     = stoi(need("--pz"));
        else if (k=="--fm_mix_t") a.fm_mix_t = stod(need("--fm_mix_t"));
        else if (k=="--zcoh_full") a.zcoh_full = stod(need("--zcoh_full"));
        else if (k=="--zcoh_cap4") a.zcoh_cap4 = stod(need("--zcoh_cap4"));
        else if (k=="--run_thick_t") a.run_thick_t = stod(need("--run_thick_t"));
        else if (k=="--min_volume_easy") a.min_volume_easy = stoi(need("--min_volume_easy"));
        else if (k=="--min_volume_hard") a.min_volume_hard = stoi(need("--min_volume_hard"));
        else if (k=="--band_t_easy") a.band_t_easy = stoi(need("--band_t_easy"));
        else if (k=="--band_t_hard") a.band_t_hard = stoi(need("--band_t_hard"));
        else if (k=="--timebox_exact_mix") a.timebox_exact_mix = stod(need("--timebox_exact_mix"));
        else { cerr<<"Unknown arg: "<<k<<"\n"; return false; }
    }
    if (a.blocks.empty() || a.labels.empty() || a.out.empty()){
        cerr<<"Required: --blocks <file> --labels <file> --out <file>\n"; return false;
    }
    if (a.PZ<=0){
        cerr<<"Required: --pz <parent_z_size>\n"; return false;
    }
    return true;
}

// Simple CSV split (no quotes support; OK for your data)
static vector<string> split_csv_line(const string& line){
    vector<string> out; string cur; cur.reserve(line.size());
    for (char c : line){
        if (c==','){ out.push_back(cur); cur.clear(); }
        else cur.push_back(c);
    }
    out.push_back(cur);
    return out;
}

struct BlockRow {
    int ix=0,iy=0,iz=0, tx=0,ty=0,tz=0;
    double FM_mix=0.0;
    int   labels_present=0;
    string dominant_label;
    int   dominant_tag=0;
    double dominant_fraction=0.0;
};
struct LabelRow {
    int ix=0,iy=0,iz=0, tx=0,ty=0,tz=0;
    string label;
    int   tag=0;
    long long voxels=0;
    double frac=0.0;
    double run_x=0.0, run_y=0.0, run_z=0.0;
    double zcoh=0.0;
};

static unordered_map<long long, BlockRow> read_blocks(const string& path){
    ifstream f(path);
    if(!f){ cerr<<"Cannot open "<<path<<"\n"; exit(1); }
    string header; getline(f, header);
    unordered_map<long long, BlockRow> M;
    string line;
    while (getline(f, line)){
        if (line.empty()) continue;
        auto v = split_csv_line(line);
        if (v.size()<11){ cerr<<"Bad blocks row: "<<line<<"\n"; continue; }
        BlockRow r;
        r.ix=stoi(v[0]); r.iy=stoi(v[1]); r.iz=stoi(v[2]);
        r.tx=stoi(v[3]); r.ty=stoi(v[4]); r.tz=stoi(v[5]);
        r.FM_mix=stod(v[6]);
        r.labels_present=stoi(v[7]);
        r.dominant_label=v[8];
        r.dominant_tag=stoi(v[9]);
        r.dominant_fraction=stod(v[10]);
        long long key = ((long long)r.iz<<40) | ((long long)r.iy<<20) | (unsigned long long)r.ix;
        M[key]=r;
    }
    return M;
}

static vector<LabelRow> read_labels(const string& path){
    ifstream f(path);
    if(!f){ cerr<<"Cannot open "<<path<<"\n"; exit(1); }
    string header; getline(f, header);
    vector<LabelRow> rows;
    string line;
    while (getline(f, line)){
        if (line.empty()) continue;
        auto v = split_csv_line(line);
        if (v.size()<14){ cerr<<"Bad labels row: "<<line<<"\n"; continue; }
        LabelRow r;
        r.ix=stoi(v[0]); r.iy=stoi(v[1]); r.iz=stoi(v[2]);
        r.tx=stoi(v[3]); r.ty=stoi(v[4]); r.tz=stoi(v[5]);
        r.label=v[6];
        r.tag=stoi(v[7]);
        r.voxels=stoll(v[8]);
        r.frac=stod(v[9]);
        r.run_x=stod(v[10]);
        r.run_y=stod(v[11]);
        r.run_z=stod(v[12]);
        r.zcoh =stod(v[13]);
        rows.push_back(r);
    }
    return rows;
}

struct PolicyRow {
    // copy of inputs:
    int ix,iy,iz, tx,ty,tz;
    string label; int tag;
    long long voxels; double frac;
    double FM_mix, run_x, run_y, run_z, zcoh;
    // policy:
    int band_t, z_cap, min_thick_x, min_thick_y, min_thick_z, min_volume;
    int shaved, timebox_exact;
    string seed;
};

static PolicyRow make_policy(const Args& a, const BlockRow& b, const LabelRow& L){
    PolicyRow P;
    P.ix=b.ix; P.iy=b.iy; P.iz=b.iz;
    P.tx=b.tx; P.ty=b.ty; P.tz=b.tz;
    P.label=L.label; P.tag=L.tag;
    P.voxels=L.voxels; P.frac=L.frac;
    P.FM_mix=b.FM_mix; P.run_x=L.run_x; P.run_y=L.run_y; P.run_z=L.run_z; P.zcoh=L.zcoh;

    // band thickness from mixture
    P.band_t = (b.FM_mix >= a.fm_mix_t ? a.band_t_hard : a.band_t_easy);

    // z_cap from Z-slice coherence
    if (L.zcoh >= a.zcoh_full)       P.z_cap = a.PZ;
    else if (L.zcoh >= a.zcoh_cap4)  P.z_cap = min(a.PZ, 4);
    else                              P.z_cap = 1;

    // min thickness per axis from run thinness
    P.min_thick_x = (L.run_x < a.run_thick_t ? 2 : 1);
    P.min_thick_y = (L.run_y < a.run_thick_t ? 2 : 1);
    P.min_thick_z = (L.run_z < a.run_thick_t ? 2 : 1);

    // thinness proxy (F3)
    double F3 = 1.0 - (L.run_x + L.run_y + L.run_z)/3.0;
    bool fragmentedish = (F3 >= 0.4) || (L.run_x < a.run_thick_t) || (L.run_y < a.run_thick_t) || (L.run_z < a.run_thick_t);
    P.min_volume = fragmentedish ? a.min_volume_hard : a.min_volume_easy;

    // shaved variants are useful whenever mixture is moderate-high
    P.shaved = (b.FM_mix >= 0.50) ? 1 : 0;

    // timebox exact if mixture is extreme or very thin runs in >=2 axes
    int thin_axes = (L.run_x < 0.5) + (L.run_y < 0.5) + (L.run_z < 0.5);
    P.timebox_exact = (b.FM_mix >= a.timebox_exact_mix || thin_axes >= 2) ? 1 : 0;

    // seed recommendation
    if (L.zcoh >= a.zcoh_full && b.FM_mix < a.fm_mix_t)
        P.seed = "tall_stack_first";
    else
        P.seed = "boundary_first";

    return P;
}

static void write_policies(const string& path, const vector<PolicyRow>& rows){
    ofstream f(path);
    if (!f){ cerr<<"Cannot write "<<path<<"\n"; exit(1); }
    f <<
    "block_ix,block_iy,block_iz,tx,ty,tz,label,tag,voxels,fraction_in_block,"
    "FM_mix,run_x,run_y,run_z,Zcoh,"
    "band_t,z_cap,min_thick_x,min_thick_y,min_thick_z,min_volume,shaved,timebox_exact,seed\n";
    f.setf(std::ios::fixed); f<<setprecision(6);
    for (const auto& r : rows){
        f << r.ix << "," << r.iy << "," << r.iz << ","
          << r.tx << "," << r.ty << "," << r.tz << ","
          << r.label << "," << r.tag << ","
          << r.voxels << "," << r.frac << ","
          << r.FM_mix << "," << r.run_x << "," << r.run_y << "," << r.run_z << "," << r.zcoh << ","
          << r.band_t << "," << r.z_cap << ","
          << r.min_thick_x << "," << r.min_thick_y << "," << r.min_thick_z << ","
          << r.min_volume << "," << r.shaved << "," << r.timebox_exact << ","
          << r.seed << "\n";
    }
}

int main(int argc, char** argv){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    Args a;
    if (!parse_args(argc, argv, a)) return 1;

    auto blocks = read_blocks(a.blocks);
    auto labels = read_labels(a.labels);

    vector<PolicyRow> out;
    out.reserve(labels.size());

    for (const auto& L : labels){
        long long key = ((long long)L.iz<<40) | ((long long)L.iy<<20) | (unsigned long long)L.ix;
        auto it = blocks.find(key);
        if (it==blocks.end()){
            cerr<<"No blocks row for ("<<L.ix<<","<<L.iy<<","<<L.iz<<") — skipping\n";
            continue;
        }
        out.push_back( make_policy(a, it->second, L) );
    }

    write_policies(a.out, out);
    cerr << "[ok] wrote " << a.out << " ("<< out.size() <<" rows)\n";
    return 0;
}

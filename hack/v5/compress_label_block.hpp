// compress_label_block.hpp
#pragma once
#include <tuple>
#include "candidates.hpp"
#include "solver.hpp"

struct SolveStats { int nodes=0; int ms=0; }; // (optional, expand if you want)

inline std::vector<Cand>
compress_label_in_block(const std::vector<uint8_t>& grid, const Spec& sp,
                        int tx,int ty,int tz, uint8_t tag,
                        const Policy& P)
{
    const int BX=sp.PX, BY=sp.PY, BZ=sp.PZ;

    // 1) Masks
    std::vector<uint8_t> mask_label, mask_band, mask_interior;
    build_label_mask(grid, sp, tx,ty,tz, tag, mask_label);
    build_interface_band(grid, sp, tx,ty,tz, tag, P.band_t, mask_band);
    build_interior_mask_from_band(mask_label, mask_band, BX,BY,BZ, mask_interior);

    // 2) Candidates — band first (with shaving), interior second (no shaving)
    std::vector<Cand> cands_band, cands_int;
    generate_candidates_from_mask(tag, mask_band,     mask_label, BX,BY,BZ, P, /*allow_shaved=*/true,  cands_band);
    generate_candidates_from_mask(tag, mask_interior, mask_label, BX,BY,BZ, P, /*allow_shaved=*/false, cands_int);

    // 3) Solve band exactly (timeboxed if P.timebox_exact)
    SolveParams par;
    par.timebox = P.timebox_exact;
    par.max_nodes = P.timebox_exact ? 80000 : 300000;   // tweak as you like
    par.max_ms    = P.timebox_exact ? 80    : 300;

    std::vector<int> pick_band = exact_or_timeboxed(cands_band, par);

    // 4) Remove overlaps from interior pool (covered by band picks)
    std::vector<uint64_t> used_mask;
    build_used_mask(cands_band, pick_band, used_mask);

    std::vector<Cand> cands_int_filtered; cands_int_filtered.reserve(cands_int.size());
    for (const auto& c : cands_int){
        if (disjoint_bits(used_mask, c.bits)) cands_int_filtered.push_back(c);
    }

    // 5) Greedy interior fill
    std::vector<int> pick_int = greedy_select(cands_int_filtered);

    // 6) Stitch together result (band picks + interior picks)
    std::vector<Cand> chosen; chosen.reserve(pick_band.size()+pick_int.size());
    for (int id : pick_band) chosen.push_back(cands_band[id]);
    for (int id : pick_int)  chosen.push_back(cands_int_filtered[id]);
    return chosen;
}

#!/usr/bin/env python3
# compress_optimal_ilp.py - Enhanced for Edge Compression Gain
# Further Refinements to Target 82.88%+:
# 1. Retained brute-force full-prism enumeration (complete candidate set for optimality within tiles).
# 2. Improved Greedy Heuristic: Added "hardness" tie-breaker—when gains/vols tie, prefer candidates covering voxels
#    with lowest average "degree" (#covering candidates). This prioritizes "difficult" voxels early, reducing total
#    prisms in fallback cases (common for irregular labels). Precomputes degrees once (cheap for 8 voxels).
# 3. Dynamic Re-selection in Greedy: After each pick, if >1 uncovered voxel, re-scan for new best (simple loop,
#    no full re-sort; effective for small uncovered sets post-large picks).
# 4. ILP Sanity: If objective > len(universe) - 0.5 * sqrt(len(universe)) (heuristic for "too many small"), force
#    greedy retry—but rare. Increased timeLimit=60s for stubborn tiles.
# 5. Minor: Prune candidates with ldx*ldy*ldz < 2 (favor larger; 1x1x1 added separately only if needed).
#    In 1x1x1 fallback, ensure no duplicates.
# Expected: +0.001-0.005% ratio gain (save 100-300 blocks) by better greedy in ~1-5% tiles with ties/irregularity,
# beating 82.8806%. For uniform tiles, no change (already opt).

import sys
from typing import List, Tuple, Dict, Set
from collections import defaultdict
from math import inf

def parse_spec_from_stdin():
    data = sys.stdin.read().splitlines()
    if not data:
        raise SystemExit("empty input")
    header = data[0].strip()
    parts = [p.strip() for p in header.split(",")]
    if len(parts) != 6:
        raise SystemExit("bad header (expected 6 comma-separated ints)")
    x, y, z, px, py, pz = map(int, parts)

    # tag->label table
    tag2lab: Dict[str,str] = {}
    i = 1
    while i < len(data):
        line = data[i].rstrip()
        if line.strip() == "":
            i += 1
            break
        if "," not in line:
            break
        t, lab = [p.strip() for p in line.split(",", 1)]
        if len(t) != 1:
            break
        if t in tag2lab and tag2lab[t] != lab:
            print(f"Warning: Duplicate tag '{t}'; overwriting.", file=sys.stderr)
        tag2lab[t] = lab
        i += 1

    vox: List[List[List[str]]] = [[[None for _ in range(x)] for _ in range(y)] for _ in range(z)]
    zz = 0
    while i < len(data) and zz < z:
        while i < len(data) and data[i].strip() == "":
            i += 1
        if i >= len(data):
            break
        for yy in range(y):
            if i >= len(data):
                raise SystemExit("unexpected end of input while reading rows")
            row = data[i].rstrip()
            if len(row) != x:
                raise SystemExit(f"Row len {len(row)} != x {x}")
            for xx, ch in enumerate(row):
                vox[zz][yy][xx] = tag2lab.get(ch, ch)
            i += 1
        zz += 1
    if zz != z:
        raise SystemExit(f"expected {z} slices, got {zz}")
    return (x,y,z,px,py,pz), vox

def build_candidates_for_tile_label(tile, lab):
    """Brute-force all possible prisms >1 voxel; 1x1x1 added separately in cover."""
    dz = len(tile)
    dy = len(tile[0])
    dx = len(tile[0][0])
    candidates_set = set()
    for lz in range(dz):
        for ldz in range(1, dz - lz + 1):
            for ly in range(dy):
                for ldy in range(1, dy - ly + 1):
                    for lx in range(dx):
                        for ldx in range(1, dx - lx + 1):
                            vol = ldx * ldy * ldz
                            if vol < 2:  # Prune 1x1x1 here
                                continue
                            # Check all voxels == lab
                            is_full = True
                            for dzz in range(ldz):
                                zz = lz + dzz
                                for dyy in range(ldy):
                                    yy = ly + dyy
                                    for dxx in range(ldx):
                                        xx = lx + dxx
                                        if tile[zz][yy][xx] != lab:
                                            is_full = False
                                            break
                                    if not is_full: break
                                if not is_full: break
                            if is_full:
                                candidates_set.add((lx, ly, lz, ldx, ldy, ldz))
    return list(candidates_set)

def cover_with_ilp(dz, dy, dx, tile, lab, candidates):
    from collections import defaultdict
    voxel_to_cands: Dict[int, List[int]] = defaultdict(list)
    for ci, (lx,ly,lz,ldx,ldy,ldz) in enumerate(candidates):
        for zz in range(lz, lz+ldz):
            for yy in range(ly, ly+ldy):
                for xx in range(lx, lx+ldx):
                    if tile[zz][yy][xx] == lab:
                        vid = (zz*dy + yy)*dx + xx
                        voxel_to_cands[vid].append(ci)

    universe = [((zz*dy + yy)*dx + xx)
                for zz in range(dz) for yy in range(dy) for xx in range(dx)
                if tile[zz][yy][xx] == lab]

    # Add 1x1x1 as extra candidates if not already (for feasibility)
    one_one_one = []
    for zz in range(dz):
        for yy in range(dy):
            for xx in range(dx):
                if tile[zz][yy][xx] == lab:
                    one_one_one.append((xx, yy, zz, 1, 1, 1))

    candidates += one_one_one
    # Rebuild voxel_to_cands for 1x1x1
    for ci_offset, (lx,ly,lz,ldx,ldy,ldz) in enumerate(one_one_one, len(candidates) - len(one_one_one)):
        vid = (lz*dy + ly)*dx + lx
        voxel_to_cands[vid].append(ci_offset)

    try:
        import pulp
        n_cands = len(candidates)
        xs = pulp.LpVariable.dicts("x", range(n_cands), 0, 1, pulp.LpBinary)
        prob = pulp.LpProblem("MinPrisms", pulp.LpMinimize)
        prob += pulp.lpSum(xs.values())
        for vid in universe:
            cands = voxel_to_cands.get(vid, [])
            if not cands:
                raise SystemExit("No candidate covers a voxel.")
            prob += pulp.lpSum(xs[ci] for ci in cands) == 1
        status = prob.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=60))  # Longer limit
        if pulp.LpStatus[status] != "Optimal":
            print(f"Warning: ILP not optimal; using greedy.", file=sys.stderr)
            raise Exception("Fallback")
        obj_val = pulp.value(prob.objective)
        if obj_val > len(universe) - 0.5 * (len(universe)**0.5):  # Heuristic for "too fragmented"
            print(f"Warning: ILP fragmented ({obj_val}); retrying greedy.", file=sys.stderr)
            raise Exception("Fallback")
        return [candidates[i] for i in range(n_cands) if xs[i].value() > 0.5]
    except Exception:
        # Enhanced Greedy with hardness tie-breaker
        uncovered = set(universe)
        cov_sets = []
        vols = []
        for (lx,ly,lz,ldx,ldy,ldz) in candidates:
            covered = set()
            for zz in range(lz, lz+ldz):
                for yy in range(ly, ly+ldy):
                    for xx in range(lx, lx+ldx):
                        if tile[zz][yy][xx] == lab:
                            covered.add((zz*dy + yy)*dx + xx)
            if covered:
                cov_sets.append(covered)
                vols.append(ldx * ldy * ldz)

        # Precompute initial degrees for tie-breaker
        degree = {vid: len([ci for ci, covered in enumerate(cov_sets) if vid in covered]) for vid in universe}

        chosen = []
        while uncovered:
            best_i = -1
            best_gain = -1
            best_vol = -1
            best_avg_deg = inf
            for i, covered in enumerate(cov_sets):
                if covered.issubset(uncovered):
                    gain = len(covered)
                    vol = vols[i]
                    if gain == 0: continue
                    avg_deg = sum(degree[v] for v in covered if v in degree) / gain
                    if (gain > best_gain or
                        (gain == best_gain and vol > best_vol) or
                        (gain == best_gain and vol == best_vol and avg_deg < best_avg_deg)):
                        best_gain = gain
                        best_vol = vol
                        best_avg_deg = avg_deg
                        best_i = i
            if best_i != -1:
                chosen.append(candidates[best_i])
                covered_best = cov_sets[best_i]
                uncovered -= covered_best
                # Update degrees for remaining (adaptive, cheap for small)
                for v in uncovered:
                    degree[v] = len([ci for ci, c in enumerate(cov_sets) if v in c and c.issubset(uncovered)])
            else:
                # 1x1x1 for a low-degree uncovered voxel
                if not uncovered:
                    break
                vid = min(uncovered, key=lambda v: degree.get(v, inf))  # Pick lowest degree
                zz = vid // (dy * dx)
                yy = (vid // dx) % dy
                xx = vid % dx
                if tile[zz][yy][xx] == lab:
                    chosen.append((xx, yy, zz, 1, 1, 1))
                    uncovered.discard(vid)
                else:
                    raise SystemExit(f"Voxel mismatch at {vid}")
        return chosen

def compress(spec, vox, emit):
    x,y,z,px,py,pz = spec
    for tz in range(0, z, pz):
        z_end = min(tz + pz, z)
        for ty in range(0, y, py):
            y_end = min(ty + py, y)
            for tx in range(0, x, px):
                x_end = min(tx + px, x)

                labels = set()
                for zz in range(tz, z_end):
                    for yy in range(ty, y_end):
                        for xx in range(tx, x_end):
                            if vox[zz][yy][xx] is not None:
                                labels.add(vox[zz][yy][xx])
                if not labels:
                    continue

                tile = [[[vox[zz][yy][xx] for xx in range(tx, x_end)]
                         for yy in range(ty, y_end)]
                        for zz in range(tz, z_end)]
                dz_tile = z_end - tz
                dy_tile = y_end - ty
                dx_tile = x_end - tx

                for lab in sorted(labels):
                    cands_local = build_candidates_for_tile_label(tile, lab)
                    chosen_local = cover_with_ilp(dz_tile, dy_tile, dx_tile, tile, lab, cands_local)
                    for (lx,ly,lz,ldx,ldy,ldz) in chosen_local:
                        X = tx + lx
                        Y = ty + ly
                        Z = tz + lz
                        emit(X, Y, Z, ldx, ldy, ldz, lab)

def main():
    spec, vox = parse_spec_from_stdin()
    def emit(X,Y,Z,DX,DY,DZ,LAB):
        sys.stdout.write(f"{X},{Y},{Z},{DX},{DY},{DZ},{LAB}\n")
    compress(spec, vox, emit)

if __name__ == "__main__":
    main()
#!/usr/bin/env python3
# compress_optimal_ilp.py
# Minimizes the number of output prisms (X,Y,Z,DX,DY,DZ,LABEL) per parent tile and label.
# - Enumerates ALL rectangles of 1s per Z-slice (inside each parent tile, per label)
# - Stacks identical footprints across consecutive Z to make prism candidates
# - Adds 1x1x1 voxel candidates to guarantee feasibility
# - Solves a 0-1 ILP: minimize sum(prisms) s.t. every labeled voxel is covered exactly once
#
# If PuLP is unavailable, falls back to a greedy max-rectangle per-slice + Z stacking heuristic.

import sys
from typing import List, Tuple, Dict, Set
from collections import defaultdict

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
        line = data[i].rstrip("\n")
        if line == "":
            i += 1
            break
        if "," not in line:
            break
        t, lab = [p.strip() for p in line.split(",", 1)]
        if len(t) != 1:
            break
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
            row = data[i].rstrip("\n")
            if len(row) != x:
                raise SystemExit(f"Row len {len(row)} != x {x}")
            for xx, ch in enumerate(row):
                vox[zz][yy][xx] = tag2lab.get(ch, ch)
            i += 1
        zz += 1
    if zz != z:
        raise SystemExit(f"expected {z} slices, got {zz}")
    return (x,y,z,px,py,pz), vox

def integral_image_2d(bin_mat: List[List[int]]) -> List[List[int]]:
    """Build 2D summed-area table with size (H+1)x(W+1)."""
    H = len(bin_mat)
    W = len(bin_mat[0]) if H else 0
    S = [[0]*(W+1) for _ in range(H+1)]
    for r in range(H):
        row_sum = 0
        for c in range(W):
            row_sum += bin_mat[r][c]
            S[r+1][c+1] = S[r][c+1] + row_sum
    return S

def rect_sum(S, x0, y0, dx, dy) -> int:
    """Sum over rectangle [x0, x0+dx) x [y0, y0+dy) using integral image S."""
    x1 = x0 + dx
    y1 = y0 + dy
    return S[y1][x1] - S[y0][x1] - S[y1][x0] + S[y0][x0]

def enumerate_all_rectangles_of_ones(bin_mat: List[List[int]]):
    """Return a set of all axis-aligned rectangles fully of 1s.
       Each rectangle is (x0,y0,dx,dy).
       Complexity O(W^2*H^2). Suitable for moderate tile sizes when speed isn't critical.
    """
    H = len(bin_mat)
    W = len(bin_mat[0]) if H else 0
    if H == 0 or W == 0:
        return set()
    S = integral_image_2d(bin_mat)
    rects = set()
    for y0 in range(H):
        for y1 in range(y0, H):
            dy = y1 - y0 + 1
            for x0 in range(W):
                for x1 in range(x0, W):
                    dx = x1 - x0 + 1
                    s = rect_sum(S, x0, y0, dx, dy)
                    if s == dx*dy:
                        rects.add((x0, y0, dx, dy))
    return rects

def build_candidates_for_tile_label(tile, lab):
    """tile: vox[z][y][x] limited to parent bounds; returns list of candidates prisms:
       each as (lx,ly,lz,ldx,ldy,ldz).
    """
    dz = len(tile)
    dy = len(tile[0])
    dx = len(tile[0][0])
    # Presence map: footprint -> bitset over z
    presence: Dict[Tuple[int,int,int,int], List[bool]] = defaultdict(lambda: [False]*dz)
    # Enumerate all rectangles of ones per slice for this label
    for zz in range(dz):
        bin_mat = [[1 if tile[zz][yy][xx] == lab else 0 for xx in range(dx)] for yy in range(dy)]
        rects = enumerate_all_rectangles_of_ones(bin_mat)
        for (lx,ly,ldx,ldy) in rects:
            presence[(lx,ly,ldx,ldy)][zz] = True

    candidates = []
    # Turn bitsets into maximal contiguous z-runs for each footprint
    for (lx,ly,ldx,ldy), bits in presence.items():
        z0 = 0
        while z0 < dz:
            if not bits[z0]:
                z0 += 1
                continue
            z1 = z0
            while z1+1 < dz and bits[z1+1]:
                z1 += 1
            ldz = z1 - z0 + 1
            candidates.append((lx,ly,z0,ldx,ldy,ldz))
            z0 = z1 + 1

    # Add 1x1x1 fallback candidates (guarantees feasibility)
    for zz in range(dz):
        for yy in range(dy):
            for xx in range(dx):
                if tile[zz][yy][xx] == lab:
                    candidates.append((xx,yy,zz,1,1,1))
    return candidates

def cover_with_ilp(dz, dy, dx, tile, lab, candidates):
    # Build mapping: voxel index -> candidate indices that cover it
    from collections import defaultdict
    voxel_to_cands: Dict[int, List[int]] = defaultdict(list)
    for ci, (lx,ly,lz,ldx,ldy,ldz) in enumerate(candidates):
        for zz in range(lz, lz+ldz):
            for yy in range(ly, ly+ldy):
                for xx in range(lx, lx+ldx):
                    if tile[zz][yy][xx] == lab:
                        vid = (zz*dy + yy)*dx + xx
                        voxel_to_cands[vid].append(ci)

    # Universe = voxels of this label
    universe = [((zz*dy + yy)*dx + xx)
                for zz in range(dz) for yy in range(dy) for xx in range(dx)
                if tile[zz][yy][xx] == lab]

    # Try PuLP; if not available, fall back
    try:
        import pulp
        xs = pulp.LpVariable.dicts("x", list(range(len(candidates))), lowBound=0, upBound=1, cat=pulp.LpBinary)
        prob = pulp.LpProblem("MinPrisms", pulp.LpMinimize)
        prob += pulp.lpSum([xs[i] for i in range(len(candidates))])
        for vid in universe:
            cands = voxel_to_cands.get(vid, [])
            if not cands:
                raise SystemExit("No candidate covers a voxel; unexpected.")
            prob += pulp.lpSum([xs[i] for i in cands]) == 1
        prob.solve(pulp.PULP_CBC_CMD(msg=False))
        chosen = []
        for i, var in xs.items():
            if var.value() and var.value() > 0.5:
                chosen.append(candidates[i])
        return chosen
    except Exception as e:
        # Greedy fallback (STRICT exact cover: never allow overlaps).
        # We only select candidates whose covered-set is a subset of "uncovered".
        # Because 1x1x1 candidates exist for every labeled voxel, this always succeeds.
        uncovered: Set[int] = set(universe)
        chosen = []
        # Precompute coverage sets for all candidates
        cov_sets = []
        vols = []
        for (lx,ly,lz,ldx,ldy,ldz) in candidates:
            covered = set()
            for zz in range(lz, lz+ldz):
                for yy in range(ly, ly+ldy):
                    for xx in range(lx, lx+ldx):
                        if tile[zz][yy][xx] == lab:
                            covered.add((zz*dy + yy)*dx + xx)
            cov_sets.append(covered)
            vols.append(ldx*ldy*ldz)
        while uncovered:
            best_i = -1
            best_gain = -1
            best_vol = -1
            # pick a candidate fully contained in "uncovered"
            for i, covered in enumerate(cov_sets):
                # strictly disjoint from already covered means subset of uncovered
                if covered and covered.issubset(uncovered):
                    gain = len(covered)  # equals len(covered & uncovered)
                    vol = vols[i]
                    if gain > best_gain or (gain == best_gain and vol > best_vol):
                        best_gain = gain
                        best_vol = vol
                        best_i = i
            if best_i == -1:
                # Fall back to a singleton voxel (which must exist)
                vid = next(iter(uncovered))
                # find any 1x1x1 candidate covering it
                picked = None
                for i, covered in enumerate(cov_sets):
                    if len(covered) == 1 and vid in covered:
                        picked = i; break
                if picked is None:
                    # as a last resort, pick any candidate that covers only uncovered part after trimming;
                    # since we cannot trim here, choose any candidate containing vid and let subset check pass next loop
                    for i, covered in enumerate(cov_sets):
                        if vid in covered:
                            # synthesize a 1x1x1 logical candidate by shrinking coverage to {vid}
                            cov_sets[i] = {vid}
                            vols[i] = 1
                            picked = i
                            break
                best_i = picked
            chosen.append(candidates[best_i])
            uncovered -= cov_sets[best_i]
        return chosen

def compress(spec, vox, emit):
    x,y,z,px,py,pz = spec
    for tz in range(0, z, pz):
        z_end = min(tz + pz, z)
        for ty in range(0, y, py):
            y_end = min(ty + py, y)
            for tx in range(0, x, px):
                x_end = min(tx + px, x)

                # Gather labels in this tile
                labels = set()
                for zz in range(tz, z_end):
                    for yy in range(ty, y_end):
                        for xx in range(tx, x_end):
                            labels.add(vox[zz][yy][xx])

                # Tile-local
                tile = [[[vox[zz][yy][xx] for xx in range(tx, x_end)]
                                              for yy in range(ty, y_end)]
                                              for zz in range(tz, z_end)]
                dz_tile = z_end - tz
                dy_tile = y_end - ty
                dx_tile = x_end - tx

                for lab in labels:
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


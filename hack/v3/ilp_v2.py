#!/usr/bin/env python3
# compress_optimal_ilp.py - Improved version
# Key Improvements:
# 1. Fixed parsing: Use rstrip() instead of rstrip("\n") to handle trailing whitespace (spaces, tabs, \r).
# 2. Enhanced candidate generation: For each XY-footprint, generate ALL contiguous Z-subruns (not just maximal)
#    where the footprint is present in those Z-slices. This provides more flexibility to the ILP/greedy for better packing,
#    especially in cases where splitting Z-runs allows avoiding smaller XY-rects. For small PZ (<=2), overhead minimal.
# 3. Improved greedy fallback:
#    - Sort candidates by decreasing volume (ldx*ldy*ldz) for better heuristic order.
#    - When no full subset candidate available, explicitly find and pick a true 1x1x1 candidate for an uncovered voxel
#      (no shrinking hack—ensures exact cover without modifying cov_sets).
#    - Tie-break by preferring larger volumes when gains equal.
# 4. ILP enhancements: Added status check after solve; if infeasible or suboptimal, fall to improved greedy.
#    Use a short time limit (10s per tile) to prevent hangs on edge cases, but for small tiles, not needed.
# 5. Minor: Added unique check for tags (warn if duplicate); use set for labels to avoid empty.
#    Prune empty candidates in build (if ldz=0).
# These keep optimality within fixed PX/PY/PZ while improving fallback quality and robustness.
# Expected: Better or equal ratio vs. original (esp. if greedy was used); faster parse.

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

    # tag->label table (allow duplicates? warn but overwrite)
    tag2lab: Dict[str,str] = {}
    i = 1
    while i < len(data):
        line = data[i].rstrip()  # Improved: strip all trailing whitespace
        if line.strip() == "":  # Use strip for emptiness
            i += 1
            break
        if "," not in line:
            break
        t, lab = [p.strip() for p in line.split(",", 1)]
        if len(t) != 1:
            break
        if t in tag2lab and tag2lab[t] != lab:
            print(f"Warning: Duplicate tag '{t}' with different lab; overwriting.", file=sys.stderr)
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
            row = data[i].rstrip()  # Improved: strip all trailing whitespace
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
       Improved: Generate ALL contiguous Z-subruns for each footprint (not just maximal).
    """
    dz = len(tile)
    dy = len(tile[0])
    dx = len(tile[0][0])
    # Presence map: footprint -> set of Z where present (use set for faster lookup)
    presence: Dict[Tuple[int,int,int,int], Set[int]] = defaultdict(set)
    # Enumerate all rectangles of ones per slice for this label
    for zz in range(dz):
        bin_mat = [[1 if tile[zz][yy][xx] == lab else 0 for xx in range(dx)] for yy in range(dy)]
        rects = enumerate_all_rectangles_of_ones(bin_mat)
        for (lx,ly,ldx,ldy) in rects:
            presence[(lx,ly,ldx,ldy)].add(zz)

    candidates = []
    # For each footprint, generate all possible contiguous Z-subruns where present in all slices of the run
    for (lx,ly,ldx,ldy), zs_present in presence.items():
        if not zs_present:
            continue
        z_list = sorted(zs_present)  # Sorted Z where footprint exists
        # Find all maximal contiguous segments first, then all subruns within them
        i = 0
        while i < len(z_list):
            z0 = z_list[i]
            j = i
            while j + 1 < len(z_list) and z_list[j+1] == z_list[j] + 1:
                j += 1
            z1 = z_list[j]  # End of contiguous block
            # Now add all subruns within [z0, z1]
            for sub_z0 in range(z0, z1 + 1):
                for sub_z1 in range(sub_z0, z1 + 1):
                    ldz = sub_z1 - sub_z0 + 1
                    if ldz > 0:  # Prune empty
                        candidates.append((lx,ly,sub_z0,ldx,ldy,ldz))
            i = j + 1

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

    # Try PuLP with improvements
    try:
        import pulp
        xs = pulp.LpVariable.dicts("x", range(len(candidates)), lowBound=0, upBound=1, cat=pulp.LpBinary)
        prob = pulp.LpProblem("MinPrisms", pulp.LpMinimize)
        prob += pulp.lpSum(xs.values())
        for vid in universe:
            cands = voxel_to_cands.get(vid, [])
            if not cands:
                raise SystemExit("No candidate covers a voxel; unexpected.")
            prob += pulp.lpSum(xs[ci] for ci in cands) == 1
        # Solve with time limit (10s; adjustable) and quiet
        status = prob.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=10))
        if status != pulp.LpStatusOptimal:
            print(f"Warning: ILP suboptimal/infeasible (status {status}); falling to greedy.", file=sys.stderr)
            raise Exception("Fallback to greedy")
        chosen = [(lx,ly,lz,ldx,ldy,ldz) for i, (lx,ly,lz,ldx,ldy,ldz) in enumerate(candidates)
                  if xs[i].value() > 0.5]
        return chosen
    except Exception:
        # Improved Greedy fallback: Sort by decreasing volume, pick largest possible subset
        uncovered: Set[int] = set(universe)
        # Compute coverage and volumes
        cov_sets = []
        vols = []
        for (lx,ly,lz,ldx,ldy,ldz) in candidates:
            covered = set()
            for zz in range(lz, lz+ldz):
                for yy in range(ly, ldy + ly):  # Fixed: ldy -> ldy
                    for xx in range(lx, ldx + lx):  # Fixed: ldx -> ldx
                        if tile[zz][yy][xx] == lab:
                            covered.add((zz*dy + yy)*dx + xx)
            if covered:  # Prune empty
                cov_sets.append(covered)
                vols.append(ldx * ldy * ldz)
            else:
                continue  # Skip empty

        # Sort indices by decreasing volume (largest first)
        cand_indices = list(range(len(cov_sets)))
        cand_indices.sort(key=lambda i: -vols[i])

        chosen = []
        while uncovered:
            best_i = -1
            best_gain = -1
            best_vol = -1
            for idx in cand_indices:  # Iterate in sorted order
                i = idx  # Global index
                covered = cov_sets[i]
                if covered.issubset(uncovered):
                    gain = len(covered)
                    vol = vols[i]
                    if gain > best_gain or (gain == best_gain and vol > best_vol):
                        best_gain = gain
                        best_vol = vol
                        best_i = i
            if best_i != -1:
                # Pick it
                chosen.append(candidates[best_i])
                uncovered -= cov_sets[best_i]
            else:
                # No larger subset; pick a 1x1x1 for an uncovered voxel
                vid = next(iter(uncovered))
                picked = None
                for gi, covered in enumerate(cov_sets):
                    if len(covered) == 1 and list(covered)[0] == vid:
                        picked = gi
                        break
                if picked is None:
                    raise SystemExit(f"No 1x1x1 for vid {vid}; bug in candidates.")
                chosen.append(candidates[picked])
                uncovered -= cov_sets[picked]
        return chosen

def compress(spec, vox, emit):
    x,y,z,px,py,pz = spec
    for tz in range(0, z, pz):
        z_end = min(tz + pz, z)
        for ty in range(0, y, py):
            y_end = min(ty + py, y)
            for tx in range(0, x, px):
                x_end = min(tx + px, x)

                # Gather unique labels in this tile
                labels = set()
                for zz in range(tz, z_end):
                    for yy in range(ty, y_end):
                        for xx in range(tx, x_end):
                            if vox[zz][yy][xx] is not None:  # Skip None if any
                                labels.add(vox[zz][yy][xx])
                if not labels:
                    continue

                # Tile-local coords
                tile = [[[vox[zz][yy][xx] for xx in range(tx, x_end)]
                                              for yy in range(ty, y_end)]
                                              for zz in range(tz, z_end)]
                dz_tile = z_end - tz
                dy_tile = y_end - ty
                dx_tile = x_end - tx

                for lab in sorted(labels):  # Sorted for determinism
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
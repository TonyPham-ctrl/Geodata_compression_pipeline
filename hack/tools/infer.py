#!/usr/bin/env python3
"""
voxel_properties.py — Analyze compressibility-related properties per parent block.

Input format:
- Line 1: x_count,y_count,z_count,parent_x,parent_y,parent_z
- Tag table: one per line "char, label", terminated by a blank line
- Then Z slices of voxel rows: for each z, Y lines of exactly X characters

Outputs:
- blocks_summary.csv
- labels_summary.csv

Usage:
  python voxel_properties.py path/to/model.txt \
      --alpha 0.5 --w1 0.4 --w2 0.3 --w3 0.3 --out-prefix stats

By default, writes: blocks_summary.csv, labels_summary.csv in current directory.
Use --out-prefix to change the filenames to <prefix>_blocks.csv and <prefix>_labels.csv
"""

import argparse
from collections import deque
import csv
import math
import sys
from typing import Dict, Tuple, List

import numpy as np


# ----------------------------- Parsing -----------------------------

def parse_model(path: str):
    """
    Returns:
      X, Y, Z, PX, PY, PZ,
      tag_to_label: dict[int_ascii] -> label str,
      grid: uint8 array of shape (Z, Y, X) with ASCII codes (0..255)
    """
    import re
    with open(path, 'rb') as f:
        # --- Header (ASCII digits and commas) ---
        header = f.readline()
        if not header:
            raise ValueError("Empty file")
        header = header.strip()  # strip CRLF
        try:
            parts = [p.strip() for p in header.decode('ascii').split(',')]
        except UnicodeDecodeError:
            raise ValueError("Header is not ASCII")
        if len(parts) != 6:
            raise ValueError(f"Bad header (need 6 comma-separated ints), got: {header!r}")
        X, Y, Z, PX, PY, PZ = map(int, parts)

        # --- Tag table (ASCII 'char, label' per line), blank line terminates ---
        tag_to_label = {}
        allowed_tags = set()
        while True:
            line = f.readline()
            if line == b'':
                raise ValueError("Unexpected EOF inside tag table")
            line = line.rstrip(b'\r\n')
            if line == b'':
                break  # end of tag table
            # allow "c, label" with arbitrary label text (UTF-8 ok)
            try:
                raw = line.decode('utf-8', errors='strict')
            except UnicodeDecodeError:
                raise ValueError(f"Non-UTF8 tag table line: {line!r}")
            p = raw.find(',')
            if p < 0:
                raise ValueError(f"Bad tag line (no comma): {raw!r}")
            t = raw[:p].strip()
            lab = raw[p+1:].strip()
            if len(t) != 1:
                raise ValueError(f"Tag must be a single character, got {t!r}")
            tag_to_label[ord(t)] = lab
            allowed_tags.add(ord(t))

        # --- Voxel data (raw bytes). Each row MUST be exactly X bytes (after CRLF trim). ---
        grid = np.empty((Z, Y, X), dtype=np.uint8)
        for zz in range(Z):
            y_read = 0
            while y_read < Y:
                row = f.readline()
                if row == b'':
                    raise ValueError(f"Unexpected EOF while reading slice z={zz} row={y_read}")
                row = row.rstrip(b'\r\n')  # remove newline/endings only
                if row == b'':             # skip completely blank separators if any
                    continue
                if len(row) != X:
                    raise ValueError(
                        f"Row byte-length {len(row)} != X {X} at z={zz}, y={y_read}. "
                        f"First 40 bytes: {row[:40]!r}"
                    )
                # Validate tags
                bad_idx = next((i for i, b in enumerate(row) if b not in allowed_tags), None)
                if bad_idx is not None:
                    b = row[bad_idx]
                    ch = chr(b) if 32 <= b < 127 else f'0x{b:02x}'
                    known = ''.join(chr(t) for t in sorted(allowed_tags) if 32 <= t < 127)
                    raise ValueError(
                        f"Unknown voxel tag byte {b} ({ch}) at z={zz}, y={y_read}, x={bad_idx}. "
                        f"Known tags: {known or sorted(allowed_tags)}"
                    )
                # Assign directly from bytes
                grid[zz, y_read, :] = np.frombuffer(row, dtype=np.uint8, count=X)
                y_read += 1

    return X, Y, Z, PX, PY, PZ, tag_to_label, grid


# ----------------------------- Helpers -----------------------------

def largest_component_fraction(mask: np.ndarray) -> Tuple[float, int]:
    """
    6-neighbor largest component fraction and component count.
    mask: (Z,Y,X) bool
    """
    Z, Y, X = mask.shape
    visited = np.zeros(mask.shape, dtype=bool)
    best = 0
    comps = 0
    # neighbor deltas
    nbrs = [(1,0,0), (-1,0,0), (0,1,0), (0,-1,0), (0,0,1), (0,0,-1)]

    for z in range(Z):
        for y in range(Y):
            for x in range(X):
                if not mask[z, y, x] or visited[z, y, x]:
                    continue
                comps += 1
                # BFS
                q = deque()
                q.append((z, y, x))
                visited[z, y, x] = True
                size = 0
                while q:
                    cz, cy, cx = q.popleft()
                    size += 1
                    for dz, dy, dx in nbrs:
                        nz, ny, nx = cz + dz, cy + dy, cx + dx
                        if 0 <= nz < Z and 0 <= ny < Y and 0 <= nx < X:
                            if mask[nz, ny, nx] and not visited[nz, ny, nx]:
                                visited[nz, ny, nx] = True
                                q.append((nz, ny, nx))
                if size > best:
                    best = size

    total = int(mask.sum())
    return (0.0 if total == 0 else best / total), comps


def surface_density(mask: np.ndarray) -> Tuple[float, float]:
    """
    Return (F2, SA_over_V) where:
      SA_over_V = exposed_faces / s   (faces per voxel, up to 6)
      F2 = min(1, SA_over_V / 6.0)
    """
    Z, Y, X = mask.shape
    m = mask
    exp = np.zeros(mask.shape, dtype=np.int16)

    # +x neighbor
    nb = np.zeros_like(m, dtype=bool); nb[:, :, 1:] = m[:, :, :-1]
    exp += (m & (~nb))
    # -x
    nb = np.zeros_like(m, dtype=bool); nb[:, :, :-1] = m[:, :, 1:]
    exp += (m & (~nb))
    # +y
    nb = np.zeros_like(m, dtype=bool); nb[:, 1:, :] = m[:, :-1, :]
    exp += (m & (~nb))
    # -y
    nb = np.zeros_like(m, dtype=bool); nb[:, :-1, :] = m[:, 1:, :]
    exp += (m & (~nb))
    # +z
    nb = np.zeros_like(m, dtype=bool); nb[1:, :, :] = m[:-1, :, :]
    exp += (m & (~nb))
    # -z
    nb = np.zeros_like(m, dtype=bool); nb[:-1, :, :] = m[1:, :, :]
    exp += (m & (~nb))

    s = m.sum()
    if s == 0:
        return 0.0, 0.0
    SA_over_V = float(exp.sum()) / float(s)
    F2 = min(1.0, SA_over_V / 6.0)
    return F2, SA_over_V


def avg_run_length_along_axis(mask: np.ndarray, axis: int) -> float:
    """
    Average length of True-runs along the given axis (0=z, 1=y, 2=x).
    Returns 0 if no runs.
    """
    Z, Y, X = mask.shape
    runs = 0
    total_len = 0

    if axis == 2:  # x
        for z in range(Z):
            for y in range(Y):
                row = mask[z, y, :]
                i = 0
                L = row.shape[0]
                while i < L:
                    if row[i]:
                        j = i + 1
                        while j < L and row[j]:
                            j += 1
                        total_len += (j - i)
                        runs += 1
                        i = j
                    else:
                        i += 1
    elif axis == 1:  # y
        for z in range(Z):
            for x in range(X):
                col = mask[z, :, x]
                i = 0
                L = col.shape[0]
                while i < L:
                    if col[i]:
                        j = i + 1
                        while j < L and col[j]:
                            j += 1
                        total_len += (j - i)
                        runs += 1
                        i = j
                    else:
                        i += 1
    else:  # axis == 0: z
        for y in range(Y):
            for x in range(X):
                col = mask[:, y, x]
                i = 0
                L = col.shape[0]
                while i < L:
                    if col[i]:
                        j = i + 1
                        while j < L and col[j]:
                            j += 1
                        total_len += (j - i)
                        runs += 1
                        i = j
                    else:
                        i += 1

    return 0.0 if runs == 0 else (total_len / runs)


def run_length_thinness(mask: np.ndarray) -> Tuple[float, Tuple[float, float, float]]:
    """
    F3 in [0,1] and the normalized average runs (rx, ry, rz).
    """
    Z, Y, X = mask.shape
    arx = avg_run_length_along_axis(mask, 2)
    ary = avg_run_length_along_axis(mask, 1)
    arz = avg_run_length_along_axis(mask, 0)
    rx = min(1.0, arx / float(X)) if X > 0 else 0.0
    ry = min(1.0, ary / float(Y)) if Y > 0 else 0.0
    rz = min(1.0, arz / float(Z)) if Z > 0 else 0.0
    F3 = 1.0 - (rx + ry + rz) / 3.0
    return F3, (rx, ry, rz)


def zslice_coherence(mask: np.ndarray) -> float:
    """
    Mean Jaccard between consecutive z-slices where union > 0.
    """
    Z = mask.shape[0]
    vals = []
    for z in range(Z - 1):
        a = mask[z]
        b = mask[z + 1]
        u = np.count_nonzero(a | b)
        if u > 0:
            inter = np.count_nonzero(a & b)
            vals.append(inter / u)
    return float(np.mean(vals)) if vals else 0.0


def anisotropy_index(mask: np.ndarray) -> float:
    """
    1 - lambda_min / lambda_max of covariance of voxel coordinates (z,y,x).
    Returns 0 if degenerate or too few voxels.
    """
    coords = np.argwhere(mask)  # (n,3) with (z,y,x)
    n = coords.shape[0]
    if n < 3:
        return 0.0
    # center
    mu = coords.mean(axis=0)
    X = coords - mu
    # covariance ~ X^T X / n  (scale cancels in ratio)
    C = (X.T @ X) / float(n)
    try:
        vals = np.linalg.eigvalsh(C)  # ascending
    except np.linalg.LinAlgError:
        return 0.0
    lam_min = float(vals[0])
    lam_max = float(vals[-1])
    if lam_max <= 1e-12:
        return 0.0
    return 1.0 - (lam_min / lam_max)


def boundary_proximity(mask: np.ndarray) -> float:
    """
    Fraction of boundary voxels (exposed faces >0) whose min distance to block faces <= 1.
    """
    Z, Y, X = mask.shape
    # reuse exposure computation from surface_density
    m = mask
    exp = np.zeros(mask.shape, dtype=np.int16)
    nb = np.zeros_like(m, dtype=bool); nb[:, :, 1:] = m[:, :, :-1]; exp += (m & (~nb))
    nb = np.zeros_like(m, dtype=bool); nb[:, :, :-1] = m[:, :, 1:]; exp += (m & (~nb))
    nb = np.zeros_like(m, dtype=bool); nb[:, 1:, :] = m[:, :-1, :]; exp += (m & (~nb))
    nb = np.zeros_like(m, dtype=bool); nb[:, :-1, :] = m[:, 1:, :]; exp += (m & (~nb))
    nb = np.zeros_like(m, dtype=bool); nb[1:, :, :] = m[:-1, :, :]; exp += (m & (~nb))
    nb = np.zeros_like(m, dtype=bool); nb[:-1, :, :] = m[1:, :, :]; exp += (m & (~nb))
    boundary = m & (exp > 0)
    bcount = int(boundary.sum())
    if bcount == 0:
        return 0.0
    zz = np.arange(Z).reshape(Z, 1, 1)
    yy = np.arange(Y).reshape(1, Y, 1)
    xx = np.arange(X).reshape(1, 1, X)
    dist_z = np.minimum(zz, Z - 1 - zz)
    dist_y = np.minimum(yy, Y - 1 - yy)
    dist_x = np.minimum(xx, X - 1 - xx)
    d = np.minimum(dist_z, dist_y)
    d = np.minimum(d, dist_x)
    near = boundary & (d <= 1)
    return float(near.sum()) / float(bcount)


def rect_density_proxy(mask: np.ndarray) -> float:
    """
    For each z, build 2D rectangles by merging identical X-runs across rows.
    Return weighted mean over z of (#rectangles_z / max(1, voxels_of_label_in_z)).
    (Fast proxy for "candidate conflict density".)
    """
    Z, Y, X = mask.shape
    acc = 0.0
    wsum = 0.0
    for z in range(Z):
        slice_mask = mask[z]
        # build runs per row
        runs_by_row: List[List[Tuple[int, int]]] = []
        s_z = int(slice_mask.sum())
        if s_z == 0:
            continue
        for y in range(Y):
            row = slice_mask[y]
            runs: List[Tuple[int, int]] = []
            i = 0
            while i < X:
                if row[i]:
                    j = i + 1
                    while j < X and row[j]:
                        j += 1
                    runs.append((i, j))  # [i, j)
                    i = j
                else:
                    i += 1
            runs_by_row.append(runs)

        # merge equal runs vertically into rectangles
        open_rects: Dict[Tuple[int, int], Tuple[int, int, int, int]] = {}  # (x0,x1)->(x0,x1,y0,y1)
        rects_cnt = 0
        for y in range(Y):
            seen = set()
            for seg in (runs_by_row[y] if y < len(runs_by_row) else []):
                key = (seg[0], seg[1])
                seen.add(key)
                if key in open_rects:
                    x0, x1, y0, y1 = open_rects[key]
                    open_rects[key] = (x0, x1, y0, y1 + 1)
                else:
                    open_rects[key] = (seg[0], seg[1], y, y + 1)
            # finalize those not seen
            to_close = [k for k in open_rects.keys() if k not in seen]
            rects_cnt += len(to_close)
            for k in to_close:
                del open_rects[k]
        rects_cnt += len(open_rects)  # close remaining

        acc += rects_cnt / float(s_z)
        wsum += 1.0

    return (acc / wsum) if wsum > 0 else 0.0


# ----------------------------- Metrics per block -----------------------------

def fm_mix_from_counts(counts: Dict[int, int]) -> Tuple[float, int, int, float]:
    """
    Normalized entropy H / Hmax. Also returns (K, dominant_tag, dominant_fraction).
    """
    total = sum(counts.values())
    if total == 0:
        return 0.0, 0, -1, 0.0
    K = sum(1 for c in counts.values() if c > 0)
    if K <= 1:
        dom_tag = max(counts, key=lambda k: counts[k]) if counts else -1
        return 0.0, K, dom_tag, 1.0
    H = 0.0
    dom_tag = None
    dom_frac = 0.0
    for tag, c in counts.items():
        if c <= 0:
            continue
        p = c / total
        H -= p * math.log(p)
        if p > dom_frac:
            dom_frac = p
            dom_tag = tag
    Hmax = math.log(K)
    return (H / Hmax), K, dom_tag, dom_frac


def analyze_block(block: np.ndarray,
                  tag_to_label: Dict[int, str],
                  alpha: float, w1: float, w2: float, w3: float,
                  degree_ref: float = 20.0):
    """
    Compute all metrics for a single parent block.

    Returns:
      block_summary: dict
      per_label_rows: list of dicts (one per label present)
    """
    Z, Y, X = block.shape
    # counts per tag
    unique, counts = np.unique(block, return_counts=True)
    counts_map = {int(t): int(c) for t, c in zip(unique.tolist(), counts.tolist())}

    FM_mix, K, dom_tag, dom_frac = fm_mix_from_counts(counts_map)
    dom_label = tag_to_label.get(dom_tag, chr(dom_tag) if dom_tag >= 0 else "")

    # per-label shape metrics
    FM_shape_block = 0.0
    per_label_rows = []
    total_vox = float(block.size)

    for tag, c in counts_map.items():
        if c <= 0:
            continue
        label = tag_to_label.get(tag, chr(tag))
        mask = (block == tag)

        s = int(mask.sum())
        if s == 0:
            continue

        # F1: largest-component fraction → fragmentation 1 - fmax
        fmax, components = largest_component_fraction(mask)
        F1 = 1.0 - fmax

        # F2: surface density
        F2, sav = surface_density(mask)

        # F3: run-length thinness
        F3, (rx, ry, rz) = run_length_thinness(mask)

        # FM_shape(label)
        denom = (w1 + w2 + w3) if (w1 + w2 + w3) > 0 else 1.0
        FM_shape_label = (w1 * F1 + w2 * F2 + w3 * F3) / denom

        # Extras
        zc = zslice_coherence(mask)
        ai = anisotropy_index(mask)
        bp = boundary_proximity(mask)
        rd = rect_density_proxy(mask)

        frac = s / total_vox  # p_l in block
        FM_shape_block += frac * FM_shape_label

        per_label_rows.append({
            "label": label,
            "tag": chr(tag),
            "voxels": s,
            "fraction_in_block": frac,
            "components": components,
            "largest_component_fraction": fmax,
            "F1_frag": F1,
            "SA_per_voxel": sav,
            "F2_surface": F2,
            "avg_run_x_norm": rx,
            "avg_run_y_norm": ry,
            "avg_run_z_norm": rz,
            "F3_thinness": F3,
            "FM_shape_label": FM_shape_label,
            "Zslice_coherence": zc,
            "anisotropy_index": ai,
            "boundary_proximity": bp,
            "rect_density_proxy": rd
        })

    FM = alpha * FM_mix + (1.0 - alpha) * FM_shape_block

    block_summary = {
        "FM_total": FM,
        "FM_mix": FM_mix,
        "FM_shape_block": FM_shape_block,
        "labels_present": K,
        "dominant_label": dom_label,
        "dominant_fraction": dom_frac
    }
    return block_summary, per_label_rows


# ----------------------------- Main -----------------------------

def main():
    ap = argparse.ArgumentParser(description="Compute fragmentation and related properties per parent block.")
    ap.add_argument("input", help="Path to voxel model file")
    ap.add_argument("--alpha", type=float, default=0.5, help="Blend weight for FM = alpha*FM_mix + (1-alpha)*FM_shape_block")
    ap.add_argument("--w1", type=float, default=0.4, help="Weight for F1 (1 - largest component fraction)")
    ap.add_argument("--w2", type=float, default=0.3, help="Weight for F2 (surface density)")
    ap.add_argument("--w3", type=float, default=0.3, help="Weight for F3 (run-length thinness)")
    ap.add_argument("--out-prefix", default=None, help="If set, write <prefix>_blocks.csv and <prefix>_labels.csv")
    args = ap.parse_args()

    X, Y, Z, PX, PY, PZ, tag_to_label, grid = parse_model(args.input)

    # Prepare CSVs
    if args.out_prefix:
        blocks_csv = f"{args.out_prefix}_blocks.csv"
        labels_csv = f"{args.out_prefix}_labels.csv"
    else:
        blocks_csv = "blocks_summary.csv"
        labels_csv = "labels_summary.csv"

    with open(blocks_csv, "w", newline="") as fb, open(labels_csv, "w", newline="") as fl:
        bw = csv.DictWriter(fb, fieldnames=[
            "block_ix", "block_iy", "block_iz",
            "tx", "ty", "tz",
            "FM_total", "FM_mix", "FM_shape_block",
            "labels_present", "dominant_label", "dominant_fraction"
        ])
        lw = csv.DictWriter(fl, fieldnames=[
            "block_ix", "block_iy", "block_iz",
            "tx", "ty", "tz",
            "label", "tag",
            "voxels", "fraction_in_block",
            "components", "largest_component_fraction", "F1_frag",
            "SA_per_voxel", "F2_surface",
            "avg_run_x_norm", "avg_run_y_norm", "avg_run_z_norm", "F3_thinness",
            "FM_shape_label",
            "Zslice_coherence", "anisotropy_index", "boundary_proximity",
            "rect_density_proxy"
        ])
        bw.writeheader()
        lw.writeheader()

        # Iterate parent blocks
        nbx = X // PX
        nby = Y // PY
        nbz = Z // PZ

        for iz in range(nbz):
            z0 = iz * PZ
            z1 = z0 + PZ
            for iy in range(nby):
                y0 = iy * PY
                y1 = y0 + PY
                for ix in range(nbx):
                    x0 = ix * PX
                    x1 = x0 + PX
                    block = grid[z0:z1, y0:y1, x0:x1]

                    block_summary, per_label_rows = analyze_block(
                        block, tag_to_label,
                        alpha=args.alpha, w1=args.w1, w2=args.w2, w3=args.w3
                    )

                    bw.writerow({
                        "block_ix": ix, "block_iy": iy, "block_iz": iz,
                        "tx": x0, "ty": y0, "tz": z0,
                        **block_summary
                    })

                    for row in per_label_rows:
                        lw.writerow({
                            "block_ix": ix, "block_iy": iy, "block_iz": iz,
                            "tx": x0, "ty": y0, "tz": z0,
                            **row
                        })

    print(f"[ok] Wrote {blocks_csv} and {labels_csv}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[error] {e}", file=sys.stderr)
        sys.exit(1)

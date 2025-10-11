
# compress_maxrect.py
# Greedy 2D Max-Rectangle per Z-slice + exact Z-stacking inside each parent tile.
# Reads spec from stdin, writes CSV "X,Y,Z,DX,DY,DZ,LAB" to stdout.
#
# Heuristic often yields fewer blocks than simple run-length/row merge,
# while respecting parent tile boundaries (px,py,pz).

from typing import List, Tuple, Dict
import sys

def parse_spec_from_stdin() -> Tuple[Tuple[int,int,int,int,int,int], List[List[List[str]]]]:
    """
    Spec format:
      1) First line: x,y,z,px,py,pz
      2) Optional lines: <tag>, <label>
      3) Blank line
      4) Then z slices, each with y rows of exactly x characters (tags). Optionally a blank line between slices.
    Returns:
      (x,y,z,px,py,pz), vox[z][y][x] : label strings
    """
    data = sys.stdin.read().splitlines()
    if not data:
        raise SystemExit("empty input")
    header = data[0].strip()
    parts = [p.strip() for p in header.split(",")]
    if len(parts) != 6:
        raise SystemExit("bad header (expected 6 comma-separated ints)")
    x, y, z, px, py, pz = map(int, parts)

    # Parse tag->label table
    tag2lab: Dict[str, str] = {}
    i = 1
    while i < len(data):
        line = data[i].rstrip("\n")
        if line == "":
            i += 1
            break
        if "," not in line:
            # If we hit a non-comma line, stop tag table
            break
        t, lab = [p.strip() for p in line.split(",", 1)]
        if len(t) != 1:
            # Non-tag line => end tag table
            break
        tag2lab[t] = lab
        i += 1

    # Read voxel slices
    vox: List[List[List[str]]] = [[[None for _ in range(x)] for _ in range(y)] for _ in range(z)]
    zz = 0
    while i < len(data) and zz < z:
        # Skip empty lines between slices
        while i < len(data) and data[i].strip() == "":
            i += 1
        if i >= len(data):
            break
        # read y rows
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

def largest_rectangle_of_ones(bin_mat: List[List[int]]) -> Tuple[int,int,int,int,int]:
    """
    Given a binary matrix (rows = Y, cols = X), find the largest axis-aligned rectangle
    fully of ones. Returns (area, x0, y0, dx, dy). If no ones, returns (0,0,0,0,0).
    Uses the classic "largest rectangle in histogram" per row technique.
    """
    if not bin_mat:
        return (0,0,0,0,0)
    rows = len(bin_mat)
    cols = len(bin_mat[0])
    heights = [0]*cols
    best_area = 0
    best = (0,0,0,0,0)
    for r in range(rows):
        # update histogram heights
        row = bin_mat[r]
        for c in range(cols):
            heights[c] = heights[c] + 1 if row[c] else 0
        # largest rectangle in histogram with coordinate recovery
        stack = []  # will store indices of increasing heights
        c = 0
        while c <= cols:
            cur_h = heights[c] if c < cols else 0
            if not stack or cur_h >= heights[stack[-1]]:
                stack.append(c)
                c += 1
            else:
                top = stack.pop()
                h = heights[top]
                left = stack[-1] + 1 if stack else 0
                right = c - 1
                width = right - left + 1
                area = h * width
                if area > best_area and h > 0:
                    # bottom row is r, so top row = r - h + 1
                    y0 = r - h + 1
                    x0 = left
                    dx = width
                    dy = h
                    best_area = area
                    best = (area, x0, y0, dx, dy)
    return best

def decompose_slice_to_rectangles(bin_mat: List[List[int]]) -> List[Tuple[int,int,int,int]]:
    """
    Repeatedly extract the largest 1-rectangle and zero it out until no ones remain.
    Returns list of rectangles as (x0, y0, dx, dy).
    """
    rects: List[Tuple[int,int,int,int]] = []
    # Count ones quickly
    ones = sum(sum(row) for row in bin_mat)
    if ones == 0:
        return rects
    rows, cols = len(bin_mat), len(bin_mat[0])
    while True:
        area, x0, y0, dx, dy = largest_rectangle_of_ones(bin_mat)
        if area == 0:
            break
        # zero out chosen rectangle
        for yy in range(y0, y0+dy):
            row = bin_mat[yy]
            for xx in range(x0, x0+dx):
                if row[xx] == 1:
                    row[xx] = 0
                    ones -= 1
        rects.append((x0, y0, dx, dy))
        if ones == 0:
            break
    return rects

def compress_tile_for_label(tile: List[List[List[str]]], label: str) -> List[List[Tuple[int,int,int,int]]]:
    """
    For a given tile vox[z][y][x] and a target label, return rectangles per z-slice:
      rects_by_z[z_local] = [(x0,y0,dx,dy), ...]
    """
    dz = len(tile)
    dy = len(tile[0])
    dx = len(tile[0][0])
    rects_by_z: List[List[Tuple[int,int,int,int]]] = [[] for _ in range(dz)]
    for zz in range(dz):
        # Build binary matrix for this slice
        bin_mat = [[1 if tile[zz][yy][xx] == label else 0 for xx in range(dx)] for yy in range(dy)]
        rects = decompose_slice_to_rectangles(bin_mat)
        rects_by_z[zz] = rects
    return rects_by_z

def stack_rectangles_along_z(rects_by_z: List[List[Tuple[int,int,int,int]]]) -> List[Tuple[int,int,int,int,int]]:
    """
    Given per-z rectangles (x0,y0,dx,dy), stack identical footprints across consecutive z.
    Returns [(x0,y0,dx,dy,dz)] in tile-local coordinates.
    """
    active: Dict[Tuple[int,int,int,int], Tuple[int,int,int,int,int]] = {}
    prisms: List[Tuple[int,int,int,int,int]] = []
    dz_total = len(rects_by_z)
    for zz in range(dz_total):
        present = set()
        for (x0,y0,dx,dy) in rects_by_z[zz]:
            key = (x0,y0,dx,dy)
            present.add(key)
            if key in active:
                # extend
                a = active[key]
                active[key] = (a[0], a[1], a[2], a[3], a[4]+1)
            else:
                active[key] = (x0,y0,dx,dy,1)
        # finalize those not present in this layer
        to_finalize = [k for k in list(active.keys()) if k not in present]
        for k in to_finalize:
            prisms.append(active[k])
            del active[k]
    # flush
    for k in list(active.keys()):
        prisms.append(active[k])
        del active[k]
    return prisms

def compress(spec, vox):
    x,y,z,px,py,pz = spec
    # Process per parent tile to respect boundaries
    for tz in range(0, z, pz):
        z_end = min(tz + pz, z)
        for ty in range(0, y, py):
            y_end = min(ty + py, y)
            for tx in range(0, x, px):
                x_end = min(tx + px, x)

                # Collect labels present in this tile
                labels = set()
                for zz in range(tz, z_end):
                    for yy in range(ty, y_end):
                        for xx in range(tx, x_end):
                            labels.add(vox[zz][yy][xx])

                # Build a small 3D view (tile-local)
                tile = [[[vox[zz][yy][xx] for xx in range(tx, x_end)]
                                            for yy in range(ty, y_end)]
                                            for zz in range(tz, z_end)]
                # For each label, decompose each z-slice into rectangles
                for lab in labels:
                    rects_by_z = compress_tile_for_label(tile, lab)
                    prisms = stack_rectangles_along_z(rects_by_z)
                    # Emit prisms in world coordinates
                    for (lx,ly,ldx,ldy,ldz) in prisms:
                        X = tx + lx
                        Y = ty + ly
                        Z = tz + 0  # local z start implicit per stacking order
                        # We need to know slice start for each prism; maintain cursor as we stacked from first slice onward.
                        # But stack_rectangles_along_z returns dz from first slice—it starts a prism when it first appears.
                        # To track Z properly, we must run stacking on the per-z sequence and track start indices.
                        pass

def compress_and_emit(spec, vox, emit):
    x,y,z,px,py,pz = spec
    for tz in range(0, z, pz):
        z_end = min(tz + pz, z)
        for ty in range(0, y, py):
            y_end = min(ty + py, y)
            for tx in range(0, x, px):
                x_end = min(tx + px, x)

                # Labels in this tile
                labels = set()
                for zz in range(tz, z_end):
                    for yy in range(ty, y_end):
                        for xx in range(tx, x_end):
                            labels.add(vox[zz][yy][xx])

                # Build tile-local view
                tile = [[[vox[zz][yy][xx] for xx in range(tx, x_end)]
                                            for yy in range(ty, y_end)]
                                            for zz in range(tz, z_end)]
                dz_tile = z_end - tz

                for lab in labels:
                    rects_by_z = compress_tile_for_label(tile, lab)

                    # Z-stacking with start-index tracking
                    active: Dict[Tuple[int,int,int,int], Tuple[int,int]] = {}  # key -> z_start, dz
                    for z_local in range(dz_tile):
                        present = set()
                        for (lx,ly,ldx,ldy) in rects_by_z[z_local]:
                            key = (lx,ly,ldx,ldy)
                            present.add(key)
                            if key in active:
                                z0, dzacc = active[key]
                                active[key] = (z0, dzacc+1)
                            else:
                                active[key] = (z_local, 1)
                        # finalize keys not present
                        for k in list(active.keys()):
                            if k not in present:
                                z0, dzacc = active[k]
                                X = tx + k[0]
                                Y = ty + k[1]
                                Z = tz + z0
                                emit(X, Y, Z, k[2], k[3], dzacc, lab)
                                del active[k]
                    # flush remainings
                    for k, (z0, dzacc) in list(active.items()):
                        X = tx + k[0]
                        Y = ty + k[1]
                        Z = tz + z0
                        emit(X, Y, Z, k[2], k[3], dzacc, lab)
                    active.clear()

def main():
    spec, vox = parse_spec_from_stdin()
    def emit(X,Y,Z,DX,DY,DZ,LAB):
        # CSV row
        sys.stdout.write(f"{X},{Y},{Z},{DX},{DY},{DZ},{LAB}\n")
    compress_and_emit(spec, vox, emit)

if __name__ == "__main__":
    main()

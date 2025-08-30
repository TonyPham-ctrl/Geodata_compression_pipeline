import argparse, csv

def parse_spec(path):
    # Parse the voxel specification file.
    # Returns: (dimensions, parent block size), voxel 3D array.
    with open(path, 'r', newline='') as f:
        # First line must be six integers: x,y,z,px,py,pz
        head = f.readline().strip()
        x,y,z,px,py,pz = map(int, head.split(','))

        # Optional mapping from single-character tags to labels
        tag2lab = {}
        while True:
            pos = f.tell()
            line = f.readline()
            if not line:   # End of file
                break
            line = line.rstrip('\n')
            if line == '': # Empty line → end of mapping section
                break
            if ',' not in line:  # Not a mapping line → rewind
                f.seek(pos); break
            # Split line into tag and label
            t, lab = [p.strip() for p in line.split(',', 1)]
            if len(t) != 1:
                raise SystemExit(f"Bad tag: {t}")
            tag2lab[t] = lab

        # Allocate a 3D voxel array of size z × y × x
        vox = [[[None for _ in range(x)] for _ in range(y)] for _ in range(z)]
        for zz in range(z):      # Loop over slices
            for yy in range(y):  # Loop over rows
                row = f.readline().rstrip('\n')
                if len(row) != x:
                    raise SystemExit(f"Row len {len(row)} != x {x}")
                # Fill voxel row, map char to label if available
                for xx,ch in enumerate(row):
                    vox[zz][yy][xx] = tag2lab.get(ch, ch)

            # Optional blank line separating slices
            p = f.tell()
            sep = f.readline()
            if sep and sep.strip()!='':
                f.seek(p)

    # Return dimensions and voxel array
    return (x,y,z,px,py,pz), vox


def validate(spec, vox, out_path):
    # Validate the compressed CSV output against the voxel grid.
    x,y,z,px,py,pz = spec
    # Track visited voxels to detect overlap/uncovered
    visited = [[[False]*x for _ in range(y)] for _ in range(z)]
    blocks = 0

    with open(out_path, 'r', newline='') as f:
        rdr = csv.reader(f)
        for row in rdr:
            blocks += 1
            # Parse block position and size
            X,Y,Z,DX,DY,DZ = map(int, row[:6])
            LAB = row[6]

            # Check block does not cross parent-block boundaries
            if (X//px)!=((X+DX-1)//px) or (Y//py)!=((Y+DY-1)//py) or (Z//pz)!=((Z+DZ-1)//pz):
                raise SystemExit(f"[INVALID] crosses parent boundary: {row}")

            # Iterate through all voxels in this block
            for zz in range(Z, Z+DZ):
                for yy in range(Y, Y+DY):
                    for xx in range(X, X+DX):
                        # Bounds check
                        if not (0<=xx<x and 0<=yy<y and 0<=zz<z):
                            raise SystemExit(f"[INVALID] out of bounds: {row}")
                        # Overlap check
                        if visited[zz][yy][xx]:
                            raise SystemExit(f"[INVALID] overlap at {(xx,yy,zz)} by {row}")
                        # Label consistency check
                        if vox[zz][yy][xx] != LAB:
                            raise SystemExit(
                                f"[INVALID] label mismatch at {(xx,yy,zz)}: "
                                f"expected {vox[zz][yy][xx]}, got {LAB}"
                            )
                        # Mark voxel as covered
                        visited[zz][yy][xx] = True

    # Ensure no voxel is left uncovered
    for zz in range(z):
        for yy in range(y):
            for xx in range(x):
                if not visited[zz][yy][xx]:
                    raise SystemExit(f"[INVALID] uncovered voxel at {(xx,yy,zz)}")

    # Compute compression statistics
    total = x*y*z
    comp = (1 - blocks/total) * 100.0
    print(f"[OK] blocks={blocks}/{total}  Compression={comp:.4f}%")


if __name__ == "__main__":
    # Command-line interface
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Path to voxel spec file")
    ap.add_argument("--output", required=True, help="Path to compressed CSV file")
    args = ap.parse_args()

    # Parse input spec and validate output CSV
    spec, vox = parse_spec(args.input)
    validate(spec, vox, args.output)

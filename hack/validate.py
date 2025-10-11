import argparse, csv
import os

def parse_spec(path):
    with open(path, 'r', newline='') as f:
        head = f.readline().strip()
        x,y,z,px,py,pz = map(int, head.split(','))
        print(f"Debug: Parsed header: X={x}, Y={y}, Z={z}, PX={px}, PY={py}, PZ={pz}")  # Debug
        tag2lab = {}
        line_num = 2  # After header
        while True:
            pos = f.tell()
            line = f.readline().rstrip()  # Strip all trailing whitespace
            line_num += 1
            if not line:
                print(f"Debug: EOF during tag parsing at line ~{line_num}")
                break
            line_stripped = line.strip()
            if line_stripped == '':
                print(f"Debug: Empty line during tags at ~{line_num}; assuming end of tags")
                break
            if ',' not in line:
                f.seek(pos)
                print(f"Debug: No comma in line ~{line_num}; end of tags")
                break
            parts = [p.strip() for p in line.split(',', 1)]
            if len(parts) < 2:
                f.seek(pos)
                break
            t, lab = parts
            if len(t) != 1:
                raise SystemExit(f"Bad tag: {t} at line ~{line_num}")
            tag2lab[t] = lab
            print(f"Debug: Tag {t} -> {lab}")  # Debug; comment if many tags
        print(f"Debug: Found {len(tag2lab)} tags")  # Debug
        vox = [[[None for _ in range(x)] for _ in range(y)] for _ in range(z)]
        slices_read = 0
        for zz in range(z):
            # Skip whitespace-only lines before this slice
            skipped = 0
            while True:
                pos = f.tell()
                line = f.readline().rstrip()
                line_num += 1
                skipped += 1
                if not line:
                    print(f"Debug: EOF before slice {zz} after {skipped} skipped lines")
                    if zz == 0:
                        raise SystemExit(f"unexpected EOF before first slice at line ~{line_num}")
                    else:
                        print(f"Warning: Partial parse: Read {slices_read} / {z} slices. File may be truncated.")
                        # Pad remaining slices with None or raise; for now, break and warn in validate
                        break  # Exit for zz loop
                line_stripped = line.strip()
                if line_stripped != '':
                    f.seek(pos)
                    print(f"Debug: Found start of slice {zz} after {skipped} skipped lines")
                    break
            if f.tell() == pos and not line:  # Still at EOF
                break
            # Read Y consecutive full rows for this slice
            rows_read = 0
            for yy in range(y):
                row = f.readline().rstrip()
                line_num += 1
                if len(row) != x:
                    raise SystemExit(f"Row len {len(row)} != x {x} at slice {zz}, row {yy} (line ~{line_num})")
                for xx, ch in enumerate(row):
                    vox[zz][yy][xx] = tag2lab.get(ch, ch)
                rows_read += 1
            print(f"Debug: Read slice {zz}: {rows_read}/{y} rows")  # Debug
            slices_read += 1
        if slices_read < z:
            print(f"Warning: Only read {slices_read}/{z} slices. Validation may fail due to uncovered voxels.")
        print(f"Debug: Total slices read: {slices_read}/{z}. File size: {os.path.getsize(path)} bytes")  # Debug
        return (x,y,z,px,py,pz), vox

def validate(spec, vox, out_path):
    x,y,z,px,py,pz = spec
    visited = [[[False]*x for _ in range(y)] for _ in range(z)]
    blocks = 0
    with open(out_path, 'r', newline='') as f:
        rdr = csv.reader(f)
        for row in rdr:
            blocks += 1
            X,Y,Z,DX,DY,DZ = map(int, row[:6])
            LAB = row[6]
            if (X//px)!=((X+DX-1)//px) or (Y//py)!=((Y+DY-1)//py) or (Z//pz)!=((Z+DZ-1)//pz):
                raise SystemExit(f"[INVALID] crosses parent boundary: {row}")
            for zz in range(Z, Z+DZ):
                if zz >= z:  # Handle if Z prisms go beyond parsed slices
                    raise SystemExit(f"[INVALID] prism Z-range {Z}-{Z+DZ} exceeds parsed slices {z}: {row}")
                for yy in range(Y, Y+DY):
                    if yy >= y:
                        raise SystemExit(f"[INVALID] prism Y-range {Y}-{Y+DY} exceeds {y}: {row}")
                    for xx in range(X, X+DX):
                        if not (0<=xx<x and 0<=yy<y and 0<=zz<z):
                            raise SystemExit(f"[INVALID] out of bounds: {row}")
                        if visited[zz][yy][xx]:
                            raise SystemExit(f"[INVALID] overlap at {(xx,yy,zz)} by {row}")
                        if vox[zz][yy][xx] is None:  # Unparsed voxel (truncated file)
                            raise SystemExit(f"[INVALID] label mismatch at {(xx,yy,zz)}: expected data, but slice truncated, got {LAB}")
                        if vox[zz][yy][xx] != LAB:
                            raise SystemExit(
                                f"[INVALID] label mismatch at {(xx,yy,zz)}: "
                                f"expected {vox[zz][yy][xx]}, got {LAB}"
                            )
                        visited[zz][yy][xx] = True
    # Check coverage, but only up to parsed slices (warn if partial)
    uncovered_count = 0
    for zz in range(z):
        for yy in range(y):
            for xx in range(x):
                if vox[zz][yy][xx] is None:
                    uncovered_count += 1  # Truncated
                    continue
                if not visited[zz][yy][xx]:
                    raise SystemExit(f"[INVALID] uncovered voxel at {(xx,yy,zz)}")
    total_parsed = x * y * slices_read if 'slices_read' in locals() else x*y*z  # From parse
    if uncovered_count > 0:
        print(f"Warning: {uncovered_count} voxels in unparsed slices; partial validation.")
    else:
        total = x*y*z
        comp = (1 - blocks/total) * 100.0
        print(f"[OK] blocks={blocks}/{total} Compression={comp:.4f}%")
    if blocks == 0:
        print("Warning: No prisms in output; check compressor.")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    spec, vox = parse_spec(args.input)
    validate(spec, vox, args.output)
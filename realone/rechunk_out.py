#!/usr/bin/env python3
# usage: python rechunk_out.py input.csv out.csv fixed.csv
import sys
from collections import defaultdict

def read_header(p):
    with open(p,'r',encoding='utf-8',errors='ignore') as f:
        x,y,z,px,py,pz = map(int, f.readline().strip().split(','))
    return x,y,z,px,py,pz

def parse_line(raw):
    k = raw.rfind(',')
    if k < 0: raise ValueError(f"bad line: {raw}")
    left, label = raw[:k], raw[k+1:].strip()
    x,y,z,dx,dy,dz = map(int, left.split(','))
    return x,y,z,dx,dy,dz,label

def fmt_line(x,y,z,dx,dy,dz,label):
    return f"{x},{y},{z},{dx},{dy},{dz},{label}\n"

def main(inp_csv, out_csv, fixed_csv):
    x,y,z,px,py,pz = read_header(inp_csv)
    buckets = defaultdict(list)  # chunk_id -> list of lines

    with open(out_csv,'r',encoding='utf-8',errors='ignore') as f:
        for raw in f:
            if not raw or raw[0] in '#\r\n': continue
            x0,y0,z0,dx,dy,dz,label = parse_line(raw)
            # 仅处理 z 方向跨界；假定 x/y 已不跨 parent（否则同理再拆）
            c0 = z0 // pz
            c1 = (z0 + dz - 1) // pz
            if c0 == c1:
                buckets[c0].append(fmt_line(x0,y0,z0,dx,dy,dz,label))
            else:
                # split at boundary
                z_cut = (c0 + 1) * pz
                dzA = z_cut - z0
                dzB = dz - dzA
                # 段A落在 c0
                buckets[c0].append(fmt_line(x0,y0,z0,dx,dy,dzA,label))
                # 段B落在 c1（及之后可能还跨，循环拆分）
                z_next = z0 + dzA
                dz_rem = dzB
                while dz_rem > 0:
                    cid = z_next // pz
                    z_cut = (cid + 1) * pz
                    take = min(dz_rem, z_cut - z_next)
                    buckets[cid].append(fmt_line(x0,y0,z_next,dx,dy,take,label))
                    z_next += take
                    dz_rem -= take

    with open(fixed_csv,'w',encoding='utf-8',errors='ignore') as g:
        # 串流输出：按 chunk 递增
        max_c = max(buckets) if buckets else -1
        for cid in range(max_c + 1):
            for line in buckets.get(cid, []):
                g.write(line)

    print(f"[OK] wrote streaming-safe file -> {fixed_csv}")

if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python rechunk_out.py <input.csv> <out.csv> <fixed.csv>")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2], sys.argv[3])

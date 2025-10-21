#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 用法：python check_chunks_streaming.py <input.csv> <out.csv>
# 重点校验：块是否按 z-chunk 串流输出；每个 chunk 结束时体积是否刚好等于需要值。

import sys
from pathlib import Path

def read_header(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        line = f.readline().strip()
    xcnt, ycnt, zcnt, px, py, pz = map(int, line.split(","))
    return xcnt, ycnt, zcnt, px, py, pz

def data_lines(fp):
    ln = 0
    for raw in fp:
        ln += 1
        if not raw or raw[0] in "#\r\n":
            continue
        yield ln, raw.rstrip("\r\n")

def parse_out(raw):
    k = raw.rfind(",")
    if k < 0:
        raise ValueError(f"bad line: {raw}")
    left = raw[:k]
    x,y,z,dx,dy,dz = map(int, left.split(","))
    return x,y,z,dx,dy,dz

def main(in_csv, out_csv):
    xcnt, ycnt, zcnt, px, py, pz = read_header(in_csv)
    need_per_chunk = xcnt * ycnt * pz
    total_chunks = zcnt // pz

    cur_chunk = 0
    cur_vol = 0
    seen_any = False

    with open(out_csv, "r", encoding="utf-8", errors="ignore") as f:
        for ln, raw in data_lines(f):
            try:
                x,y,z,dx,dy,dz = parse_out(raw)
            except Exception as e:
                print(f"[ERROR] line {ln}: {e}", file=sys.stderr)
                sys.exit(1)

            # 基础边界（可选）
            if not (0 <= x < xcnt and 0 <= y < ycnt and 0 <= z < zcnt):
                print(f"[ERROR] line {ln}: start out of bounds", file=sys.stderr); sys.exit(1)
            if x+dx > xcnt or y+dy > ycnt or z+dz > zcnt:
                print(f"[ERROR] line {ln}: end out of bounds", file=sys.stderr); sys.exit(1)
            # 不能跨 parent 边界
            if (x//px) != ((x+dx-1)//px) or (y//py) != ((y+dy-1)//py) or (z//pz) != ((z+dz-1)//pz):
                print(f"[ERROR] line {ln}: block crosses a parent/chunk boundary", file=sys.stderr); sys.exit(1)

            cid = z // pz
            vol = dx*dy*dz

            if not seen_any:
                # 第一行决定起始 chunk
                cur_chunk = cid
                seen_any = True

            if cid < cur_chunk:
                print(f"[STREAM] line {ln}: saw chunk {cid} after chunk {cur_chunk} (went backwards) -> INVALID", file=sys.stderr)
                sys.exit(1)

            if cid > cur_chunk:
                # 新 chunk 开始，先结算旧 chunk
                if cur_vol != need_per_chunk:
                    print(f"[STREAM] chunk {cur_chunk} ended too early at line {ln}: need={need_per_chunk}, got={cur_vol}", file=sys.stderr)
                    sys.exit(1)
                cur_chunk = cid
                cur_vol = 0

            cur_vol += vol
            if cur_vol > need_per_chunk:
                print(f"[STREAM] chunk {cur_chunk} overfilled at line {ln}: got={cur_vol} > need={need_per_chunk}", file=sys.stderr)
                sys.exit(1)

    # 文件结束时，最后一个 chunk 也要刚好满
    if seen_any:
        if cur_vol != need_per_chunk:
            print(f"[STREAM] final chunk {cur_chunk} incomplete at EOF: need={need_per_chunk}, got={cur_vol}", file=sys.stderr)
            sys.exit(1)

    # 如果存在多个 chunk，还应确认总数
    if total_chunks > 0:
        print(f"[OK] streaming order valid; per-chunk volume satisfied (need={need_per_chunk}); pz={pz}, total_chunks={total_chunks}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python check_chunks_streaming.py <input.csv> <out.csv>")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])

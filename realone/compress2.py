#!/usr/bin/env python3
import sys
import os
import time
from typing import List, Tuple, Dict
from dataclasses import dataclass
from multiprocessing import get_context, cpu_count

@dataclass
class Block:
    x: int
    y: int
    z: int
    dx: int
    dy: int
    dz: int
    label: str
    def volume(self):
        return self.dx * self.dy * self.dz

class BlockCompressor:
    def __init__(self, start_block=None, end_block=None, output_file='output.csv'):
        self.x_count = 0
        self.y_count = 0
        self.z_count = 0
        self.parent_x = 0
        self.parent_y = 0
        self.parent_z = 0
        self.tag_table: Dict[str, str] = {}
        self.reverse_tag_table: Dict[str, str] = {}
        self.start_block = start_block
        self.end_block = end_block
        self.output_file = output_file
        self.parent_blocks_per_x = 0
        self.parent_blocks_per_y = 0
        self.parent_blocks_per_z = 0
        self.total_parent_blocks = 0
        self.all_slice_data: List[List[str]] = []

    # ---------- IO ----------
    def read_header(self):
        header = input().strip().split(',')
        self.x_count = int(header[0])
        self.y_count = int(header[1])
        self.z_count = int(header[2])
        self.parent_x = int(header[3])
        self.parent_y = int(header[4])
        self.parent_z = int(header[5])

        self.parent_blocks_per_x = self.x_count // self.parent_x
        self.parent_blocks_per_y = self.y_count // self.parent_y
        self.parent_blocks_per_z = self.z_count // self.parent_z
        self.total_parent_blocks = (
            self.parent_blocks_per_x *
            self.parent_blocks_per_y *
            self.parent_blocks_per_z
        )
        print(f"Total parent blocks: {self.total_parent_blocks}", file=sys.stderr)
        print(f"Parent blocks layout: {self.parent_blocks_per_x}x{self.parent_blocks_per_y}x{self.parent_blocks_per_z}", file=sys.stderr)

    def read_tag_table(self):
        while True:
            line = input().strip()
            if not line:
                break
            parts = line.split(',')
            tag = parts[0].strip()
            label = ','.join(parts[1:]).strip()
            self.tag_table[tag] = label
            self.reverse_tag_table[label] = tag

    def read_all_data(self):
        self.all_slice_data = []
        for z in range(self.z_count):
            if z > 0:
                try:
                    input()  # blank separator
                except:
                    pass
            slice_data = []
            for _ in range(self.y_count):
                line = input().strip()
                if line:
                    slice_data.append(line)
            self.all_slice_data.append(slice_data)
        print(f"Read all {len(self.all_slice_data)} slices", file=sys.stderr)

    # ---------- Helpers ----------
    def get_parent_block_coords(self, block_idx):
        pz = block_idx // (self.parent_blocks_per_x * self.parent_blocks_per_y)
        rem = block_idx % (self.parent_blocks_per_x * self.parent_blocks_per_y)
        py = rem // self.parent_blocks_per_x
        px = rem % self.parent_blocks_per_x
        return px, py, pz

    def extract_parent_block_data(self, px_idx, py_idx, pz_idx):
        base_x = px_idx * self.parent_x
        base_y = py_idx * self.parent_y
        base_z = pz_idx * self.parent_z

        parent_w = min(self.parent_x, self.x_count - base_x)
        parent_h = min(self.parent_y, self.y_count - base_y)
        parent_d = min(self.parent_z, self.z_count - base_z)

        parent_data = []
        for z in range(parent_d):
            parent_slice = []
            for y in range(parent_h):
                row = []
                for x in range(parent_w):
                    tag = self.all_slice_data[base_z + z][base_y + y][base_x + x]
                    row.append(self.tag_table[tag])
                parent_slice.append(row)
            parent_data.append(parent_slice)
        return parent_data, base_x, base_y, base_z

    # ---------- Fast strategies ----------
    def compress_2d_optimal(self, layer, z_pos):
        """Largest-rectangle tiling on a 2D layer then emit dz=1 blocks."""
        H = len(layer)
        W = len(layer[0]) if H else 0
        used = [[False]*W for _ in range(H)]
        out: List[Block] = []

        while True:
            best = None
            best_area = 0
            for y in range(H):
                for x in range(W):
                    if used[y][x]:
                        continue
                    label = layer[y][x]
                    max_dx = 0
                    # extend in x
                    for dx in range(1, W - x + 1):
                        if layer[y][x+dx-1] != label or used[y][x+dx-1]:
                            break
                        max_dx = dx
                    if max_dx == 0:
                        continue
                    # extend in y while keeping the same label
                    for dy in range(1, H - y + 1):
                        ok = True
                        for cx in range(x, x + max_dx):
                            if layer[y+dy-1][cx] != label or used[y+dy-1][cx]:
                                ok = False
                                break
                        if not ok:
                            break
                        area = max_dx * dy
                        if area > best_area:
                            best_area = area
                            best = (x, y, max_dx, dy, label)
            if not best:
                break
            x, y, dx, dy, label = best
            for yy in range(y, y+dy):
                for xx in range(x, x+dx):
                    used[yy][xx] = True
            out.append(Block(x, y, z_pos, dx, dy, 1, label))
        return out

    def merge_blocks_z(self, blocks: List[Block]) -> List[Block]:
        if not blocks:
            return blocks
        blocks.sort(key=lambda b: (b.x, b.y, b.z, b.dx, b.dy, b.label))
        merged: List[Block] = []
        i = 0
        while i < len(blocks):
            cur = blocks[i]
            dz = cur.dz
            j = i + 1
            while j < len(blocks):
                nb = blocks[j]
                if (nb.x == cur.x and nb.y == cur.y and
                    nb.dx == cur.dx and nb.dy == cur.dy and
                    nb.z == cur.z + dz and nb.label == cur.label):
                    dz += nb.dz
                    j += 1
                else:
                    break
            merged.append(Block(cur.x, cur.y, cur.z, cur.dx, cur.dy, dz, cur.label))
            i = j
        return merged

    def layer_optimal_compression(self, parent_data):
        """2D layer tiling for every z, then merge along z."""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz else 0
        px = len(parent_data[0][0]) if py else 0
        all_blocks: List[Block] = []
        for z in range(pz):
            layer = [[parent_data[z][y][x] for x in range(px)] for y in range(py)]
            all_blocks.extend(self.compress_2d_optimal(layer, z))
        return self.merge_blocks_z(all_blocks)

    def greedy_scan(self, parent_data, order='xyz'):
        """Fast greedy scan (two orders used as tie-breakers)."""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz else 0
        px = len(parent_data[0][0]) if py else 0
        used = [[[False]*px for _ in range(py)] for __ in range(pz)]
        order_coords = []
        if order == 'xyz':
            for z in range(pz):
                for y in range(py):
                    for x in range(px):
                        order_coords.append((x, y, z))
        else:  # 'zyx'
            for x in range(px):
                for y in range(py):
                    for z in range(pz):
                        order_coords.append((x, y, z))

        out: List[Block] = []
        for x, y, z in order_coords:
            if used[z][y][x]:
                continue
            label = parent_data[z][y][x]
            # grow x
            max_dx = 0
            for dx in range(1, px - x + 1):
                if parent_data[z][y][x+dx-1] != label or used[z][y][x+dx-1]:
                    break
                max_dx = dx
            # grow y
            max_dy = 0
            for dy in range(1, py - y + 1):
                ok = True
                for cx in range(x, x+max_dx):
                    if parent_data[z][y+dy-1][cx] != label or used[z][y+dy-1][cx]:
                        ok = False; break
                if not ok: break
                max_dy = dy
            # grow z
            max_dz = 0
            for dz in range(1, pz - z + 1):
                ok = True
                for cz in range(z, z+dz):
                    for cy in range(y, y+max_dy):
                        for cx in range(x, x+max_dx):
                            if parent_data[cz][cy][cx] != label or used[cz][cy][cx]:
                                ok = False; break
                        if not ok: break
                    if not ok: break
                if not ok: break
                max_dz = dz
            # mark
            for cz in range(z, z+max_dz):
                for cy in range(y, y+max_dy):
                    for cx in range(x, x+max_dx):
                        used[cz][cy][cx] = True
            out.append(Block(x, y, z, max_dx, max_dy, max_dz, label))
        return out

    # ---------- One-block compression (ALWAYS fast path) ----------
    def process_parent_block_fast(self, parent_data, block_idx):
        """Always use the optimized fast strategy (no DP, no slow heuristics)."""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz else 0
        px = len(parent_data[0][0]) if py else 0

        # uniform quick path
        first = parent_data[0][0][0]
        if all(parent_data[z][y][x] == first for z in range(pz) for y in range(py) for x in range(px)):
            return [Block(0, 0, 0, px, py, pz, first)]

        # 1) layer tiling + z-merge (very fast)
        best = self.layer_optimal_compression(parent_data)
        best_cnt = len(best)

        # 2) greedy scan in xyz, then zyx as tie-breaker
        cand = self.greedy_scan(parent_data, 'xyz')
        if len(cand) < best_cnt:
            best, best_cnt = cand, len(cand)
        cand2 = self.greedy_scan(parent_data, 'zyx')
        if len(cand2) < best_cnt:
            best, best_cnt = cand2, len(cand2)
        return best

# -------- Worker for multiprocessing --------
def _worker_process_one(args):
    parent_data, block_idx, base_xyz = args
    bx, by, bz = base_xyz
    bc = BlockCompressor()  # lightweight helper
    blocks = bc.process_parent_block_fast(parent_data, block_idx)
    out = []
    for b in blocks:
        out.append((b.x + bx, b.y + by, b.z + bz, b.dx, b.dy, b.dz, b.label))
    return out

# ----------------- Driver -------------------
def main():
    if len(sys.argv) < 4:
        print("Usage: python compress.py start_block end_block output_file < input.txt", file=sys.stderr)
        sys.exit(1)

    start_block = int(sys.argv[1])
    end_block = int(sys.argv[2])
    output_file = sys.argv[3]

    bc = BlockCompressor(start_block=start_block, end_block=end_block, output_file=output_file)
    bc.read_header()
    bc.read_tag_table()
    bc.read_all_data()

    start = start_block
    end = end_block
    print(f"Processing parent blocks {start} to {end} (inclusive)", file=sys.stderr)

    # Prepare tasks (cut parent blocks in main process)
    tasks = []
    for block_idx in range(start, end + 1):
        px_idx, py_idx, pz_idx = bc.get_parent_block_coords(block_idx)
        if (block_idx - start) % 250 == 0:
            print(f"  Prep block {block_idx} at ({px_idx},{py_idx},{pz_idx})", file=sys.stderr)
        parent_data, base_x, base_y, base_z = bc.extract_parent_block_data(px_idx, py_idx, pz_idx)
        tasks.append((parent_data, block_idx, (base_x, base_y, base_z)))

    # Parallel
    nprocs_env = os.getenv("BC_NPROCS")
    nprocs = int(nprocs_env) if nprocs_env else min(cpu_count(), max(1, len(tasks)))
    print(f"[Parallel] using {nprocs} processes for {len(tasks)} blocks", file=sys.stderr)

    t0 = time.perf_counter()
    results = []
    ctx = get_context("spawn")
    with ctx.Pool(processes=nprocs) as pool:
        for res in pool.imap_unordered(_worker_process_one, tasks, chunksize=1):
            results.append(res)
    elapsed = time.perf_counter() - t0
    print(f"[Parallel] finished in {elapsed:.2f}s", file=sys.stderr)

    # Flatten and write (overwrite)
    all_blocks = [item for sub in results for item in sub]
    blocks_processed = (end - start + 1)
    total_cells = blocks_processed * bc.parent_x * bc.parent_y * bc.parent_z
    ratio = total_cells / max(1, len(all_blocks))
    print(f"Total: {blocks_processed} parent blocks -> {len(all_blocks)} output blocks", file=sys.stderr)
    print(f"Compression ratio: {ratio:.2f}x", file=sys.stderr)

    with open(output_file, 'w') as f:
        for x, y, z, dx, dy, dz, label in all_blocks:
            f.write(f"{x},{y},{z},{dx},{dy},{dz},{label}\n")
    print(f"Output written to {output_file}", file=sys.stderr)

if __name__ == "__main__":
    main()

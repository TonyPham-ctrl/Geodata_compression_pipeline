#!/usr/bin/env python3
"""Computer-vision inspired volume compressor.

The script treats every Z slice as a 2D image, performs run-length based
segmentation (akin to connected-component analysis), converts those segments
to maximal rectangles, and finally extrudes matching rectangles across depth
to build 3D blocks. The output matches the C++ compressor format so it can be
swapped in transparently.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Tuple


@dataclass
class Block:
    x: int
    y: int
    z: int
    dx: int
    dy: int
    dz: int
    label: str

    def to_csv(self) -> str:
        return f"{self.x},{self.y},{self.z},{self.dx},{self.dy},{self.dz},{self.label}"


def parse_header(line: str) -> Tuple[int, int, int, int, int, int]:
    try:
        parts = [int(token) for token in line.strip().split(",")]
    except ValueError as exc:  # pragma: no cover - defensive guard
        raise ValueError("Header must be 6 comma-separated integers") from exc
    if len(parts) != 6:
        raise ValueError("Header must contain X,Y,Z,pX,pY,pZ")
    return tuple(parts)  # type: ignore[return-value]


def read_labels(stream: Iterable[str]) -> Dict[str, str]:
    labels: Dict[str, str] = {}
    for raw in stream:
        line = raw.rstrip("\n")
        if not line:
            break
        comma = line.find(",")
        if comma <= 0:
            continue  # ignore malformed label lines, matching C++ leniency
        tag = line[0]
        labels[tag] = line[comma + 1 :]
    return labels


def ensure_label(labels: Dict[str, str], char: str) -> str:
    if char not in labels:
        labels[char] = char
    return labels[char]


def read_grid(
    stream: Iterable[str],
    *,
    X: int,
    Y: int,
    Z: int,
    labels: Dict[str, str],
) -> List[List[List[str]]]:
    grid: List[List[List[str]]] = [
        [["" for _ in range(X)] for _ in range(Y)] for _ in range(Z)
    ]

    def next_content_line(iterator: Iterable[str]) -> str:
        for candidate in iterator:
            if candidate.strip():
                return candidate.rstrip("\n")
        raise EOFError("Unexpected end of grid data")

    iterator = iter(stream)
    for z in range(Z):
        for y in range(Y):
            line = next_content_line(iterator)
            for x in range(X):
                char = line[x] if x < len(line) else " "
                grid[z][y][x] = ensure_label(labels, char)
    return grid


def run_length(row: Sequence[str]) -> List[Tuple[str, int, int]]:
    runs: List[Tuple[str, int, int]] = []
    if not row:
        return runs
    start = 0
    current = row[0]
    for idx in range(1, len(row) + 1):
        if idx == len(row) or row[idx] != current:
            runs.append((current, start, idx))
            if idx < len(row):
                current = row[idx]
                start = idx
        else:
            continue
    return runs


def slice_rectangles(slice_rows: List[List[str]]) -> List[Dict[str, int]]:
    rectangles: List[Dict[str, int]] = []
    active: Dict[Tuple[str, int, int], Dict[str, int]] = {}

    for y, row in enumerate(slice_rows):
        runs = run_length(row)
        next_active: Dict[Tuple[str, int, int], Dict[str, int]] = {}
        for label, x0, x1 in runs:
            key = (label, x0, x1)
            if key in active:
                rect = active[key]
                rect["y1"] = y + 1
                next_active[key] = rect
            else:
                next_active[key] = {
                    "label": label,
                    "x0": x0,
                    "x1": x1,
                    "y0": y,
                    "y1": y + 1,
                }
        for key, rect in active.items():
            if key not in next_active:
                rectangles.append(rect)
        active = next_active

    rectangles.extend(active.values())
    return rectangles


def extrude_rectangles(rect_stack: List[List[Dict[str, int]]]) -> List[Block]:
    blocks: List[Block] = []
    active: Dict[Tuple[str, int, int, int, int], Block] = {}

    for z, rects in enumerate(rect_stack):
        next_active: Dict[Tuple[str, int, int, int, int], Block] = {}
        for rect in rects:
            key = (rect["label"], rect["x0"], rect["x1"], rect["y0"], rect["y1"])
            if key in active:
                block = active[key]
                block.dz += 1
                next_active[key] = block
            else:
                next_active[key] = Block(
                    x=rect["x0"],
                    y=rect["y0"],
                    z=z,
                    dx=rect["x1"] - rect["x0"],
                    dy=rect["y1"] - rect["y0"],
                    dz=1,
                    label=rect["label"],
                )
        for key, block in active.items():
            if key not in next_active:
                blocks.append(block)
        active = next_active

    blocks.extend(active.values())
    return blocks


def slice_pipeline(grid: List[List[List[str]]]) -> List[List[Dict[str, int]]]:
    return [slice_rectangles(grid[z]) for z in range(len(grid))]


def compress_volume(grid: List[List[List[str]]]) -> List[Block]:
    rect_slices = slice_pipeline(grid)
    return extrude_rectangles(rect_slices)


def parse_volume(stream: Iterable[str]):
    stream_iter = iter(stream)
    try:
        header_line = next(stream_iter)
    except StopIteration as exc:
        raise ValueError("Input is empty; cannot read header") from exc

    X, Y, Z, pX, pY, pZ = parse_header(header_line)
    labels = read_labels(stream_iter)
    grid = read_grid(stream_iter, X=X, Y=Y, Z=Z, labels=labels)
    return {
        "X": X,
        "Y": Y,
        "Z": Z,
        "pX": pX,
        "pY": pY,
        "pZ": pZ,
        "labels": labels,
        "grid": grid,
    }


def print_stats(blocks: Sequence[Block], dims: Tuple[int, int, int]) -> None:
    total_voxels = dims[0] * dims[1] * dims[2]
    ratio = (total_voxels / len(blocks)) if blocks else 0
    print(f"Total blocks: {len(blocks)}", file=sys.stderr)
    print(f"Total voxels: {total_voxels}", file=sys.stderr)
    print(f"Compression ratio: {ratio:.2f}:1", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Computer-vision style compressor that segments slices via run-length "
            "analysis and extrudes them into volumetric blocks."
        )
    )
    parser.add_argument(
        "-i",
        "--input",
        help="Input file (defaults to stdin)",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Output file (defaults to stdout)",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print compression stats to stderr",
    )
    args = parser.parse_args(argv)

    in_stream = open(args.input, "r", encoding="utf-8") if args.input else sys.stdin
    out_stream = open(args.output, "w", encoding="utf-8") if args.output else sys.stdout

    try:
        volume = parse_volume(in_stream)
        blocks = compress_volume(volume["grid"])
        for block in blocks:
            print(block.to_csv(), file=out_stream)
        if args.stats:
            print_stats(blocks, (volume["X"], volume["Y"], volume["Z"]))
    finally:
        if args.input:
            in_stream.close()
        if args.output:
            out_stream.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Sanity tests for the computer-vision compressor using the provided sample."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from comp_vis import vision_compressor as vc


SAMPLE_PATH = ROOT / "tool_kit" / "input.csv"


def load_sample():
    with SAMPLE_PATH.open("r", encoding="utf-8") as handle:
        return vc.parse_volume(handle)


def reconstruct(blocks, dims):
    X, Y, Z = dims
    reconstructed = [[[None for _ in range(X)] for _ in range(Y)] for _ in range(Z)]
    for block in blocks:
        assert block.dx > 0 and block.dy > 0 and block.dz > 0, "Zero-volume block"
        for dz in range(block.dz):
            plane = reconstructed[block.z + dz]
            for dy in range(block.dy):
                row = plane[block.y + dy]
                row[block.x : block.x + block.dx] = [block.label] * block.dx
    return reconstructed


def assert_grids_equal(actual, expected):
    for z, (plane_actual, plane_expected) in enumerate(zip(actual, expected)):
        for y, (row_actual, row_expected) in enumerate(zip(plane_actual, plane_expected)):
            if row_actual != row_expected:
                raise AssertionError(f"Mismatch at layer {z}, row {y}")


def run():
    volume = load_sample()
    dims = (volume["X"], volume["Y"], volume["Z"])
    total_voxels = dims[0] * dims[1] * dims[2]

    blocks = vc.compress_volume(volume["grid"])
    assert blocks, "Compressor returned no blocks"
    assert len(blocks) < total_voxels, "Compression failed to reduce voxel count"

    reconstructed = reconstruct(blocks, dims)
    assert_grids_equal(reconstructed, volume["grid"])

    covered = sum(block.dx * block.dy * block.dz for block in blocks)
    assert covered == total_voxels, "Blocks do not fill the entire volume"

    print(
        "Test passed: blocks={}, voxels={}, ratio={:.2f}".format(
            len(blocks), total_voxels, total_voxels / len(blocks)
        )
    )


if __name__ == "__main__":
    run()

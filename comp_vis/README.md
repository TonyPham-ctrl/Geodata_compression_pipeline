# Computer Vision Compression Pipeline

This branch experiments with a computer‑vision flavoured approach for merging
voxel grids into blocks while retaining fine detail.

## Concept

1. **Slice as images** – every `Z` layer is treated like a grayscale image whose
   pixel values are semantic labels. This mirrors typical CV preprocessing.
2. **Run‑length segmentation** – rows are scanned to build run segments, similar
   to how connected-component labeling enumerates blobs in binary images.
3. **Rectangle lifting** – consecutive rows that share identical runs are merged
   into maximal rectangles. This is equivalent to growing contours into bounding
   boxes once they stabilize.
4. **Volumetric extrusion** – matching rectangles across neighbouring slices are
   stacked, producing 3D prisms (`Block`s) that describe homogeneous regions.

This pipeline mimics classic CV workflows (segmentation → shape abstraction →
extrusion) while guaranteeing that we never merge dissimilar labels.

## Usage

```bash
python3 comp_vis/vision_compressor.py -i input.map -o output.blocks --stats
```

The script accepts the same stdin format as `src/compressor`: a header line,
label definitions, and the voxel raster. It writes CSV block definitions to
stdout (or `-o`). `--stats` prints aggregate info to stderr.

## Integration Notes

- Output blocks mirror the C++ format, so downstream consumers remain unchanged.
- The algorithm is deterministic; swapping between the CV and greedy C++
  versions is as simple as selecting the executable/script to run.
- Because the process operates slice-by-slice, it is straightforward to augment
  with additional CV tooling (edge detectors, contour simplification, etc.).

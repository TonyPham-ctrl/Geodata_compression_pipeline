import numpy as np

class Helper:
    def __init__(self):
        print("Initializing Helper, doing nothing lol")


    def read_input(self, input_file):
        print("Reading input_file")
        with open(input_file, 'r') as f:
            # Header
            counts = list(map(int, f.readline().strip().split(',')))
            x_count, y_count, z_count = counts[:3]
            parent_x, parent_y, parent_z = counts[3:]
            print(f"Dimensions: x={x_count}, y={y_count}, z={z_count}")
            print(f"Parent block sizes: x={parent_x}, y={parent_y}, z={parent_z}")
            tag_map = {}
            # Tag table
            while True:
                line = f.readline().strip()
                if line == '':
                    break
                tag, label = line.split(',')
                tag_map[tag] = {"label": label, "count": 0}

            # Initialize 3D cube: shape (z, y, x)
            blocks = np.empty((z_count, y_count, x_count), dtype='<U1')

            # Read slices
            for z in range(z_count):
                for y in range(y_count):
                    row = f.readline().strip()
                    for x in range(x_count):
                        tag = row[x]
                        blocks[z, y, x] = tag
                        tag_map[tag]["count"] += 1
                f.readline()  

            print(f"Loaded read 3D cube: shape {blocks.shape}")
            return x_count, y_count, z_count, parent_x, parent_y, parent_z, blocks, tag_map

    # calculating entropy of parent_block

    def count_tag_in_block(self, block):
        unique, counts = np.unique(block, return_counts=True)
        return unique, counts

    def extract_features(self, block):
        
        """Extracts entropy, dominant ratio, tag variety, roughness, distribution variance, spatial continuity.
            | Feature                   | Description                                                                 | Homogeneous         | Predictable | Chaotic                |
            | ------------------------- | --------------------------------------------------------------------------- | ------------------- | ----------- | ---------------------- |
            | **Entropy**               | Measures randomness of tag distribution (0 = single tag, log₂(n) = uniform) | ≤ 0.3               | 0.3–1.2     | > 1.2                  |
            | **Dominant Ratio**        | Fraction of voxels belonging to the most common tag                         | ≥ 0.9               | 0.6–0.9     | < 0.6                  |
            | **Num Unique Tags**       | Count of distinct tag types in block                                        | 1–2                 | 3–5         | > 5                    |
            | **Distribution Variance** | Spread of voxel proportions among tags                                      | ≥ 0.05 (low spread) | 0.01–0.05   | < 0.01 (uniform chaos) |
            | **Roughness**             | Fraction of adjacent voxels that differ                                     | < 0.05              | 0.05–0.2    | > 0.2                  |
            | **Spatial Continuity**    | Fraction of adjacent voxels that are *the same*                             | > 0.95              | 0.8–0.95    | < 0.8                  |
        """
        total_voxels = block.size
        unique, counts = np.unique(block, return_counts=True)

        # entropy calculation
        entropy = 0.0
        for count in counts:
            p = count / total_voxels
            if p > 0:
                entropy -= p * np.log2(p)

        # dominant ratio calculation
        dominant_ratio = np.max(counts) / total_voxels if len(counts) > 0 else 0

        # num unique tag
        num_unique_tags = len(unique)

        # distribtution variance calculation
        probs = counts / total_voxels
        distribution_variance = np.var(probs) if len(probs) > 1 else 0

        # roughness calculation
        changes_x = np.sum(block[:, :, :-1] != block[:, :, 1:])
        changes_y = np.sum(block[:, :-1, :] != block[:, 1:, :])
        changes_z = np.sum(block[:-1, :, :] != block[1:, :, :])
        roughness = (changes_x + changes_y + changes_z) / total_voxels

        # spatial continuity calculation
        total_adj_pairs = (
            block[:, :, :-1].size + block[:, :-1, :].size + block[:-1, :, :].size
        )
        same_adj_pairs = (
            np.sum(block[:, :, :-1] == block[:, :, 1:]) +
            np.sum(block[:, :-1, :] == block[:, 1:, :]) +
            np.sum(block[:-1, :, :] == block[1:, :, :])
        )
        spatial_continuity = same_adj_pairs / total_adj_pairs if total_adj_pairs > 0 else 0

        features = {
            "entropy": round(float(entropy), 4),
            "dominant_ratio": round(float(dominant_ratio), 4),
            "num_unique_tags": int(num_unique_tags),
            "distribution_variance": round(float(distribution_variance), 4),
            "roughness": round(float(roughness), 4),
            "spatial_continuity": round(float(spatial_continuity), 4)
        }
        return features

    def assign_label(self, feats):
        """
        Classify a block as 'homogeneous', 'predictable', or 'chaotic' 
        based on extracted features and threshold heuristics.
        """
        e = feats["entropy"]
        d = feats["dominant_ratio"]
        u = feats["num_unique_tags"]
        v = feats["distribution_variance"]
        r = feats["roughness"]
        s = feats["spatial_continuity"]

        # Heuristic rules based on empirical thresholds and lowk guessing 
        if e <= 0.3 and d >= 0.9 and u <= 2 and r < 0.05 and s > 0.95:
            return "homogeneous"
        elif 0.3 < e <= 1.2 and 0.6 <= d < 0.9 and 3 <= u <= 5 and 0.05 <= r <= 0.2 and 0.8 <= s <= 0.95:
            return "predictable"
        else:
            return "chaotic"


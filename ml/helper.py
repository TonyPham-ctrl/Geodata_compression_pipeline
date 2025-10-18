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
    import numpy as np

    def calculate_entropy(self, block):
        """
        calculating entropy in given 3D block, used in trainer.py to calculate local entropy in parent block using Shannon entropy formula
        high entropy - high uncertainty
        low entropy - low uncertainty
        0 entropy - no uncertainty (all voxels same)
        1 entropy - maximum uncertainty (all voxels different)
        0 <= entropy <= log2(N) where N is number of unique tags in block, probably idk
        
        """
        total_voxels = block.size
        if total_voxels == 0:
            return 0.0

        unique, counts = np.unique(block, return_counts=True)
        print(unique)
        entropy = 0.0
        for count in counts:
            print(count)
            p = count / total_voxels
            entropy -= p * np.log2(p)

        return entropy

        

    def calculate_dominant_ratio(self):
        pass

    def calculate_spatial_continuity(self):
        pass

    def get_block(self):
        return self.blocks

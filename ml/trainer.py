from ml.helper import Helper
from ml.forest_classifier import RandomForestWrapper

class Trainer:
    def __init__(self, input_file):
        print("Initializing Trainer")
        self.input_file = input_file
        self.helper = Helper()

        (self.x_count, self.y_count, self.z_count,
         self.parent_x, self.parent_y, self.parent_z,
         self.block, self.tag_map) = self.helper.read_input(self.input_file)
        self.parent_block_voxel = self.parent_x * self.parent_y * self.parent_z
        self.forest = RandomForestWrapper()

    def partition_parent_block(self):
        for z0 in range(0, self.z_count, self.parent_z):
            for y0 in range(0, self.y_count, self.parent_y):
                for x0 in range(0, self.x_count, self.parent_x):
                    parent_block = self.block[z0:z0+self.parent_z,
                                             y0:y0+self.parent_y,
                                              x0:x0+self.parent_x]
                    yield (z0, y0, x0), parent_block

    def train(self):
        print("Training the model...")
        #partitioning and processing by parent block
        features = []
        labels = []
        for (z0, y0, x0), parent_block in self.partition_parent_block():
            print(f"Training on parent block at (z={z0}, y={y0}, x={x0})")
            feats = self.helper.extract_features(parent_block)
            label = self.helper.assign_label(feats)  # classify based on thresholds
            features.append(feats)
            labels.append(label)

        # Train Random Forest
        self.forest.train(features, labels)


        print("Training completed stop doomscrolling.")
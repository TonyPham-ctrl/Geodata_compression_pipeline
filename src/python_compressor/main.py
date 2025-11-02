#!/usr/bin/env python3
import sys
import os
import time
from typing import List, Tuple, Set, Dict, Optional
from dataclasses import dataclass
from itertools import product
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))
from ml.trainer import Trainer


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
        self.tag_table = {}
        self.reverse_tag_table = {}
        self.start_block = start_block
        self.end_block = end_block
        self.output_file = output_file
        self.parent_blocks_per_x = 0
        self.parent_blocks_per_y = 0
        self.parent_blocks_per_z = 0
        self.total_parent_blocks = 0
        self.all_slice_data = []
        
    def read_header(self):
        """Read the model dimensions and parent block sizes"""
        header = input().strip().split(',')
        self.x_count = int(header[0])
        self.y_count = int(header[1])
        self.z_count = int(header[2])
        self.parent_x = int(header[3])
        self.parent_y = int(header[4])
        self.parent_z = int(header[5])
        
        # Calculate parent blocks per dimension
        self.parent_blocks_per_x = self.x_count // self.parent_x
        self.parent_blocks_per_y = self.y_count // self.parent_y
        self.parent_blocks_per_z = self.z_count // self.parent_z
        self.total_parent_blocks = (self.parent_blocks_per_x * 
                                   self.parent_blocks_per_y * 
                                   self.parent_blocks_per_z)
        
        print(f"Total parent blocks: {self.total_parent_blocks}", file=sys.stderr)
        print(f"Parent blocks layout: {self.parent_blocks_per_x}x{self.parent_blocks_per_y}x{self.parent_blocks_per_z}", file=sys.stderr)
        
    def read_tag_table(self):
        """Read the tag to label mapping"""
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
        """Read all slice data into memory"""
        self.all_slice_data = []
        for z in range(self.z_count):
            if z > 0:
                # Read blank line separator between slices
                try:
                    input()
                except:
                    pass
            slice_data = []
            for y in range(self.y_count):
                line = input().strip()
                if line:
                    slice_data.append(line)
            # DON'T REVERSE - keep as-is
            self.all_slice_data.append(slice_data)
        print(f"Read all {len(self.all_slice_data)} slices", file=sys.stderr)

    def get_parent_block_coords(self, block_idx):
        """Convert linear parent block index to 3D coordinates"""
        pz = block_idx // (self.parent_blocks_per_x * self.parent_blocks_per_y)
        remaining = block_idx % (self.parent_blocks_per_x * self.parent_blocks_per_y)
        py = remaining // self.parent_blocks_per_x
        px = remaining % self.parent_blocks_per_x
        return px, py, pz
    
    def get_all_valid_blocks(self, parent_data, x, y, z):
        """Get ALL valid blocks starting at position (x,y,z)"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        if x >= px or y >= py or z >= pz:
            return []
        
        label = parent_data[z][y][x]
        blocks = []
        
        # Try all possible dimensions
        for dx in range(1, px - x + 1):
            # Check if x extension is valid
            valid_x = True
            for cx in range(x, x + dx):
                if parent_data[z][y][cx] != label:
                    valid_x = False
                    break
            if not valid_x:
                break
                
            for dy in range(1, py - y + 1):
                # Check if y extension is valid for this x range
                valid_y = True
                for cy in range(y, y + dy):
                    for cx in range(x, x + dx):
                        if parent_data[z][cy][cx] != label:
                            valid_y = False
                            break
                    if not valid_y:
                        break
                if not valid_y:
                    break
                    
                for dz in range(1, pz - z + 1):
                    # Check if z extension is valid for this xy area
                    valid_z = True
                    for cz in range(z, z + dz):
                        for cy in range(y, y + dy):
                            for cx in range(x, x + dx):
                                if parent_data[cz][cy][cx] != label:
                                    valid_z = False
                                    break
                            if not valid_z:
                                break
                        if not valid_z:
                            break
                    if not valid_z:
                        break
                    blocks.append(Block(x, y, z, dx, dy, dz, label))
        
        return blocks
    
    def optimal_dp_compression(self, parent_data):
        """Dynamic programming approach for optimal compression"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        total_cells = px * py * pz
        
        # Check if uniform
        first_label = parent_data[0][0][0]
        if all(parent_data[z][y][x] == first_label 
               for z in range(pz) for y in range(py) for x in range(px)):
            return [Block(0, 0, 0, px, py, pz, first_label)]
        
        # Create a mapping from cell index to coordinates
        def idx_to_coord(idx):
            z = idx // (px * py)
            rem = idx % (px * py)
            y = rem // px
            x = rem % px
            return x, y, z
        
        def coord_to_idx(x, y, z):
            return z * px * py + y * px + x
        
        # Memoization for subproblems
        memo = {}
        
        def solve_from_index(start_idx, used_mask):
            """Solve optimally from given starting index with used cells mask"""
            if start_idx >= total_cells:
                return []
            
            # Find next unused cell
            while start_idx < total_cells:
                x, y, z = idx_to_coord(start_idx)
                if not (used_mask & (1 << start_idx)):
                    break
                start_idx += 1
            
            if start_idx >= total_cells:
                return []
            
            key = (start_idx, used_mask)
            if key in memo:
                return memo[key]
            
            x, y, z = idx_to_coord(start_idx)
            
            # Get all possible blocks starting here
            possible_blocks = self.get_all_valid_blocks(parent_data, x, y, z)
            
            best_solution = None
            best_count = float('inf')
            
            for block in possible_blocks:
                # Check if this block overlaps with used cells
                valid = True
                new_mask = used_mask
                
                for bz in range(block.z, block.z + block.dz):
                    for by in range(block.y, block.y + block.dy):
                        for bx in range(block.x, block.x + block.dx):
                            idx = coord_to_idx(bx, by, bz)
                            if used_mask & (1 << idx):
                                valid = False
                                break
                            new_mask |= (1 << idx)
                        if not valid:
                            break
                    if not valid:
                        break
                
                if not valid:
                    continue
                
                # Recursively solve the rest
                rest = solve_from_index(start_idx + 1, new_mask)
                solution = [block] + rest
                
                if len(solution) < best_count:
                    best_solution = solution
                    best_count = len(solution)
            
            memo[key] = best_solution if best_solution else []
            return memo[key]
        
        # For larger parent blocks, use different approach
        if total_cells > 27:  # Limit DP to small blocks
            return self.multi_strategy_compression(parent_data)
        
        result = solve_from_index(0, 0)
        return result if result else self.naive_compression(parent_data)
    
    def multi_strategy_compression(self, parent_data):
        """Try multiple advanced strategies"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        best_blocks = None
        best_count = float('inf')
        
        # Strategy 1: Greedy largest first
        blocks1 = self.greedy_largest_first(parent_data)
        if len(blocks1) < best_count:
            best_blocks = blocks1
            best_count = len(blocks1)
        
        # Strategy 2: Greedy with different scan orders
        for scan_order in ['xyz', 'zyx', 'yxz']:
            blocks = self.greedy_scan(parent_data, scan_order)
            if len(blocks) < best_count:
                best_blocks = blocks
                best_count = len(blocks)
        
        # Strategy 3: Recursive splitting with all split points
        blocks3 = self.optimal_recursive_split(parent_data, 0, 0, 0, px, py, pz)
        if len(blocks3) < best_count:
            best_blocks = blocks3
            best_count = len(blocks3)
        
        # Strategy 4: Layer merging
        blocks4 = self.layer_optimal_compression(parent_data)
        if len(blocks4) < best_count:
            best_blocks = blocks4
            best_count = len(blocks4)
        
        return best_blocks
    
    def greedy_largest_first(self, parent_data):
        """Greedy: always pick the largest possible block"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        used = [[[False for _ in range(px)] for _ in range(py)] for _ in range(pz)]
        blocks = []
        
        while True:
            best_block = None
            best_volume = 0
            
            for z in range(pz):
                for y in range(py):
                    for x in range(px):
                        if used[z][y][x]:
                            continue
                        
                        # Get all valid blocks from this position
                        valid_blocks = []
                        label = parent_data[z][y][x]
                        
                        for dx in range(1, px - x + 1):
                            valid_x = True
                            for cx in range(x, x + dx):
                                if parent_data[z][y][cx] != label or used[z][y][cx]:
                                    valid_x = False
                                    break
                            if not valid_x:
                                break
                                
                            for dy in range(1, py - y + 1):
                                valid_y = True
                                for cy in range(y, y + dy):
                                    for cx in range(x, x + dx):
                                        if parent_data[z][cy][cx] != label or used[z][cy][cx]:
                                            valid_y = False
                                            break
                                    if not valid_y:
                                        break
                                if not valid_y:
                                    break
                                    
                                for dz in range(1, pz - z + 1):
                                    valid_z = True
                                    for cz in range(z, z + dz):
                                        for cy in range(y, y + dy):
                                            for cx in range(x, x + dx):
                                                if parent_data[cz][cy][cx] != label or used[cz][cy][cx]:
                                                    valid_z = False
                                                    break
                                            if not valid_z:
                                                break
                                        if not valid_z:
                                            break
                                    if not valid_z:
                                        break
                                    
                                    volume = dx * dy * dz
                                    if volume > best_volume:
                                        best_volume = volume
                                        best_block = Block(x, y, z, dx, dy, dz, label)
            
            if not best_block:
                break
            
            # Mark as used
            for z in range(best_block.z, best_block.z + best_block.dz):
                for y in range(best_block.y, best_block.y + best_block.dy):
                    for x in range(best_block.x, best_block.x + best_block.dx):
                        used[z][y][x] = True
            
            blocks.append(best_block)
        
        return blocks
    
    def greedy_scan(self, parent_data, order='xyz'):
        """Greedy with different scan orders"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        used = [[[False for _ in range(px)] for _ in range(py)] for _ in range(pz)]
        blocks = []
        
        # Generate scan sequence based on order
        coords = []
        if order == 'xyz':
            for z in range(pz):
                for y in range(py):
                    for x in range(px):
                        coords.append((x, y, z))
        elif order == 'zyx':
            for x in range(px):
                for y in range(py):
                    for z in range(pz):
                        coords.append((x, y, z))
        else:  # yxz
            for z in range(pz):
                for x in range(px):
                    for y in range(py):
                        coords.append((x, y, z))
        
        for x, y, z in coords:
            if used[z][y][x]:
                continue
            
            label = parent_data[z][y][x]
            
            # Find maximum block
            max_dx = 1
            for dx in range(1, px - x + 1):
                if parent_data[z][y][x + dx - 1] != label or used[z][y][x + dx - 1]:
                    break
                max_dx = dx
            
            max_dy = 1
            for dy in range(1, py - y + 1):
                valid = True
                for cx in range(x, x + max_dx):
                    if parent_data[z][y + dy - 1][cx] != label or used[z][y + dy - 1][cx]:
                        valid = False
                        break
                if not valid:
                    break
                max_dy = dy
            
            max_dz = 1
            for dz in range(1, pz - z + 1):
                valid = True
                for cz in range(z, z + dz):
                    for cy in range(y, y + max_dy):
                        for cx in range(x, x + max_dx):
                            if parent_data[cz][cy][cx] != label or used[cz][cy][cx]:
                                valid = False
                                break
                        if not valid:
                            break
                    if not valid:
                        break
                if not valid:
                    break
                max_dz = dz
            
            # Mark as used
            for cz in range(z, z + max_dz):
                for cy in range(y, y + max_dy):
                    for cx in range(x, x + max_dx):
                        used[cz][cy][cx] = True
            
            blocks.append(Block(x, y, z, max_dx, max_dy, max_dz, label))
        
        return blocks
    
    def optimal_recursive_split(self, parent_data, x, y, z, dx, dy, dz, depth=0):
        """Recursively find optimal split"""
        if dx <= 0 or dy <= 0 or dz <= 0:
            return []
        
        # Limit recursion depth to avoid stack overflow
        if depth > 10:
            subregion = []
            for cz in range(z, z + dz):
                slice_data = []
                for cy in range(y, y + dy):
                    row_data = []
                    for cx in range(x, x + dx):
                        row_data.append(parent_data[cz][cy][cx])
                    slice_data.append(row_data)
                subregion.append(slice_data)
            blocks = self.greedy_largest_first(subregion)
            for block in blocks:
                block.x += x
                block.y += y
                block.z += z
            return blocks
        
        # Check if uniform
        first_label = parent_data[z][y][x]
        uniform = True
        for cz in range(z, z + dz):
            for cy in range(y, y + dy):
                for cx in range(x, x + dx):
                    if parent_data[cz][cy][cx] != first_label:
                        uniform = False
                        break
                if not uniform:
                    break
            if not uniform:
                break
        
        if uniform:
            return [Block(x, y, z, dx, dy, dz, first_label)]
        
        # Try all split points
        best_blocks = None
        best_count = float('inf')
        
        # X-axis splits
        if dx > 1:
            for split_x in range(1, dx):
                left = self.optimal_recursive_split(parent_data, x, y, z, split_x, dy, dz, depth+1)
                right = self.optimal_recursive_split(parent_data, x + split_x, y, z, dx - split_x, dy, dz, depth+1)
                blocks = left + right
                if len(blocks) < best_count:
                    best_blocks = blocks
                    best_count = len(blocks)
        
        # Y-axis splits
        if dy > 1:
            for split_y in range(1, dy):
                bottom = self.optimal_recursive_split(parent_data, x, y, z, dx, split_y, dz, depth+1)
                top = self.optimal_recursive_split(parent_data, x, y + split_y, z, dx, dy - split_y, dz, depth+1)
                blocks = bottom + top
                if len(blocks) < best_count:
                    best_blocks = blocks
                    best_count = len(blocks)
        
        # Z-axis splits
        if dz > 1:
            for split_z in range(1, dz):
                lower = self.optimal_recursive_split(parent_data, x, y, z, dx, dy, split_z, depth+1)
                upper = self.optimal_recursive_split(parent_data, x, y, z + split_z, dx, dy, dz - split_z, depth+1)
                blocks = lower + upper
                if len(blocks) < best_count:
                    best_blocks = blocks
                    best_count = len(blocks)
        
        # If no good split found, use greedy
        if best_blocks is None:
            subregion = []
            for cz in range(z, z + dz):
                slice_data = []
                for cy in range(y, y + dy):
                    row_data = []
                    for cx in range(x, x + dx):
                        row_data.append(parent_data[cz][cy][cx])
                    slice_data.append(row_data)
                subregion.append(slice_data)
            best_blocks = self.greedy_largest_first(subregion)
            for block in best_blocks:
                block.x += x
                block.y += y
                block.z += z
        
        return best_blocks
    
    def layer_optimal_compression(self, parent_data):
        """Compress each layer optimally then merge"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        all_blocks = []
        
        for z in range(pz):
            # Extract 2D layer
            layer = [[parent_data[z][y][x] for x in range(px)] for y in range(py)]
            
            # Compress this layer optimally
            layer_blocks = self.compress_2d_optimal(layer, z)
            all_blocks.extend(layer_blocks)
        
        # Merge blocks across Z layers
        merged = self.merge_blocks_z(all_blocks)
        return merged
    
    def compress_2d_optimal(self, layer, z_pos):
        """Optimally compress a 2D layer"""
        py = len(layer)
        px = len(layer[0]) if py > 0 else 0
        
        used = [[False for _ in range(px)] for _ in range(py)]
        blocks = []
        
        while True:
            # Find largest rectangle
            best_rect = None
            best_area = 0
            
            for y in range(py):
                for x in range(px):
                    if used[y][x]:
                        continue
                    
                    label = layer[y][x]
                    
                    for dx in range(1, px - x + 1):
                        if layer[y][x + dx - 1] != label or used[y][x + dx - 1]:
                            break
                        
                        for dy in range(1, py - y + 1):
                            valid = True
                            for cy in range(y, y + dy):
                                for cx in range(x, x + dx):
                                    if layer[cy][cx] != label or used[cy][cx]:
                                        valid = False
                                        break
                                if not valid:
                                    break
                            if not valid:
                                break
                            
                            area = dx * dy
                            if area > best_area:
                                best_area = area
                                best_rect = (x, y, dx, dy, label)
            
            if not best_rect:
                break
            
            x, y, dx, dy, label = best_rect
            for cy in range(y, y + dy):
                for cx in range(x, x + dx):
                    used[cy][cx] = True
            
            blocks.append(Block(x, y, z_pos, dx, dy, 1, label))
        
        return blocks
    
    def merge_blocks_z(self, blocks):
        """Merge blocks across Z dimension"""
        if not blocks:
            return blocks
        
        # Sort blocks by position
        blocks.sort(key=lambda b: (b.x, b.y, b.z))
        
        merged = []
        i = 0
        while i < len(blocks):
            current = blocks[i]
            
            # Try to extend in Z
            max_dz = current.dz
            j = i + 1
            while j < len(blocks):
                next_block = blocks[j]
                if (next_block.x == current.x and 
                    next_block.y == current.y and
                    next_block.dx == current.dx and
                    next_block.dy == current.dy and
                    next_block.z == current.z + max_dz and
                    next_block.label == current.label):
                    max_dz += next_block.dz
                    j += 1
                else:
                    break
            
            merged.append(Block(current.x, current.y, current.z,
                              current.dx, current.dy, max_dz, current.label))
            i = j if j > i + 1 else i + 1
        
        return merged
    
    def naive_compression(self, parent_data):
        """Simple 1x1x1 blocks (baseline)"""
        blocks = []
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        for z in range(pz):
            for y in range(py):
                for x in range(px):
                    blocks.append(Block(x, y, z, 1, 1, 1, parent_data[z][y][x]))
        return blocks
    
    def process_parent_block(self, parent_data, block_idx):
        """Find optimal compression for a single parent block"""
        pz = len(parent_data)
        py = len(parent_data[0]) if pz > 0 else 0
        px = len(parent_data[0][0]) if py > 0 else 0
        
        print(f"  Block {block_idx}: {px}x{py}x{pz} cells", file=sys.stderr)
        
        # Check if uniform
        first_label = parent_data[0][0][0]
        if all(parent_data[z][y][x] == first_label 
               for z in range(pz) for y in range(py) for x in range(px)):
            print(f"    Uniform block -> 1 block", file=sys.stderr)
            return [Block(0, 0, 0, px, py, pz, first_label)]
        
        # Use optimal DP for small blocks, multi-strategy for larger
        if px * py * pz <= 27:
            print(f"    Using DP optimization...", file=sys.stderr)
            blocks = self.optimal_dp_compression(parent_data)
        else:
            print(f"    Using multi-strategy optimization...", file=sys.stderr)
            blocks = self.multi_strategy_compression(parent_data)
        
        print(f"    Compressed to {len(blocks)} blocks", file=sys.stderr)
        return blocks
    
    def extract_parent_block_data(self, px_idx, py_idx, pz_idx):
        """Extract data for a specific parent block"""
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
                parent_row = []
                for x in range(parent_w):
                    # Direct indexing - no reversal needed!
                    actual_y = base_y + y  # This is correct
                    actual_z = base_z + z
                    tag = self.all_slice_data[actual_z][actual_y][base_x + x]
                    parent_row.append(self.tag_table[tag])
                parent_slice.append(parent_row)
            parent_data.append(parent_slice)
        

        return parent_data, base_x, base_y, base_z
        
    def compress(self):
        """Main compression routine"""
        self.read_header()
        self.read_tag_table()
        self.read_all_data()
        
        # Determine which blocks to process
        start = self.start_block if self.start_block is not None else 0
        end = self.end_block if self.end_block is not None else self.total_parent_blocks - 1
        
        print(f"Processing parent blocks {start} to {end} (inclusive)", file=sys.stderr)
        
        all_blocks = []
        blocks_processed = 0
        
        # Process specified parent blocks
        for block_idx in range(start, end + 1):
            px_idx, py_idx, pz_idx = self.get_parent_block_coords(block_idx)
            
            print(f"Processing block {block_idx} at position ({px_idx},{py_idx},{pz_idx})", file=sys.stderr)
            
            # Extract parent block data
            parent_data, base_x, base_y, base_z = self.extract_parent_block_data(px_idx, py_idx, pz_idx)

            try:

                # Predict the class of this parent block
                predicted_label, feats = trainer.predict_block(parent_data, pz_idx, py_idx, px_idx)
                print(f"Predicted label for block ({px_idx},{py_idx},{pz_idx}): {predicted_label}")

            except Exception as e:
                print(f"Prediction failed for block {block_idx}: {e}", file=sys.stderr)
                predicted_label = "chaotic"  # fallback

            # Compress this parent block
            try:
                blocks = self.process_parent_block(parent_data, block_idx)
            except Exception as e:
                print(f"  ERROR: {e}, using fallback", file=sys.stderr)
                blocks = self.naive_compression(parent_data)
            
            # Adjust coordinates to global position
            for block in blocks:
                block.x += base_x
                block.y += base_y
                block.z += base_z
            
            all_blocks.extend(blocks)
            blocks_processed += 1
        
        print(f"Total: {blocks_processed} parent blocks -> {len(all_blocks)} output blocks", file=sys.stderr)
        compression_ratio = (blocks_processed * self.parent_x * self.parent_y * self.parent_z) / len(all_blocks)
        print(f"Compression ratio: {compression_ratio:.2f}x", file=sys.stderr)
        
        # Write to CSV file (append mode)
        with open(self.output_file, 'a') as f:
            for block in all_blocks:
                f.write(f"{block.x},{block.y},{block.z},{block.dx},{block.dy},{block.dz},{block.label}\n")
        
        print(f"Output written to {self.output_file}", file=sys.stderr)
        
if __name__ == "__main__":
    # Parse command line arguments
    if len(sys.argv) >= 5:
        start_block = int(sys.argv[1])
        end_block = int(sys.argv[2])
        output_file = sys.argv[3]
        compress_bool = sys.argv[4].lower()
        input_file = 'The_Real_One.txt'
        compressor = BlockCompressor(start_block=start_block, 
                                   end_block=end_block, 
                                   output_file=output_file)
        trainer = Trainer(input_file)
        predicted_dict = trainer.train()

        if compress_bool == 'true':
            compressor.compress()

    else:
        print("Usage: python compress.py start_block end_block output_file < input.csv compress_boolean(true | false)", file=sys.stderr)
        print("Example: python compress.py 0 2 output.csv < input2.csv true", file=sys.stderr)
        sys.exit(1)
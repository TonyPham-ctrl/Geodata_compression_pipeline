import sys
from typing import List, Tuple, Optional

class Spec:
    def __init__(self, x: int, y: int, z: int, px: int, py: int, pz: int):
        self.x = x
        self.y = y
        self.z = z
        self.px = px
        self.py = py
        self.pz = pz

def rstrip_inplace(s: str) -> str:
    while s and s[-1] in ' \t\r\n\f\v':
        s = s[:-1]
    return s

def trim_inplace(s: str) -> str:
    return s.strip(' \t\r\n\f\v')

def vmask(x: int, y: int, z: int) -> int:
    return 1 << (z*4 + y*2 + x)

def build_all_cuboids_masks() -> List[Tuple[int, int, int, int, int, int, int]]:
    res = []
    for lz in range(2):
        for ldz in range(1, 2-lz+1):
            for ly in range(2):
                for ldy in range(1, 2-ly+1):
                    for lx in range(2):
                        for ldx in range(1, 2-lx+1):
                            m = 0
                            for z in range(ldz):
                                for y in range(ldy):
                                    for x in range(ldx):
                                        m |= vmask(lx+x, ly+y, lz+z)
                            res.append((lx, ly, lz, ldx, ldy, ldz, m))
    return res

class Block:
    def __init__(self, x: int, y: int, z: int, dx: int, dy: int, dz: int, lab: str):
        self.x = x
        self.y = y
        self.z = z
        self.dx = dx
        self.dy = dy
        self.dz = dz
        self.lab = lab

class Cand:
    def __init__(self, x: int, y: int, z: int, dx: int, dy: int, dz: int, mask: int, lab: str):
        self.x = x
        self.y = y
        self.z = z
        self.dx = dx
        self.dy = dy
        self.dz = dz
        self.mask = mask
        self.lab = lab

def solve_tile_optimal(lab: List[List[List[str]]], cuboids: List[Tuple[int, int, int, int, int, int, int]]) -> List[Block]:
    C = []
    for t in cuboids:
        lx, ly, lz, dx, dy, dz, mask = t
        L = lab[lz][ly][lx]
        ok = True
        for z in range(dz):
            if not ok:
                break
            for y in range(dy):
                if not ok:
                    break
                for x in range(dx):
                    if lab[lz+z][ly+y][lx+x] != L:
                        ok = False
                        break
        if ok:
            C.append(Cand(lx, ly, lz, dx, dy, dz, mask, L))

    FULL = 0xFF
    dp = [float('inf')] * 256
    pre = [-1] * 256
    pre_cand = [-1] * 256
    dp[0] = 0

    for mask in range(FULL + 1):
        if dp[mask] >= float('inf') / 8:
            continue
        
        for i in range(len(C)):
            cm = C[i].mask
            
            if (cm & mask) != 0:
                continue
            nmask = mask | cm
            if dp[nmask] > dp[mask] + 1:
                dp[nmask] = dp[mask] + 1
                pre[nmask] = mask
                pre_cand[nmask] = i

    out_blocks = []
    cur = FULL
    while cur != 0:
        pc = pre_cand[cur]
        c = C[pc]
        out_blocks.append(Block(c.x, c.y, c.z, c.dx, c.dy, c.dz, c.lab))
        cur = pre[cur]
    
    return out_blocks

def main():
    # Read header
    header = input().strip()
    if not header:
        print("empty input", file=sys.stderr)
        sys.exit(1)
    
    tokens = [token.strip() for token in header.split(',')]
    if len(tokens) != 6:
        print("bad header", file=sys.stderr)
        sys.exit(1)
    
    try:
        v6 = [int(token) for token in tokens]
    except ValueError:
        print("bad header", file=sys.stderr)
        sys.exit(1)
    
    spec = Spec(v6[0], v6[1], v6[2], v6[3], v6[4], v6[5])
    X, Y, Z = spec.x, spec.y, spec.z
    PX, PY, PZ = spec.px, spec.py, spec.pz
    
    if not (PX == 2 and PY == 2 and PZ == 2):
        print("This optimized solver requires parent=(2,2,2)", file=sys.stderr)
        sys.exit(1)
    labelByChar = [chr(i) for i in range(256)]

    while True:
        try:
            line = input()
            line = rstrip_inplace(line)
            if not line:
                break
            
            pos = line.find(',')
            if pos == -1:
                break
            
            t = trim_inplace(line[:pos])
            lab = trim_inplace(line[pos+1:])
            if len(t) != 1:
                break
            
            labelByChar[ord(t[0])] = lab
        except EOFError:
            break

    out = []
    
    def append_int(v: int):
        out.append(str(v))
    
    def append_char(c: str):
        out.append(c)
    
    def append_str(s: str):
        out.append(s)

    cuboids = build_all_cuboids_masks()
    layer = []
    
    # Read layers
    try:
        for z in range(Z):
            for y in range(Y):
                line = input()
                line = rstrip_inplace(line)
                if len(line) != X:
                    print(f"Row len {len(line)} != x {X}", file=sys.stderr)
                    sys.exit(1)
                layer.append(line)
            
            try:
                sep = input()
                s2 = trim_inplace(sep)
                if s2:
                    pass
            except EOFError:
                pass
    except EOFError:
        print("unexpected EOF", file=sys.stderr)
        sys.exit(1)


    for z0 in range(0, Z, 2):
        for y0 in range(0, Y, 2):
            for x0 in range(0, X, 2):

                lab = [[[None for _ in range(2)] for _ in range(2)] for _ in range(2)]
                lab[0][0][0] = labelByChar[ord(layer[(z0+0)*Y + (y0+0)][x0+0])]
                lab[0][0][1] = labelByChar[ord(layer[(z0+0)*Y + (y0+0)][x0+1])]
                lab[0][1][0] = labelByChar[ord(layer[(z0+0)*Y + (y0+1)][x0+0])]
                lab[0][1][1] = labelByChar[ord(layer[(z0+0)*Y + (y0+1)][x0+1])]
                lab[1][0][0] = labelByChar[ord(layer[(z0+1)*Y + (y0+0)][x0+0])]
                lab[1][0][1] = labelByChar[ord(layer[(z0+1)*Y + (y0+0)][x0+1])]
                lab[1][1][0] = labelByChar[ord(layer[(z0+1)*Y + (y0+1)][x0+0])]
                lab[1][1][1] = labelByChar[ord(layer[(z0+1)*Y + (y0+1)][x0+1])]

                # Check if all labels are the same
                if (lab[0][0][0] == lab[0][0][1] == lab[0][1][0] == lab[0][1][1] ==
                    lab[1][0][0] == lab[1][0][1] == lab[1][1][0] == lab[1][1][1]):
                    append_int(x0)
                    append_char(',')
                    append_int(y0)
                    append_char(',')
                    append_int(z0)
                    append_char(',')
                    append_int(2)
                    append_char(',')
                    append_int(2)
                    append_char(',')
                    append_int(2)
                    append_char(',')
                    append_str(lab[0][0][0])
                    append_char('\n')
                    continue

                blocks = solve_tile_optimal(lab, cuboids)
                for b in blocks:
                    append_int(x0 + b.x)
                    append_char(',')
                    append_int(y0 + b.y)
                    append_char(',')
                    append_int(z0 + b.z)
                    append_char(',')
                    append_int(b.dx)
                    append_char(',')
                    append_int(b.dy)
                    append_char(',')
                    append_int(b.dz)
                    append_char(',')
                    append_str(b.lab)
                    append_char('\n')

    sys.stdout.write(''.join(out))

if __name__ == "__main__":
    main()
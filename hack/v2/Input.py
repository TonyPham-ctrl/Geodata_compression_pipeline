# input.py — input handling / controller
# Depends on Algorithm.CompressionContext

from Algorithm import CompressionContext
import sys

class CompressorController:
    def __init__(self):
        self.hasPush = False
        self.pushLine = ""
        self.tag_to_label = {}
        self.x_count = 0
        self.y_count = 0
        self.z_count = 0
        self.px = 0
        self.py = 0
        self.pz = 0
        self.ctx = CompressionContext()

    def readline(self):
        if self.hasPush:
            out = self.pushLine
            self.hasPush = False
            return out
        try:
            out = input().rstrip('\r')
            return out
        except EOFError:
            return None

    def unread(self, s):
        self.pushLine = s
        self.hasPush = True

    def takeInput(self):
        line = self.readline()
        if line is None:
            print("empty input", file=sys.stderr)
            sys.exit(1)
        try:
            parts = [int(p.strip()) for p in line.split(',')]
            if len(parts) != 6:
                raise ValueError
            self.x_count, self.y_count, self.z_count, self.px, self.py, self.pz = parts
        except:
            print("bad header: need 6 comma-separated integers", file=sys.stderr)
            sys.exit(1)
        self.ctx.configure(self.x_count, self.y_count, self.px, self.py, self.pz)
        self.tag_to_label.clear()
        def trim(t):
            return t.strip(" \t\r\n")
        while True:
            line = self.readline()
            if line is None:
                break
            s = trim(line)
            if not s:
                break
            pos = s.find(',')
            if pos == -1:
                self.unread(line)
                break
            tag = trim(s[:pos])
            lab = trim(s[pos+1:])
            if len(tag) != 1:
                print(f"tag must be a single character: {tag}", file=sys.stderr)
                sys.exit(1)
            self.tag_to_label[tag[0]] = lab

    def labelOf(self, ch):
        return self.tag_to_label.get(ch, str(ch))

    def runCompressor(self):
        def emit(x, y, z, dx, dy, dz, lab):
            print(f"{x},{y},{z},{dx},{dy},{dz},{lab}")
        labelOfFn = self.labelOf
        for z in range(self.z_count):
            self.ctx.startSlice(z)
            for y in range(self.y_count):
                while True:
                    line = self.readline()
                    if line is None:
                        print(f"unexpected EOF in slice data at z={z}, y={y}", file=sys.stderr)
                        sys.exit(1)
                    if line.strip():
                        break
                if len(line) != self.x_count:
                    print(f"row length {len(line)} != x_count {self.x_count}", file=sys.stderr)
                    sys.exit(1)
                self.ctx.processRow(z, y, line, labelOfFn, emit)
            self.ctx.endSlice(z, emit, labelOfFn)
            self.ctx.endZBandIfNeeded(z, emit)
            line = self.readline()
            if line is not None and line.strip():
                self.unread(line)

    def writeOutput(self):
        def emit(x, y, z, dx, dy, dz, lab):
            print(f"{x},{y},{z},{dx},{dy},{dz},{lab}")
        self.ctx.finish(emit)

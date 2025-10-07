# Algorithm.py — core data structures and compression logic
# Extracted from original main.py
# Upgraded for better compression by trying horizontal-first and vertical-first merging in XY bands

import sys

class XYKey:
    def __init__(self, x, dx, lab):
        self.x = x
        self.dx = dx
        self.lab = lab

    def __hash__(self):
        return hash((self.x, self.dx, self.lab))

    def __eq__(self, other):
        if not isinstance(other, XYKey):
            return False
        return (self.x, self.dx, self.lab) == (other.x, other.dx, other.lab)

class VKey:
    def __init__(self, y, dy, lab):
        self.y = y
        self.dy = dy
        self.lab = lab

    def __hash__(self):
        return hash((self.y, self.dy, self.lab))

    def __eq__(self, other):
        if not isinstance(other, VKey):
            return False
        return (self.y, self.dy, self.lab) == (other.y, other.dy, other.lab)

class ZKey:
    def __init__(self, x, y, dx, dy, lab):
        self.x = x
        self.y = y
        self.dx = dx
        self.dy = dy
        self.lab = lab

    def __hash__(self):
        return hash((self.x, self.y, self.dx, self.dy, self.lab))

    def __eq__(self, other):
        if not isinstance(other, ZKey):
            return False
        return (self.x, self.y, self.dx, self.dy, self.lab) == (other.x, other.y, other.dx, other.dy, other.lab)

class ActiveStrip:
    def __init__(self, start, length):
        self.start = start
        self.length = length

class Prism:
    def __init__(self, x, y, z0, dx, dy, dz, lab):
        self.x = x
        self.y = y
        self.z0 = z0
        self.dx = dx
        self.dy = dy
        self.dz = dz
        self.lab = lab

class Rect:
    def __init__(self, x, y, dx, dy, lab):
        self.x = x
        self.y = y
        self.dx = dx
        self.dy = dy
        self.lab = lab

class CompressionContext:
    def __init__(self):
        self.X = 0
        self.Y = 0
        self.PX = 0
        self.PY = 0
        self.PZ = 0
        self.tilesX = 0
        self.bandRows = []
        self.curTileY = -1
        self.activeZ = {}
        self.seenZ = set()

    def configure(self, X, Y, PX, PY, PZ):
        self.X = X
        self.Y = Y
        self.PX = PX
        self.PY = PY
        self.PZ = PZ
        self.tilesX = (X + PX - 1) // PX
        self.bandRows = [[] for _ in range(self.tilesX)]
        self.curTileY = -1
        self.activeZ.clear()
        self.seenZ.clear()

    def startSlice(self, z):
        self.curTileY = -1
        for m in self.bandRows:
            m.clear()
        self.seenZ.clear()

    def endSlice(self, z, emit, labelOf):
        self.flushXYBandToZ(z, emit, labelOf)
        toFlush = []
        for k in self.activeZ:
            if k not in self.seenZ:
                toFlush.append(k)
        for k in toFlush:
            P = self.activeZ[k]
            emit(P.x, P.y, P.z0, P.dx, P.dy, P.dz, P.lab)
            del self.activeZ[k]
        self.seenZ.clear()

    def endZBandIfNeeded(self, z, emit):
        if (z + 1) % self.PZ == 0:
            for P in list(self.activeZ.values()):
                emit(P.x, P.y, P.z0, P.dx, P.dy, P.dz, P.lab)
            self.activeZ.clear()

    def finish(self, emit):
        for P in list(self.activeZ.values()):
            emit(P.x, P.y, P.z0, P.dx, P.dy, P.dz, P.lab)
        self.activeZ.clear()

    def flushXYBandToZ(self, z, emit, labelOf):
        if self.curTileY == -1:
            return
        y0 = self.curTileY * self.PY
        for tx in range(self.tilesX):
            band = self.bandRows[tx]
            if band:
                rectangles = self.get_rectangles_from_band(tx, y0, band, labelOf)
                for R in rectangles:
                    self.feedRectToZ(z, R, emit)
                self.bandRows[tx].clear()

    def feedRectToZ(self, z, R, emit):
        k = ZKey(R.x, R.y, R.dx, R.dy, R.lab)
        if k in self.activeZ and self.activeZ[k].z0 + self.activeZ[k].dz == z:
            self.activeZ[k].dz += 1
        else:
            if k in self.activeZ:
                P = self.activeZ[k]
                emit(P.x, P.y, P.z0, P.dx, P.dy, P.dz, P.lab)
                del self.activeZ[k]
            self.activeZ[k] = Prism(R.x, R.y, z, R.dx, R.dy, 1, R.lab)
        self.seenZ.add(k)

    def get_horizontal_first(self, tx, y0, band, labelOf):
        table = {}
        rectangles = []
        for band_y in range(len(band)):
            row = band[band_y]
            seen = set()
            i = 0
            xmax = len(row)
            while i < xmax:
                ch = row[i]
                j = i + 1
                while j < xmax and row[j] == ch:
                    j += 1
                lab = labelOf(ch)
                key = XYKey(tx * self.PX + i, j - i, lab)
                if key in table:
                    table[key].length += 1
                else:
                    table[key] = ActiveStrip(y0 + band_y, 1)
                seen.add(key)
                i = j
            to_erase = [k for k in table if k not in seen]
            for k in to_erase:
                astrip = table.pop(k)
                R = Rect(k.x, astrip.start, k.dx, astrip.length, k.lab)
                rectangles.append(R)
        for k, astrip in list(table.items()):
            R = Rect(k.x, astrip.start, k.dx, astrip.length, k.lab)
            rectangles.append(R)
        return rectangles

    def get_vertical_first(self, tx, y0, band, labelOf):
        table = {}
        rectangles = []
        band_width = len(band[0]) if band else 0
        for band_x in range(band_width):
            column = [band[band_y][band_x] for band_y in range(len(band))]
            seen = set()
            i = 0
            ymax = len(column)
            while i < ymax:
                ch = column[i]
                j = i + 1
                while j < ymax and column[j] == ch:
                    j += 1
                lab = labelOf(ch)
                key = VKey(y0 + i, j - i, lab)
                if key in table:
                    table[key].length += 1
                else:
                    table[key] = ActiveStrip(tx * self.PX + band_x, 1)
                seen.add(key)
                i = j
            to_erase = [k for k in table if k not in seen]
            for k in to_erase:
                astrip = table.pop(k)
                R = Rect(astrip.start, k.y, astrip.length, k.dy, k.lab)
                rectangles.append(R)
        for k, astrip in list(table.items()):
            R = Rect(astrip.start, k.y, astrip.length, k.dy, k.lab)
            rectangles.append(R)
        return rectangles

    def get_rectangles_from_band(self, tx, y0, band, labelOf):
        horiz = self.get_horizontal_first(tx, y0, band, labelOf)
        vert = self.get_vertical_first(tx, y0, band, labelOf)
        if len(vert) < len(horiz):
            return vert
        return horiz

    def processRow(self, z, y, row, labelOf, emit):
        tileY = y // self.PY
        if self.curTileY != -1 and tileY != self.curTileY:
            self.flushXYBandToZ(z, emit, labelOf)
        if tileY != self.curTileY:
            for m in self.bandRows:
                m.clear()
            self.curTileY = tileY
        ox = 0
        tx = 0
        while ox < self.X:
            xmax = min(ox + self.PX, self.X)
            band_segment = row[ox:xmax]
            self.bandRows[tx].append(band_segment)
            ox += self.PX
            tx += 1
        if (y + 1) % self.PY == 0:
            self.flushXYBandToZ(z, emit, labelOf)
            self.curTileY = -1
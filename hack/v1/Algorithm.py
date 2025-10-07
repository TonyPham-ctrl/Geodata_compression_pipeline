# algorithm.py — core data structures and compression logic
# Extracted from original main.py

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


class ActiveRect:
    def __init__(self, y0, dy):
        self.y0 = y0
        self.dy = dy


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
        self.xyTables = []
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
        self.xyTables = [{} for _ in range(self.tilesX)]
        self.curTileY = -1
        self.activeZ.clear()
        self.seenZ.clear()

    def startSlice(self, z):
        self.curTileY = -1
        for m in self.xyTables:
            m.clear()
        self.seenZ.clear()

    def endSlice(self, z, emit):
        self.flushXYBandToZ(z, emit)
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

    def flushXYBandToZ(self, z, emit):
        for tbl in self.xyTables:
            for k, ar in list(tbl.items()):
                R = Rect(k.x, ar.y0, k.dx, ar.dy, k.lab)
                self.feedRectToZ(z, R, emit)
            tbl.clear()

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

    def processRow(self, z, y, row, labelOf, emit):
        tileY = y // self.PY
        if self.curTileY != -1 and tileY != self.curTileY:
            self.flushXYBandToZ(z, emit)
        if tileY != self.curTileY:
            for m in self.xyTables:
                m.clear()
            self.curTileY = tileY
        ox = 0
        tx = 0
        while ox < self.X:
            xmax = min(ox + self.PX, self.X)
            table = self.xyTables[tx]
            seen = set()
            i = ox
            while i < xmax:
                ch = row[i]
                j = i + 1
                while j < xmax and row[j] == ch:
                    j += 1
                lab = labelOf(ch)
                key = XYKey(i, j - i, lab)
                if key in table:
                    table[key].dy += 1
                else:
                    table[key] = ActiveRect(y, 1)
                seen.add(key)
                i = j
            to_erase = [it for it in table if it not in seen]
            for it in to_erase:
                k = it
                ar = table[k]
                R = Rect(k.x, ar.y0, k.dx, ar.dy, k.lab)
                self.feedRectToZ(z, R, emit)
                del table[k]
            ox += self.PX
            tx += 1
        if (y + 1) % self.PY == 0:
            self.flushXYBandToZ(z, emit)
            self.curTileY = -1
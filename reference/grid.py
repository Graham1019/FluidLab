"""Count/offset/scatter reference. Particle identities are their input indices."""
import math
from itertools import product

from .fluid import norm, sub


class Grid:
    def __init__(self, low, high, h, points):
        self.low, self.high, self.h = low, high, h
        self.dims = tuple(math.ceil((b-a)/h) for a,b in zip(low,high))
        size = math.prod(self.dims)
        self.counts = [0]*size
        coords = [self.coord(p) for p in points]
        for coord in coords:
            self.counts[self.key(coord)] += 1
        self.offsets = [0]
        for n in self.counts:
            self.offsets.append(self.offsets[-1]+n)
        self.indices = [-1]*self.offsets[-1]
        cursor = self.offsets[:-1]
        # Deliberately scatter in the reverse of input order. Consumers compare sets.
        for i in reversed(range(len(points))):
            cell = self.key(coords[i])
            self.indices[cursor[cell]] = i
            cursor[cell] += 1

    def coord(self, p):
        if any(not math.isfinite(x) or x<a or x>b for x,a,b in zip(p,self.low,self.high)):
            raise ValueError("invalid particle position")
        return tuple(min(n-1,math.floor((x-a)/self.h)) for x,a,n in zip(p,self.low,self.dims))

    def key(self, coord):
        x,y,z = coord
        return x + self.dims[0]*(y + self.dims[1]*z)

    def candidates(self, p, central_only=False):
        c = self.coord(p)
        neighbors = [(0,0,0)] if central_only else product((-1,0,1),repeat=3)
        ids = []
        for delta in neighbors:
            key = tuple(a+b for a,b in zip(c,delta))
            if all(0 <= a < n for a,n in zip(key,self.dims)):
                i=self.key(key)
                ids.extend(self.indices[self.offsets[i]:self.offsets[i+1]])
        return ids

    def neighbors(self, p, i, central_only=False):
        return {j for j in self.candidates(p[i],central_only) if norm(sub(p[j],p[i]))<self.h}

"""SI double-precision oracle. PBF sums over all particle IDs independently of the grid."""
import math
from dataclasses import dataclass
from itertools import product

ZERO = (0., 0., 0.)
LOW = (-1.6, 0., -.8)
HIGH = (1.6, 1.8, .8)


def add(a, b):
    return (a[0]+b[0], a[1]+b[1], a[2]+b[2])


def sub(a, b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])


def scale(a, k):
    return (a[0]*k, a[1]*k, a[2]*k)


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def norm(a):
    return math.sqrt(dot(a, a))


def poly6(r, h):
    if r >= h:
        return 0.0
    return 315 / (64*math.pi*h**9) * (h*h - r*r)**3


def spiky(difference, r, h):
    if r == 0 or r >= h:
        return ZERO
    return scale(difference, -45/(math.pi*h**6) * (h-r)**2/r)


@dataclass(frozen=True)
class Model:
    spacing: float = .060
    rho0: float = 1000.0

    @property
    def h(self):
        return 2*self.spacing

    @property
    def volume(self):
        layers = math.ceil(self.h/self.spacing)
        offsets = product(range(-layers, layers+1), repeat=3)
        return 1 / math.fsum(poly6(norm(v)*self.spacing, self.h) for v in offsets)

    @property
    def epsilon(self):
        return .1/self.h**2

    @property
    def k(self):
        return .0001*self.h**2


def all_rows(p, h, candidates=None):
    """Return ALL physically supported neighbors including self once, with distances."""
    for i, x in enumerate(p):
        ids = range(len(p)) if candidates is None else candidates[i]
        row = []
        for j in ids:
            dx = sub(x, p[j])
            r = norm(dx)
            if r < h:
                row.append((j, dx, r))
        yield row


def constraints(p, model=Model(), pressure=True, *, omit_center=False, reverse=False, candidates=None):
    h = model.h
    volume = model.volume
    k = model.k if pressure else 0.
    reference_weight = poly6(.3*h, h)
    lambdas, densities, corrections, pairs = [], [], [], []
    for i, row in enumerate(all_rows(p, h, candidates)):
        grams = []
        gradients = []
        for j, dx, r in row:
            w = poly6(r, h)
            grams.append(model.rho0 * volume * w)
            if j != i:
                gradients.append((j, scale(spiky(dx, r, h), volume), -k*(w/reference_weight)**4))
        rho = math.fsum(grams)
        g_center = tuple(math.fsum(g[axis] for _, g, _ in gradients) for axis in range(3))
        denominator = math.fsum(dot(g,g) for _,g,_ in gradients)
        if not omit_center:
            denominator += dot(g_center, g_center)
        densities.append(rho)
        lambdas.append(-(rho/model.rho0-1)/(denominator+model.epsilon))
        pairs.append(gradients)
    for i, row in enumerate(pairs):
        dp = tuple(math.fsum((lambdas[i]+lambdas[j]+scorr)*g[a] for j,g,scorr in row) for a in range(3))
        corrections.append(scale(dp,-1) if reverse else dp)
    return densities, lambdas, corrections


def container(p, radius, low=LOW, high=HIGH):
    return tuple(max(a+radius, min(v, b-radius)) for v,a,b in zip(p, low, high))


def sphere(p, center, radius):
    d = sub(p,center)
    r = norm(d)
    if r >= radius:
        return p
    direction = scale(d, 1/r) if r else (1.,0.,0.)
    return add(center,scale(direction,radius))


def box(p, center, extents):
    d = sub(p,center)
    margins = tuple(e-abs(v) for e,v in zip(extents,d))
    if min(margins) <= 0:
        return p
    axis = min(range(3), key=margins.__getitem__)
    result = list(p)
    result[axis] = center[axis] + (extents[axis] if d[axis]>=0 else -extents[axis])
    return tuple(result)



def sweep_sphere(start, end, old_center, new_center, expanded_radius):
    """Double oracle: locate first entry by bisection up to the closest point.

    Relative endpoints use the two centers of a translating sphere. A contact
    constrains the endpoint to the exterior half-space of its tangent plane.
    """
    a, b = sub(start, old_center), sub(end, new_center)
    delta = sub(b, a)
    if norm(a) <= expanded_radius:
        contact = a if norm(a) > 0 else delta
        outward = scale(contact, 1 / norm(contact)) if norm(contact) > 0 else (1., 0., 0.)
    else:
        distance2 = dot(delta, delta)
        if distance2 == 0:
            return end
        closest = max(0., min(1., -dot(a, delta) / distance2))
        if norm(add(a, scale(delta, closest))) >= expanded_radius:
            return end
        lo, hi = 0., closest
        for _ in range(60):
            mid = (lo + hi) * .5
            if norm(add(a, scale(delta, mid))) > expanded_radius:
                lo = mid
            else:
                hi = mid
        contact = add(a, scale(delta, hi))
        outward = scale(contact, 1 / norm(contact))
    depth = max(0., expanded_radius - dot(b, outward))
    return add(end, scale(outward, depth))


def sweep_box(start, end, old_center, new_center, expanded_half_extents):
    """Double oracle: test each entering face against its bounded rectangle."""
    a, b = sub(start, old_center), sub(end, new_center)
    delta = sub(b, a)
    extents = expanded_half_extents
    if all(abs(x) < h for x, h in zip(a, extents)):
        axis = min(range(3), key=lambda i: extents[i] - abs(a[i]))
        sign = 1 if a[axis] >= 0 else -1
    else:
        faces = []
        for i in range(3):
            if delta[i] == 0:
                continue
            side = -1 if delta[i] > 0 else 1
            t = (side * extents[i] - a[i]) / delta[i]
            if not 0 <= t < 1:
                continue
            point = add(a, scale(delta, t))
            # On a shared edge, entering requires inward travel on each boundary.
            if all(abs(point[j]) < extents[j] or
                   (abs(point[j]) == extents[j] and point[j] * delta[j] < 0)
                   for j in range(3) if j != i):
                faces.append((t, i, side))
        if not faces:
            return end
        _, axis, sign = min(faces)
    result = list(end)
    if sign * b[axis] < extents[axis]:
        result[axis] = new_center[axis] + sign * extents[axis]
    return tuple(result)


def contact_velocity(start, free_end, corrected_end, old_center, new_center, expanded, sweep, dt):
    """Recover velocity from distance moved, excluding passive overlap recovery.

    Measure initial penetration and prediction repair with two independent
    position queries. Jacobi iteration may have moved the final endpoint again.
    """
    displacement = sub(corrected_end, start)
    old_surface = sweep(start, start, old_center, old_center, expanded)
    depth = norm(sub(old_surface, start))
    if depth > 0:
        predicted = sweep(start, free_end, old_center, new_center, expanded)
        repair = sub(predicted, free_end)
        length = norm(repair)
        if length > 0:
            normal = scale(repair, 1 / length)
            applied = min(depth, length, max(0., dot(normal, displacement)))
            displacement = sub(displacement, scale(normal, applied))
    return scale(displacement, 1 / dt)


def gate_sweep(start, end, gate_bottom, particle_radius):
    """Clip a center segment against an x slab extending above the gate underside.

    The center starts outside the expanded gate. Find the interval in [0,1] for
    which all three half-spaces are satisfied, then slide along the entry plane.
    """
    left = -.12 - (.035 + particle_radius)
    right = -.12 + (.035 + particle_radius)
    underside = gate_bottom - particle_radius
    enter, leave, face = 0., 1., None
    # Each half-space has sign*(p[axis]-boundary) >= 0 on its interior.
    for axis, boundary, sign in ((0, left, 1), (0, right, -1), (1, underside, 1)):
        distance = sign * (start[axis] - boundary)
        travel = sign * (end[axis] - start[axis])
        if travel == 0.:
            if distance < 0.:
                return end
            continue
        crossing = -distance / travel
        if travel > 0.:
            if crossing > enter or (face is None and crossing == enter):
                enter, face = crossing, (axis, boundary)
        else:
            leave = min(leave, crossing)
        if enter > leave:
            return end
    if face is None:
        return end
    axis, boundary = face
    projected = list(end)
    projected[axis] = boundary
    return tuple(projected)


def advect(p, v, dt):
    return add(p,scale(add(v,(0.,-9.81*dt,0.)),dt))


def substep(p, v, dt, model=Model(), iterations=3):
    radius = .45*model.spacing
    predicted = [container(advect(x, speed, dt), radius) for x,speed in zip(p,v)]
    for iteration in range(iterations):
        _, _, correction = constraints(predicted, model)
        predicted = [container(add(x, dx), radius) for x,dx in zip(predicted,correction)]
    return predicted, [scale(sub(x, old), 1/dt) for x, old in zip(predicted,p)]


@dataclass
class Clock:
    step: float = 1/60
    max_ticks: int = 4
    tick: int = 0
    remainder: float = 0.0
    dropped: float = 0.0
    paused: bool = False

    def frame(self, elapsed):
        if elapsed < 0 or not math.isfinite(elapsed):
            raise ValueError("frame duration must be finite and nonnegative")
        if not self.paused:
            self.remainder += elapsed
            available = math.floor((self.remainder + self.step*1e-12)/self.step)
            self.tick += min(available,self.max_ticks)
            self.dropped += max(available-self.max_ticks,0)*self.step
            self.remainder = max(0., self.remainder-available*self.step)

    def single(self):
        self.tick += 1

    def reset(self):
        self.tick = 0
        self.remainder = self.dropped = 0.0

"""Closed-gate upstream invariant and open-gate outflow use different faces."""
GATE_X = -.12
GATE_HALF = .035
NEAR_PLANE_TOLERANCE = 1e-5


def gate_counts(positions, radius, closed):
    upstream = GATE_X - GATE_HALF - radius
    downstream = GATE_X + GATE_HALF + radius
    intrusions = sum(p[0] > upstream + NEAR_PLANE_TOLERANCE for p in positions) if closed else 0
    return intrusions, sum(p[0] > downstream for p in positions)


def collision_failures(samples):
    failures = []
    for row in samples:
        if row["closed_gate_violations"]:
            failures.append(f"Closed gate upstream plane violated by {row['closed_gate_violations']} particles at tick {row['tick']}")
        if row["sphere_penetrations"]:
            failures.append(f"Stationary sphere penetration at tick {row['tick']}")
    return failures

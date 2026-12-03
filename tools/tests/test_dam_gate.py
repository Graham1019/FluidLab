import unittest

from tools.native_metal.dam_metrics import collision_failures, gate_counts


class ClosedGate(unittest.TestCase):
    def test_partial_penetration_fails_before_far_plane(self):
        radius = .027
        near = -.12 - .035 - radius
        points = [(near, .5, 0), (near + .000009, .5, 0), (near + .000011, .5, 0)]
        intrusions, downstream = gate_counts(points, radius, True)
        self.assertEqual((intrusions, downstream), (1, 0))
        self.assertTrue(collision_failures([dict(tick=30, closed_gate_violations=intrusions, sphere_penetrations=0)]))

    def test_open_gate_counts_only_outflow(self):
        self.assertEqual(gate_counts([(-.12, .05, 0), (.2, .05, 0)], .027, False), (0, 1))

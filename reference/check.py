"""Run the platform-independent reference experiments. No Unity import or GPU is involved."""
import argparse
import json
import math
import platform
from itertools import product
from pathlib import Path
import statistics
import sys
import unittest

from . import fixtures
from .fluid import (
    HIGH, LOW, ZERO, Clock, Model, add, advect, box, constraints, contact_velocity, container, dot, gate_sweep,
    norm, poly6, scale, sphere, spiky, sub, substep, sweep_box, sweep_sphere,
)
from .grid import Grid
from .optics import intersect_water, ray_for_pixel, transmission

RESULTS = {}
MODEL = Model()


def stats(values):
    ordered = sorted(values)
    return {"n": len(ordered), "mean": statistics.mean(ordered),
            "median": statistics.median(ordered),
            "p95_nearest_rank": ordered[math.ceil(.95 * len(ordered)) - 1]}


def pencil(spacing):
    indices = list(product(range(-2, 3), repeat=3))
    points = [(x * spacing, .5 + y * spacing, z * spacing) for x, y, z in indices]
    return points, [i for i, xyz in enumerate(indices) if max(map(abs, xyz)) <= 1]


class Integration(unittest.TestCase):
    def test_gravity_fixed_ticks(self):
        dt = 1 / 120
        x, v = (0., 1.6, 0.), ZERO
        for _ in range(40):
            new = advect(x, v, dt)
            v = scale(sub(new, x), 1 / dt)
            x = new
        expected = 1.6 - 9.81 * dt * dt * 40 * 41 / 2
        self.assertAlmostEqual(x[1], expected, places=11)
        self.assertAlmostEqual(v[1], -40 * dt * 9.81, places=11)
        RESULTS["one_particle"] = {"substeps": 40, "dt_s": dt, "y_m": x[1], "vy_ms": v[1]}

    def test_clock_pause_step_drop_and_reset(self):
        clock = Clock()
        clock.frame(.5 * clock.step)
        clock.paused = True
        clock.frame(9.)
        clock.single()
        self.assertEqual(clock.tick, 1)
        self.assertEqual(clock.remainder, .5 * clock.step)
        clock.paused = False
        clock.frame(7 * clock.step)
        self.assertEqual(clock.tick, 5)
        self.assertAlmostEqual(clock.dropped, 3 * clock.step)
        self.assertAlmostEqual(clock.remainder, .5 * clock.step)
        for _ in range(3):
            clock.reset()
            self.assertEqual((clock.tick, clock.remainder, clock.dropped), (0, 0, 0))

    def test_gate_sweep(self):
        radius = .027
        left, right = -.12-(.035+radius), -.12+(.035+radius)
        high_y, near_y = .8, .54
        gate_bottom = .5
        underside = gate_bottom-radius
        # Both endpoints of each high-speed segment lie outside the gate.
        forward = gate_sweep((-.4,high_y,0.), (.21,high_y,.2), 0., radius)
        reverse = gate_sweep((.22,high_y,.2), (-.4,high_y,0.), 0., radius)
        self.assertEqual(forward, (left,high_y,.2))
        self.assertEqual(reverse, (right,high_y,0.))
        # Terminate just past the midplane. A nearest-face-only projection chooses the far side.
        center = gate_sweep((-.4,near_y,0.), (-.1199,near_y,0.), gate_bottom, radius)
        self.assertEqual(center, (left,near_y,0.))
        aperture = (.3,underside-.001,0.)
        self.assertEqual(gate_sweep((-.4,aperture[1],0.), aperture, gate_bottom, radius), aperture)
        up = gate_sweep((-.12,.2,0.), (-.12,.8,.13), gate_bottom, radius)
        self.assertEqual(up,(-.12,underside,.13))
        slide = gate_sweep((-.4,.8,0.), (.2,.64,.4), gate_bottom, radius)
        self.assertEqual(slide,(left,.64,.4))
        # Endpoint-only mutant crosses the entire tank gate without a contact.
        endpoint_only = box((.21,high_y,.2), (-.12,high_y,0.), (.035+radius,1.,1.))
        with self.assertRaises(AssertionError):
            self.assertEqual(endpoint_only, (left,high_y,.2))
        RESULTS["gate_sweep"] = {"expanded_left_m":left, "expanded_right_m":right,
                                 "closed_forward_x_m":forward[0], "closed_reverse_x_m":reverse[0],
                                 "near_center_x_m":center[0], "aperture_end_x_m":aperture[0],
                                 "underside_y_m":up[1], "endpoint_only_mutant_x_m":endpoint_only[0]}

    def test_projector_degeneracies(self):
        self.assertEqual(sphere(ZERO, ZERO, .25), (.25, 0, 0))
        self.assertEqual(sphere((0, .5, 0), ZERO, .25), (0, .5, 0))
        self.assertEqual(box(ZERO, ZERO, (.3, .3, .3)), (.3, 0, 0))
        self.assertEqual(box((.1, -.2, 0), ZERO, (.3, .3, .3)), (.1, -.3, 0))
        self.assertEqual(container((-9, -9, 9), .25), (LOW[0]+.25, LOW[1]+.25, HIGH[2]-.25))


class ObstacleContact(unittest.TestCase):
    # Binary fractions separate tangency from a near miss without decimal rounding.
    radius = .25
    half = (.25, .3125, .21875)
    shapes = ((sweep_sphere, radius), (sweep_box, half))

    def assertPoint(self, actual, expected):
        self.assertLess(math.dist(actual, expected), 1e-12, (actual, expected))

    def test_floor_sphere_to_box_clearance(self):
        samples = {}
        for count in (4096, 16384, 32768):
            spacing = .06 * (4096 / count) ** (1 / 3)
            radius = .45 * spacing
            floor = (0., LOW[1] + radius, 0.)
            box_half = tuple(value + radius for value in (.18, .21, .17))
            sphere_y = LOW[1] + .18 + 2 * radius + .001
            box_y = LOW[1] + .21 + 2 * radius + .001

            def tick(start_y):
                point = floor
                penetration = []
                y = start_y
                for _ in range(2):
                    next_y = min(box_y, y + .25 * spacing)
                    point = container(sweep_box(point, point, (0., y, 0.), (0., next_y, 0.), box_half), radius)
                    self.assertPoint(point, floor)
                    penetration.append(max(0., point[1] - (next_y - box_half[1])))
                    y = next_y
                return penetration

            # Target-only clamping leaves an overlap after the solver's final wall projection.
            old = tick(sphere_y)
            fixed = tick(box_y)
            self.assertGreater(old[0], 0.)
            self.assertEqual(fixed, [0., 0.])
            samples[str(count)] = {"target_only_penetration_m": old, "repaired_center_penetration_m": fixed}
        self.assertAlmostEqual(samples["32768"]["target_only_penetration_m"][-1], .014, places=12)
        RESULTS["floor_shape_switch"] = samples

    def test_fast_sweep_both_faces_and_particle_radius(self):
        for sweep, expanded in self.shapes:
            for side in (-1, 1):
                start = (side * .75, 0., 0.)
                end = (-side * .625, 0., 0.)
                contact = sweep(start, end, ZERO, ZERO, expanded)
                self.assertPoint(contact, (side * .25, 0., 0.))
                # A second inward step from an existing contact should stay there.
                self.assertPoint(sweep(contact, end, ZERO, ZERO, expanded), contact)
                self.assertPoint(sweep(contact, start, ZERO, ZERO, expanded), start)
        RESULTS["obstacle_sweep"] = {"expanded_x_radius_m": self.radius, "crossing_end_x_m": .625,
                                     "corrected_forward_x_m": -.25, "corrected_reverse_x_m": .25}

    def test_sphere_glancing_tangent_and_miss(self):
        for height in (self.radius - .001, self.radius, self.radius + .001):
            start, end = (-.75, height, 0.), (.75, height, 0.)
            actual = sweep_sphere(start, end, ZERO, ZERO, self.radius)
            if height < self.radius:
                normal = (-math.sqrt(1 - (height / self.radius)**2), height / self.radius, 0.)
                self.assertAlmostEqual(dot(actual, normal), self.radius)
                self.assertAlmostEqual(dot(sub(actual, end), (-normal[1], normal[0], 0.)), 0.)
                self.assertLess(norm(sub(actual, start)), norm(sub(end, start)))
            else:
                self.assertPoint(actual, end)

    def test_box_glancing_edges_parallel_axes_and_miss(self):
        for height in (self.half[1] - .001, self.half[1], self.half[1] + .001):
            start, end = (-.75, height, -.1), (.75, height, .1)
            actual = sweep_box(start, end, ZERO, ZERO, self.half)
            self.assertPoint(actual, (-.25, height, .1) if height < self.half[1] else end)
        # First contact at the x/y edge. X breaks a simultaneous entering-face tie.
        self.assertPoint(sweep_box((-.75, -.8125, 0.), (.75, .6875, 0.), ZERO, ZERO, self.half),
                         (-.25, .6875, 0.))

    def test_translating_shapes_and_fixed_correction_pose(self):
        for sweep, expanded in self.shapes:
            # Static particle, obstacle crosses it completely in one prediction.
            old, new = (-.625, 0., 0.), (.625, 0., 0.)
            pushed = sweep(ZERO, ZERO, old, new, expanded)
            self.assertPoint(pushed, (.875, 0., 0.))
            self.assertPoint(sweep(pushed, (.875 - .03, .01, 0.), new, new, expanded),
                             (.875, .01, 0.))
            # Entire path translated with the obstacle, zero relative velocity.
            self.assertPoint(sweep((-.625, .5, 0.), (.625, .5, 0.), old, new, expanded),
                             (.625, .5, 0.))

    def test_overlap_recovery_velocity(self):
        dt = 1 / 120
        for sweep, expanded in self.shapes:
            def velocity(start, free_end, new_center):
                final = sweep(start, free_end, ZERO, new_center, expanded)
                return contact_velocity(start, free_end, final, ZERO, new_center, expanded, sweep, dt)

            self.assertPoint(velocity(ZERO, ZERO, ZERO), ZERO)
            # An already separating particle retains its free speed.
            self.assertPoint(velocity((.24, 0., 0.), (.3, 0., 0.), ZERO), (.06 / dt, 0., 0.))
            # A translating obstacle transfers only its own normal travel.
            self.assertPoint(velocity((.24, 0., 0.), (.24, 0., 0.), (.015, 0., 0.)),
                             (.015 / dt, 0., 0.))
            self.assertPoint(velocity((.24, 0., 0.), (.24, 0., 0.), (-.04, 0., 0.)), ZERO)

    def test_overlaps_rest_near_zero_and_exits(self):
        for sweep, expanded in self.shapes:
            resting = (.25, 0., 0.)
            self.assertPoint(sweep(resting, resting, ZERO, ZERO, expanded), resting)
            self.assertPoint(sweep(resting, (.25 - 1e-10, 0., 0.), ZERO, ZERO, expanded), resting)
            self.assertPoint(sweep((.24, 0., 0.), (.24, 0., 0.), ZERO, ZERO, expanded), resting)
            self.assertPoint(sweep((.24, 0., 0.), (.4, 0., 0.), ZERO, ZERO, expanded), (.4, 0., 0.))
        self.assertPoint(sweep_sphere(ZERO, ZERO, ZERO, ZERO, self.radius), (.25, 0., 0.))
        self.assertPoint(sweep_box(ZERO, ZERO, ZERO, ZERO, self.half), (0., 0., self.half[2]))


class Neighborhood(unittest.TestCase):
    def test_grid_permutation_and_all_pairs(self):
        # Binary fractions make the exactly-at-support pair portable across platforms.
        h = .125
        p = [(0., 0., 0.), (h, 0., 0.), (1., 1., 1.),
             (.124, .124, .124), (.126, .126, .126)]
        for i in range(252):
            p.append((.69 + (i % 5) / 4096, .69 + (i % 7) / 4096, .69))
        grid = Grid(ZERO, (1., 1., 1.), h, p)
        self.assertEqual(grid.coord((1., 1., 1.)), (7, 7, 7))
        self.assertEqual(grid.offsets[-1], len(p))
        self.assertEqual(sorted(grid.indices), list(range(len(p))))
        self.assertTrue(all(b-a == c for a,b,c in zip(grid.offsets, grid.offsets[1:], grid.counts)))
        self.assertNotIn(1, grid.neighbors(p, 0))
        for i in range(len(p)):
            brute = {j for j, other in enumerate(p) if math.dist(p[i], other) < h}
            self.assertSetEqual(grid.neighbors(p, i), brute)
        expected = grid.neighbors(p, 3)
        with self.assertRaises(AssertionError):
            self.assertSetEqual(grid.neighbors(p, 3, central_only=True), expected)
        RESULTS["grid"] = {"cells": len(grid.counts), "offset_count": len(grid.offsets),
                           "ids": len(p), "largest_bucket": max(grid.counts),
                           "empty_cells": grid.counts.count(0), "terminal": grid.offsets[-1],
                           "central_only_mutant_missing": sorted(expected-grid.neighbors(p, 3, True))}

    def test_invalid_grid_inputs(self):
        for coord in [(-1e-15, 0, 0), (1 + 1e-12, 0, 0), (math.nan, 0, 0), (0, math.inf, 0)]:
            with self.subTest(coord=coord), self.assertRaises(ValueError):
                Grid(ZERO, (1., 1., 1.), .125, [coord])
        empty = Grid(ZERO, (1., 1., 1.), .125, [])
        self.assertEqual(sum(empty.counts), 0)
        self.assertEqual(empty.offsets[-1], 0)


class Density(unittest.TestCase):
    def test_mass_calibration_and_self_weight(self):
        s, h = MODEL.spacing, MODEL.h
        # Only the origin and the three integer shells strictly inside radius 2s contribute.
        weighted_sum = sum(count*poly6(s*math.sqrt(r2), h)
                           for r2, count in [(0, 1), (1, 6), (2, 12), (3, 8)])
        self.assertAlmostEqual(MODEL.volume * weighted_sum, 1., places=12)
        rho, lam, dp = constraints([ZERO])
        self.assertAlmostEqual(rho[0], MODEL.rho0*MODEL.volume*poly6(0., h))
        self.assertAlmostEqual(lam[0], (1 - rho[0]/MODEL.rho0)/MODEL.epsilon)
        self.assertEqual(dp[0], ZERO)
        RESULTS["calibration"] = {"h_m": h, "spacing_m": s, "mass_kg": MODEL.rho0*MODEL.volume,
                                  "epsilon_inv_m2": MODEL.epsilon, "k_m2": MODEL.k,
                                  "isolated_density_kg_m3": rho[0]}

    def test_two_particle_closed_form_and_missing_gradient(self):
        a = MODEL.spacing
        p = [(-a/2, 0., 0.), (a/2, 0., 0.)]
        rho, lam, dp = constraints(p, pressure=False)
        # For particle zero, the i and j gradient entries have equal squared norms.
        expected_density = MODEL.volume * (poly6(0, MODEL.h) + poly6(a, MODEL.h))
        g = MODEL.volume*45*(MODEL.h-a)**2/(math.pi*MODEL.h**6)
        expected_lambda = (1-expected_density)/(2*g*g + MODEL.epsilon)
        self.assertAlmostEqual(rho[0]/MODEL.rho0, expected_density, places=12)
        self.assertAlmostEqual(lam[0], expected_lambda, places=12)
        self.assertAlmostEqual(dp[0][0], 2*expected_lambda*g)
        self.assertEqual(dp[0], scale(dp[1], -1))
        mutant = constraints(p, pressure=False, omit_center=True)[1][0]
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(mutant, expected_lambda, places=8)
        RESULTS["symmetric_pair"] = {"rho_kg_m3": rho[0], "lambda_m2": lam[0],
                                     "dx_m": dp[0][0], "missing_gradient_lambda_m2": mutant}

    def test_fixture_and_artificial_pressure(self):
        oracle = fixtures.generate()
        checked_in = json.loads(fixtures.FIXTURE.read_text(encoding="utf-8"))
        fixtures.compare(checked_in, oracle)
        # Snapshot tolerance here is for double regeneration, separate from float GPU tolerances.
        for name in ("on", "off"):
            for field in ("rho", "lambda", "delta"):
                for a, b in zip(checked_in[name][field], oracle[name][field]):
                    components = zip(a.values(), b.values()) if field=="delta" else [(a,b)]
                    for stored, current in components:
                        self.assertTrue(math.isclose(stored, current, rel_tol=1e-12, abs_tol=1e-14))
        differences = [math.dist(tuple(a.values()), tuple(b.values()))
                       for a, b in zip(oracle["on"]["delta"], oracle["off"]["delta"])]
        self.assertGreater(max(differences), 4e-5)
        disabled = dict(oracle, on=oracle["off"])
        with self.assertRaises(AssertionError):
            fixtures.compare(disabled, oracle)
        self.assertEqual(oracle["on"]["lambda"], oracle["off"]["lambda"])
        self.assertEqual(oracle["on"]["rho"], oracle["off"]["rho"])
        RESULTS["pbf_fixture"] = {"count": len(oracle["positions"]),
                                  "pressure_delta_difference_max_m": max(differences)}

    def test_coincident_inputs(self):
        self.assertEqual(spiky(ZERO, 0., MODEL.h), ZERO)
        rho, lam, dp = constraints([ZERO, ZERO, (MODEL.h, 0., 0.)])
        self.assertTrue(all(math.isfinite(x) for x in rho + lam))
        self.assertEqual(dp, [ZERO]*3)
        self.assertAlmostEqual(rho[0], 2*MODEL.volume*MODEL.rho0*poly6(0., MODEL.h))

    def test_compressed_interior_and_wrong_sign(self):
        p, interior = pencil(.052)
        before, _, dx = constraints(p, pressure=False)

        def errors(density):
            return [max(density[i]/MODEL.rho0-1, 0.) for i in interior]

        def compressed_after(delta):
            corrected = [add(x, v) for x, v in zip(p, delta)]
            density, _, _ = constraints(corrected, pressure=False)
            return errors(density)

        def improvement(candidate):
            self.assertLess(statistics.mean(candidate), statistics.mean(errors(before)))

        after = compressed_after(dx)
        improvement(after)
        wrong = compressed_after(constraints(p, pressure=False, reverse=True)[2])
        with self.assertRaises(AssertionError):
            improvement(wrong)
        exposed = [i for i in range(len(p)) if i not in interior]
        RESULTS["compression"] = {"lattice_spacing_m": .052, "particles": len(p), "iterations": 1,
                                 "inner_before": stats(errors(before)), "inner_after": stats(after),
                                 "boundary_before": stats([max(before[i]/MODEL.rho0-1,0.) for i in exposed]),
                                 "wrong_sign_inner_mean": statistics.mean(wrong)}

    def test_iteration_crosses_cells(self):
        p, _ = pencil(.04)
        original = Grid(LOW, HIGH, MODEL.h, p)
        _, _, d = constraints(p, pressure=False)
        revised = [add(x, dx) for x, dx in zip(p, d)]
        fresh = Grid(LOW, HIGH, MODEL.h, revised)
        brute = [{j for j, y in enumerate(revised) if math.dist(x, y)<MODEL.h} for x in revised]
        self.assertEqual([fresh.neighbors(revised, i) for i in range(len(p))], brute)
        stale = [original.neighbors(revised, i) for i in range(len(p))]
        with self.assertRaises(AssertionError):
            self.assertEqual(stale, brute)
        RESULTS["iteration"] = {"particles_changing_cell": sum(original.coord(a)!=fresh.coord(b)
                                                              for a,b in zip(p, revised)),
                                "stale_grid_incorrect_neighbor_sets": sum(a!=b for a,b in zip(stale,brute))}

    def test_finite_fixed_tick_floor_experiment(self):
        # Small all-pairs dynamic experiment. The container projection is the only displacement bound.
        s = MODEL.spacing
        start = [(s*x, .55+s*y, s*z) for x,y,z in product(range(4), repeat=3)]
        pos, vel = start.copy(), [ZERO]*len(start)
        max_speed, floor = 0., 0
        first_step = substep(pos, vel, 1/120, MODEL)
        for _ in range(240):
            for _ in range(2):
                pos, vel = substep(pos, vel, 1/120, MODEL)
                for x, speed in zip(pos, vel):
                    self.assertTrue(all(math.isfinite(value) for value in x+speed))
                    self.assertEqual(x, container(x, .45*s))
                    floor += x[1] == LOW[1]+.45*s
                    max_speed = max(max_speed, norm(speed))
        self.assertGreater(floor, 0)
        self.assertEqual(substep(start, [ZERO]*len(start), 1/120, MODEL), first_step)
        rho, _, _ = constraints(pos)
        RESULTS["bounded_run"] = {"particles": len(pos), "ticks": 240, "substeps_per_tick": 2,
                                  "iterations": 3, "max_speed_ms": max_speed,
                                  "particle_substeps_at_floor": floor, "final_y_range_m": [min(x[1] for x in pos),max(x[1] for x in pos)],
                                  "terminal_all_positive_compression": stats([max(r/MODEL.rho0-1,0.) for r in rho])}


class Surface(unittest.TestCase):
    def test_intervals_normals_overlap_and_baffles(self):
        balls = [((0., 0., 3.), 1.)]
        axis = (0.,0.,1.)
        self.assertEqual(intersect_water([], axis), (math.inf, 0., None))
        for baffle, front, thickness in [(1.5, math.inf, 0.), (3., 2., 1.), (5.,2.,2.)]:
            self.assertEqual(intersect_water(balls, axis, baffle)[:2], (front, thickness))
        combined = intersect_water(balls + [((0.,0.,4.),1.)], axis)
        self.assertEqual(combined, (2., 4., (0.,0.,-1.)))
        with self.assertRaises(AssertionError):
            self.assertEqual(intersect_water(balls, axis, 3., ignore_occlusion=True)[1], 1.)
        # Sum of visible chords double-counts overlap by design.
        self.assertGreater(transmission(.7, 1.), transmission(.7, 2.))
        RESULTS["surface_axis"] = {"overlapped_front_m": combined[0], "overlapped_thickness_m": combined[1],
                                  "baffle_eye_z_m": [1.5,3.,5.], "visible_chords_m": [0.,1.,2.],
                                  "occlusion_disabled_middle_m": intersect_water(balls, axis, 3., ignore_occlusion=True)[1],
                                  "transmission_sigma_0_7": [transmission(.7,t) for t in [0.,1.,2.]]}

    def test_off_axis_ray_and_resize(self):
        for width,height in [(641,361),(1001,701)]:
            ray = ray_for_pixel(width//2,height//2,width,height,52)
            self.assertEqual(ray,(0.,0.,1.))
            off_axis = ray_for_pixel(width//2 + 41,height//2+11,width,height,52)
            center = scale(off_axis, 3.)
            depth, thick, normal = intersect_water([(center, 1.)], off_axis)
            self.assertAlmostEqual(depth, 2*off_axis[2], places=12)
            self.assertAlmostEqual(thick, 2., places=12)
            self.assertAlmostEqual(dot(normal, off_axis), -1., places=12)
            self.assertEqual(intersect_water([((10.,0.,3.),1.)],ray)[1], 0.)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="write numerical evidence after all assertions pass")
    args = parser.parse_args()
    if args.report:
        from tools.native_metal.provenance import ROOT, check_unchanged, source_receipt
        sources = [*(ROOT / "reference").glob("*.py"), fixtures.FIXTURE, ROOT / "tools/native_metal/provenance.py"]
        receipt = source_receipt(sources)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    if args.report:
        check_unchanged(receipt)
        report = {**receipt, "scope":"A: standalone CPU double reference", "python":platform.python_version(),
                  "machine":platform.machine(), "system":platform.system(),
                  "test_cases":result.testsRun, "results":RESULTS}
        args.report.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

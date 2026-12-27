"""Unit tests for depth normal reconstruction in Shaders/AutoMask.fxh."""

import math
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FAR_PLANE = 1000.0
DEPTH_ALIGNED = 0.6
DEPTH_UPRIGHT = 0.6


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(v, s):
    return (v[0] * s, v[1] * s, v[2] * s)


def cam_pos(offset, half_angle, depth):
    ray = (offset[0] * half_angle[0], offset[1] * half_angle[1], 1.0)
    inv_len = 1.0 / math.sqrt(dot(ray, ray))
    return scale(ray, depth * inv_len)


def depth_normal(p, px, py):
    a = sub(px, p)
    b = sub(py, p)
    la = dot(a, a)
    lb = dot(b, b)
    if la <= 1e-20 or lb <= 1e-20:
        return (0.0, 0.0, 0.0)
    na = scale(a, 1.0 / math.sqrt(la))
    nb = scale(b, 1.0 / math.sqrt(lb))
    cr = cross(na, nb)
    len_sq = dot(cr, cr)
    if len_sq <= 1e-12:
        return (0.0, 0.0, 0.0)
    inv_len = 1.0 / math.sqrt(len_sq)
    return (abs(cr[0] * inv_len), abs(cr[1] * inv_len), abs(cr[2] * inv_len))


def depth_invariant(p, px, py):
    n = depth_normal(p, px, py)
    if dot(n, n) < 0.5:
        return False
    return n[2] < DEPTH_ALIGNED or n[1] > DEPTH_UPRIGHT


def ray_dir(offset, half_angle):
    ray = (offset[0] * half_angle[0], offset[1] * half_angle[1], 1.0)
    return scale(ray, 1.0 / math.sqrt(dot(ray, ray)))


def plane_depth(offset, half_angle, plane_normal, plane_d):
    d = ray_dir(offset, half_angle)
    return (plane_d / dot(plane_normal, d)) / FAR_PLANE


def sample_plane(width, height, fov_deg, uv, plane_normal, plane_d):
    aspect = width / height
    tan_half = math.tan(math.radians(fov_deg) * 0.5)
    half_angle = (tan_half * aspect, tan_half)
    dx = (1.0 / width, 0.0)
    dy = (0.0, 1.0 / height)

    off = (uv[0] * 2.0 - 1.0, uv[1] * 2.0 - 1.0)
    off_x = ((uv[0] + dx[0]) * 2.0 - 1.0, (uv[1] + dx[1]) * 2.0 - 1.0)
    off_y = ((uv[0] + dy[0]) * 2.0 - 1.0, (uv[1] + dy[1]) * 2.0 - 1.0)

    p = cam_pos(off, half_angle, plane_depth(off, half_angle, plane_normal, plane_d))
    px = cam_pos(off_x, half_angle, plane_depth(off_x, half_angle, plane_normal, plane_d))
    py = cam_pos(off_y, half_angle, plane_depth(off_y, half_angle, plane_normal, plane_d))
    return p, px, py


class TestDepthNormal(unittest.TestCase):
    def test_floor_plane_across_resolutions_and_distances(self):
        resolutions = ((1920, 1080), (2560, 1440), (3840, 2160))
        distances = (2.0, 15.0, 100.0)
        fov_deg = 60.0
        tan_half = math.tan(math.radians(fov_deg) * 0.5)

        for width, height in resolutions:
            for dist in distances:
                off_y = -1.6 / (dist * tan_half)
                uv = (0.5, (off_y + 1.0) * 0.5)
                p, px, py = sample_plane(width, height, fov_deg, uv, (0.0, 1.0, 0.0), -1.6)
                n = depth_normal(p, px, py)
                self.assertAlmostEqual(dot(n, n), 1.0, places=5)
                self.assertGreater(n[1], 0.9, f"{width}x{height} dist={dist}: {n}")
                self.assertTrue(depth_invariant(p, px, py))

        # Raw cross-product squared length at 1440p/15m underflows the old 1e-12 guard.
        off_y = -1.6 / (15.0 * tan_half)
        uv = (0.5, (off_y + 1.0) * 0.5)
        p, px, py = sample_plane(2560, 1440, fov_deg, uv, (0.0, 1.0, 0.0), -1.6)
        raw_cr = cross(sub(px, p), sub(py, p))
        self.assertLess(dot(raw_cr, raw_cr), 1e-12)

    def test_front_wall(self):
        for dist in (10.0, 50.0):
            p, px, py = sample_plane(2560, 1440, 60.0, (0.5, 0.5), (0.0, 0.0, 1.0), dist)
            n = depth_normal(p, px, py)
            self.assertAlmostEqual(dot(n, n), 1.0, places=5)
            self.assertGreater(n[2], 0.9)
            self.assertFalse(depth_invariant(p, px, py))

    def test_side_wall(self):
        fov_deg = 60.0
        half_x = math.tan(math.radians(fov_deg) * 0.5) * (2560 / 1440)
        off_x = 3.0 / (10.0 * half_x)
        uv = ((off_x + 1.0) * 0.5, 0.5)
        p, px, py = sample_plane(2560, 1440, fov_deg, uv, (1.0, 0.0, 0.0), 3.0)
        n = depth_normal(p, px, py)
        self.assertAlmostEqual(dot(n, n), 1.0, places=5)
        self.assertGreater(n[0], 0.9)
        self.assertTrue(depth_invariant(p, px, py))

    def test_degenerate_and_unbound_depth(self):
        half_angle = (math.tan(math.radians(60.0) * 0.5) * (2560 / 1440), math.tan(math.radians(60.0) * 0.5))
        p0 = cam_pos((0.0, 0.0), half_angle, 0.0)
        px0 = cam_pos((1.0 / 2560, 0.0), half_angle, 0.0)
        py0 = cam_pos((0.0, 1.0 / 1440), half_angle, 0.0)
        self.assertEqual(depth_normal(p0, px0, py0), (0.0, 0.0, 0.0))
        self.assertFalse(depth_invariant(p0, px0, py0))

        pt = (0.0, 0.0, 0.01)
        self.assertEqual(depth_normal(pt, pt, pt), (0.0, 0.0, 0.0))
        self.assertFalse(depth_invariant(pt, pt, pt))

    def test_shader_source_wiring(self):
        fxh = (REPO / "Shaders" / "AutoMask.fxh").read_text(encoding="utf-8")
        fx = (REPO / "Shaders" / "AutoMask.fx").read_text(encoding="utf-8")

        self.assertIn("float3 AutoMaskDepthNormal(float3 p, float3 px, float3 py)", fxh)
        self.assertIn("cross(a * rsqrt(la), b * rsqrt(lb))", fxh)
        self.assertIn("float3 n = AutoMaskDepthNormal(p, px, py);", fxh)
        self.assertIn("AutoMaskDepthNormal(p, px, py).y", fx)


if __name__ == "__main__":
    unittest.main()

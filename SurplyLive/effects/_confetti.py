"""Confetti: a burst of little paper pieces that fly up and fall down. Shared by Guess the number
and the sprint's Road to success. Not an effect itself (the name starts with _)."""
import math

import cv2
import numpy as np

GOLD = (255, 200, 97)
CORAL = (242, 103, 94)
COLOURS = [GOLD, (111, 168, 220), (143, 211, 200), CORAL, (255, 255, 255)]


class Confetti:
    """burst(seed) once, then draw(frame, x, y, seconds since the burst, u, opacity) each frame."""

    def __init__(self, n=70, colours=None, lasts=3.2, spread=420, lift=(-700, -260)):
        self.n, self.colours, self.lasts = n, colours or COLOURS, lasts
        self.spread, self.lift = spread, lift
        self.key, self.p = None, None

    def burst(self, seed):
        if self.key == seed:
            return
        rnd = np.random.default_rng(int(seed * 1000) % 100000)
        n = self.n
        self.p = {"vx": rnd.uniform(-self.spread, self.spread, n), "vy": rnd.uniform(*self.lift, n),
                  "w": rnd.uniform(-9, 9, n), "c": rnd.integers(0, len(self.colours), n), "s": rnd.uniform(0.7, 1.3, n)}
        self.key = seed

    def draw(self, frame, x, y, tw, u, op=1.0):
        if self.p is None or tw > self.lasts or tw < 0 or op <= 0.01:
            return
        H, W = frame.shape[:2]
        c, g = self.p, 900
        for i in range(len(c["vx"])):
            px = x + c["vx"][i] * u * tw
            py = y + (c["vy"][i] * tw + 0.5 * g * tw * tw) * u
            if py > H or px < 0 or px > W:
                continue
            a = c["w"][i] * tw
            w, h = 5 * u * c["s"][i], 9 * u * c["s"][i]
            ca, sa = math.cos(a), math.sin(a)
            pts = np.array([[px + dx * ca - dy * sa, py + dx * sa + dy * ca] for dx, dy in
                            ((-w, -h), (w, -h), (w, h), (-w, h))], np.int32)
            cv2.fillPoly(frame, [pts], self.colours[int(c["c"][i])], cv2.LINE_AA)

"""Composes the placeholder pre-show music (assets/preshow-loop.wav).

An original, upbeat loop made from scratch with simple sound synthesis, so it is free to use.
For a real show, put your own (licensed) track in the music folder and set it in config.yaml.
Run:  .venv/bin/python tools/make_preshow_music.py
"""
from pathlib import Path

import numpy as np
import soundfile

OUT = Path(__file__).resolve().parent.parent / "assets" / "preshow-loop.wav"
SR = 44100
BPM = 124
BEAT = 60 / BPM
BARS = 8
LENGTH = int(SR * BEAT * 4 * BARS)
rng = np.random.default_rng(7)


def env(n, attack=0.005, release=0.2):
    t = np.arange(n) / SR
    return np.minimum(1, t / attack) * np.exp(-t / release)


def place(track, start_s, sound, gain=1.0):
    i = int(start_s * SR) % LENGTH
    end = min(LENGTH, i + len(sound))
    track[i:end] += sound[:end - i] * gain
    rest = len(sound) - (end - i)
    if rest > 0:                      # wrap around, so the loop is seamless
        track[:rest] += sound[end - i:] * gain


def kick():
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    freq = 50 + 110 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR) * env(n, 0.001, 0.12)


def clap():
    n = int(0.25 * SR)
    noise = rng.normal(0, 1, n)
    noise = np.convolve(noise, np.ones(4) / 4, mode="same") - np.convolve(noise, np.ones(40) / 40, mode="same")
    return noise * env(n, 0.002, 0.07) * 0.6


def hat(open_=False):
    n = int((0.18 if open_ else 0.05) * SR)
    noise = rng.normal(0, 1, n)
    noise = noise - np.convolve(noise, np.ones(8) / 8, mode="same")
    return noise * env(n, 0.001, 0.06 if open_ else 0.015) * 0.35


def saw(freq, n, detune=0.004):
    t = np.arange(n) / SR
    wave = sum(2 * ((t * freq * (1 + d)) % 1) - 1 for d in (-detune, 0, detune)) / 3
    return wave


def lowpass(x, amount):
    y = np.zeros_like(x)
    acc = 0.0
    for i, v in enumerate(x):            # simple one-pole filter: warm, rounded chords
        acc += amount * (v - acc)
        y[i] = acc
    return y


def note(name):
    names = {"A": 9, "B": 11, "C": 0, "D": 2, "E": 4, "F": 5, "G": 7}
    letter, octave = name[0], int(name[-1])
    return 440 * 2 ** ((names[letter] + 12 * (octave + 1) - 69) / 12)


CHORDS = [("A2", ["A3", "C4", "E4"]), ("F2", ["F3", "A3", "C4"]),
          ("C3", ["G3", "C4", "E4"]), ("G2", ["G3", "B3", "D4"])]


def main():
    drums, bass, keys = (np.zeros(LENGTH) for _ in range(3))
    k, c, h, ho = kick(), clap(), hat(), hat(True)
    for bar in range(BARS):
        root, chord = CHORDS[bar % 4]
        bar_start = bar * 4 * BEAT
        for beat in range(4):
            t = bar_start + beat * BEAT
            place(drums, t, k)
            if beat in (1, 3):
                place(drums, t, c)
            place(drums, t + BEAT / 2, ho if beat == 3 and bar % 2 else h)
            place(drums, t + BEAT / 4, h, 0.6)
            place(drums, t + 3 * BEAT / 4, h, 0.6)
            # off-beat bass: the "pumping" dance feel
            n = int(BEAT / 2 * SR)
            b = lowpass(saw(note(root), n, 0.0), 0.08) * env(n, 0.005, 0.18)
            place(bass, t + BEAT / 2, b, 0.9)
        # chord stabs on a lively rhythm
        for step in (0, 1.5, 3):
            n = int(0.35 * SR)
            stab = sum(saw(note(p), n) for p in chord) / 3
            place(keys, bar_start + step * BEAT, lowpass(stab, 0.12) * env(n, 0.004, 0.16), 0.55)
    # sidechain: chords and bass duck a little on every kick, for energy
    t = (np.arange(LENGTH) / SR) % BEAT
    duck = 0.45 + 0.55 * np.minimum(1, t / (BEAT * 0.6))
    mix = drums * 0.9 + (bass + keys) * duck
    mix /= np.max(np.abs(mix)) * 1.12
    stereo = np.stack([mix, np.roll(mix, 9)], axis=1)       # a touch of width
    OUT.parent.mkdir(exist_ok=True)
    soundfile.write(OUT, stereo.astype(np.float32), SR, subtype="PCM_16")
    print(f"Saved {OUT} ({LENGTH / SR:.1f} s, loops seamlessly)")


if __name__ == "__main__":
    main()

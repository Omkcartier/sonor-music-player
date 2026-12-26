"""Nyx Music Player inspired fluid layered sine-wave visualizer (GTK 4 Gsk).

Renders 3 overlapping translucent, horizontally-drifting silk waves driven by
real-time GStreamer FFT bass / mid / treble energy with smooth bell-curve edge
tapering and a delicate mirrored reflection — strictly in black & navy blue.
"""

from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk


def _rgba(r: float, g: float, b: float, a: float = 1.0) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.red = max(0.0, min(1.0, r))
    c.green = max(0.0, min(1.0, g))
    c.blue = max(0.0, min(1.0, b))
    c.alpha = max(0.0, min(1.0, a))
    return c


def _build_ribbon_paths(
    points: List[Tuple[float, float]],
    base_y: float,
    width: float,
) -> Tuple[Gsk.Path, Gsk.Path]:
    """Return (filled_ribbon_path, ridge_stroke_path) smoothed with cubic Beziers."""
    crest = Gsk.PathBuilder.new()
    fill = Gsk.PathBuilder.new()

    x0, y0 = points[0]
    crest.move_to(x0, y0)
    fill.move_to(0.0, base_y)
    fill.line_to(x0, y0)

    for i in range(len(points) - 1):
        px, py = points[i]
        nx, ny = points[i + 1]
        cx = (px + nx) * 0.5
        crest.cubic_to(cx, py, cx, ny, nx, ny)
        fill.cubic_to(cx, py, cx, ny, nx, ny)

    fill.line_to(width, base_y)
    fill.close()
    return fill.to_path(), crest.to_path()


def _fill_gradient(
    snapshot: Gtk.Snapshot,
    path: Gsk.Path,
    width: float,
    y_start: float,
    y_end: float,
    c_start: Gdk.RGBA,
    c_end: Gdk.RGBA,
) -> None:
    if abs(y_end - y_start) < 0.5:
        return
    rect = Graphene.Rect().init(0.0, min(y_start, y_end), width, abs(y_end - y_start))
    s0 = Gsk.ColorStop()
    s0.offset = 0.0
    s0.color = c_start
    s1 = Gsk.ColorStop()
    s1.offset = 1.0
    s1.color = c_end
    snapshot.push_fill(path, Gsk.FillRule.WINDING)
    snapshot.append_linear_gradient(
        rect,
        Graphene.Point().init(0.0, y_start),
        Graphene.Point().init(0.0, y_end),
        [s0, s1],
    )
    snapshot.pop()


class MusicWave(Gtk.Widget):
    """Nyx-style 3-layer overlapping fluid silk wave in obsidian black & navy blue."""

    __gtype_name__ = "SonorMusicWave"

    def __init__(self, bars: int = 32, mode: str = "full") -> None:
        super().__init__()
        self._mode = mode  # "full" or "mini"
        self._playing = False
        self._synthetic = False

        # Smoothed 3-band audio energies (bass, mid, treble) + overall energy
        self._bass = 0.0
        self._mid = 0.0
        self._treble = 0.0
        self._energy = 0.0

        self._t_bass = 0.0
        self._t_mid = 0.0
        self._t_treble = 0.0
        self._t_energy = 0.0

        self._phase = 0.0
        self._tick_id = 0
        self._last_frame_us = 0

        if mode == "mini":
            self.set_size_request(max(54, bars * 5), 22)
        else:
            self.set_size_request(220, 74)
            self.set_hexpand(True)

        self.connect("map", lambda *_: self._ensure_timer() if self._playing else None)
        self.connect("unmap", lambda *_: self._stop_timer())
        self.connect("unrealize", lambda *_: self._stop_timer())

    def set_playing(self, playing: bool, synthetic: bool = False) -> None:
        self._playing = playing
        self._synthetic = synthetic
        if not playing:
            self._t_bass = 0.0
            self._t_mid = 0.0
            self._t_treble = 0.0
            self._t_energy = 0.0
        self._ensure_timer()

    def feed_spectrum(self, bands: Sequence[float], energy: float = 0.0) -> None:
        if not bands:
            return
        self._synthetic = False
        n = len(bands)
        b_end = max(1, n // 5)
        m_end = max(b_end + 1, (n * 3) // 5)
        self._t_bass = min(1.0, (sum(bands[:b_end]) / b_end) * 1.15)
        self._t_mid = min(1.0, (sum(bands[b_end:m_end]) / max(1, m_end - b_end)) * 1.25)
        self._t_treble = min(1.0, (sum(bands[m_end:]) / max(1, n - m_end)) * 1.45)
        self._t_energy = min(1.0, energy * 1.18)
        self._ensure_timer()

    def _ensure_timer(self) -> None:
        if self._tick_id == 0 and self.get_mapped():
            self._last_frame_us = 0
            self._tick_id = self.add_tick_callback(self._on_frame_tick)

    def _stop_timer(self) -> None:
        if self._tick_id:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = 0
            self._last_frame_us = 0

    def _on_frame_tick(self, _widget: Gtk.Widget, frame_clock) -> bool:
        now_us = frame_clock.get_frame_time()
        if self._last_frame_us == 0:
            dt = 1.0 / 60.0
        else:
            dt = max(0.004, min(0.05, (now_us - self._last_frame_us) / 1_000_000.0))
        self._last_frame_us = now_us

        if self._playing and self._synthetic:
            self._t_bass = 0.42 + 0.22 * math.sin(self._phase * 0.9)
            self._t_mid = 0.36 + 0.18 * math.sin(self._phase * 1.2 + 1.4)
            self._t_treble = 0.28 + 0.16 * math.sin(self._phase * 1.5 + 2.6)
            self._t_energy = 0.38

        # Frame-rate independent velvety exponential damping (identical feel at 60/120/144Hz)
        def smooth(cur: float, tgt: float) -> float:
            rate = 6.2 if tgt > cur else 2.6
            alpha = 1.0 - math.exp(-rate * dt)
            val = cur + (tgt - cur) * alpha
            return 0.0 if val < 0.003 else val

        self._bass = smooth(self._bass, self._t_bass)
        self._mid = smooth(self._mid, self._t_mid)
        self._treble = smooth(self._treble, self._t_treble)
        self._energy = smooth(self._energy, self._t_energy)

        # Frame-rate independent smooth horizontal drift
        drift_per_sec = (1.95 + 2.25 * self._energy) if self._playing else 0.75
        self._phase += drift_per_sec * dt

        self.queue_draw()

        if not self._playing and self._energy < 0.005 and self._bass < 0.005:
            self._bass = self._mid = self._treble = self._energy = 0.0
            self._tick_id = 0
            self._last_frame_us = 0
            return False
        return True

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        width = float(self.get_width())
        height = float(self.get_height())
        if width <= 6.0 or height <= 4.0:
            return
        if self._mode == "mini":
            self._draw_nyx(snapshot, width, height, mini=True)
        else:
            self._draw_nyx(snapshot, width, height, mini=False)

    def _wave_points(
        self,
        width: float,
        base_y: float,
        max_amp: float,
        freq: float,
        phase_mult: float,
        phase_offset: float,
        band_amp: float,
        symmetric_abs: bool = True,
        invert: bool = False,
        samples: int = 28,
    ) -> List[Tuple[float, float]]:
        pts: List[Tuple[float, float]] = []
        sign = 1.0 if invert else -1.0
        for i in range(samples):
            u = i / float(samples - 1)  # 0.0 .. 1.0
            x = u * width
            # Signature Nyx Hanning bell-curve envelope (edges taper silky flat to 0)
            env = math.sin(u * math.pi) ** 1.65
            s = math.sin(u * math.pi * 2.0 * freq - self._phase * phase_mult + phase_offset)
            # Blend soft positive swell with gentle wave ripple
            ripple = (0.48 + 0.52 * s) if symmetric_abs else s
            idle = 0.06 if self._playing else 0.022
            height_ratio = max(idle, band_amp * (0.42 + 0.58 * ripple)) * env
            pts.append((x, base_y + sign * min(1.0, height_ratio) * max_amp))
        return pts

    def _draw_nyx(self, snapshot: Gtk.Snapshot, width: float, height: float, mini: bool) -> None:
        e = self._energy
        base_y = (height * 0.72) if not mini else (height * 0.80)
        max_amp = (base_y - 6.0) if not mini else (height * 0.68)
        samples = 28 if not mini else 16

        # Layer specs: (freq, phase_mult, phase_offset, band_amp, top_rgba, bot_rgba, stroke_rgba, stroke_w)
        layers = [
            # Back deep wave — Bass
            (
                1.35, 0.72, 0.0,
                self._bass * 0.96 + e * 0.18,
                _rgba(0.08, 0.24, 0.62, 0.42 + 0.24 * e),
                _rgba(0.01, 0.03, 0.10, 0.04),
                _rgba(0.22, 0.48, 0.95, 0.28 + 0.20 * self._bass),
                1.1 if mini else 1.4,
            ),
            # Mid silk wave — Mids
            (
                1.85, -1.05, 1.9,
                self._mid * 0.92 + e * 0.22,
                _rgba(0.16, 0.40, 0.90, 0.48 + 0.26 * e),
                _rgba(0.02, 0.06, 0.18, 0.06),
                _rgba(0.36, 0.62, 1.0, 0.36 + 0.28 * self._mid),
                1.1 if mini else 1.5,
            ),
            # Front radiant crest wave — Treble + Energy
            (
                2.40, 1.38, 3.7,
                self._treble * 0.78 + self._mid * 0.26 + e * 0.20,
                _rgba(0.30 + 0.24 * e, 0.56 + 0.22 * e, 1.0, 0.52 + 0.30 * e),
                _rgba(0.04, 0.12, 0.34, 0.10),
                _rgba(0.62 + 0.24 * e, 0.80 + 0.16 * e, 1.0, 0.70 + 0.28 * e),
                1.25 if mini else 1.75,
            ),
        ]

        # Draw back -> mid -> front overlapping Nyx ribbons
        for freq, pmult, poff, amp, c_top, c_bot, c_stroke, sw in layers:
            pts = self._wave_points(width, base_y, max_amp, freq, pmult, poff, amp, samples=samples)
            fill_p, crest_p = _build_ribbon_paths(pts, base_y, width)
            _fill_gradient(snapshot, fill_p, width, base_y - max_amp, base_y, c_top, c_bot)

            # Subtle outer halo glow along crest
            glow = Gsk.Stroke.new(sw + (2.0 if mini else 3.4))
            glow.set_line_cap(Gsk.LineCap.ROUND)
            glow.set_line_join(Gsk.LineJoin.ROUND)
            snapshot.append_stroke(crest_p, glow, _rgba(c_stroke.red, c_stroke.green, c_stroke.blue, c_stroke.alpha * 0.26))

            # Crisp silk crest stroke
            cr = Gsk.Stroke.new(sw)
            cr.set_line_cap(Gsk.LineCap.ROUND)
            cr.set_line_join(Gsk.LineJoin.ROUND)
            snapshot.append_stroke(crest_p, cr, c_stroke)

        # Full panel: serene mirrored glass reflection fading into obsidian black
        if not mini:
            refl_max = max(4.0, (height - base_y) - 2.0)
            for idx, (freq, pmult, poff, amp, _ct, _cb, _cs, _sw) in enumerate(layers[:2]):
                r_pts = self._wave_points(
                    width, base_y, refl_max, freq, pmult, poff, amp * 0.82, invert=True, samples=samples
                )
                r_fill, _r_crest = _build_ribbon_paths(r_pts, base_y, width)
                alpha_base = (0.16 if idx == 0 else 0.24) + 0.14 * e
                _fill_gradient(
                    snapshot,
                    r_fill,
                    width,
                    base_y,
                    height,
                    _rgba(0.18, 0.44, 0.94, alpha_base),
                    _rgba(0.01, 0.03, 0.10, 0.0),
                )

            # Delicate center horizon line
            snapshot.append_color(
                _rgba(0.32, 0.60, 1.0, 0.22 + 0.24 * e),
                Graphene.Rect().init(0.0, base_y - 0.5, width, 1.0),
            )

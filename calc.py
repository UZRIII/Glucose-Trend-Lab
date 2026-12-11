import ctypes
import io
import math
import tempfile
import time
import wave
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
import customtkinter as ctk
import numpy as np
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False


FONT_UI = "Segoe UI"
FONT_MONO = "Consolas"


def _ev(seq: str) -> str:
    """Builds Tkinter event sequences safely without literal angle-bracket tags."""
    return f"\x3c{seq}\x3e"


# =============================================================================
# 1. Mathematical Model & Click-Free Ultra-Loud Heartbeat (S1-S2) Audio Engine
# =============================================================================
def glucose_model(x: float) -> float:
    return 3.0 * (x ** 2) - 18.0 * x + 150.0


def glucose_rate(x: float) -> float:
    return 6.0 * x - 18.0


def _synthesize_lub_dub_wav(rate_mag: float) -> bytes:
    """
    Synthesizes a loud, deep cardiac S1-S2 ('Lub-Dub') pulse with a full
    natural decay tail so the end of every beat settles cleanly to zero with zero 'tick'.
    """
    sample_rate = 44100
    prog = min(1.0, max(0.0, rate_mag / 18.0))
    bpm = 54.0 + prog * 75.6

    s1_s2_gap = max(0.16, min(0.24, 0.25 - 0.0007 * bpm))
    duration = 0.65
    n_samples = int(sample_rate * duration)
    t = np.linspace(0.0, duration, n_samples, endpoint=False)

    # S1 ("LUB" - heavy low-frequency muscular thump)
    env1 = (1.0 - np.exp(-t * 240.0)) * np.exp(-t * 14.0)
    f1_phase = 2.0 * np.pi * (46.0 * t + 14.0 * (1.0 - np.exp(-t * 12.0)) / 12.0)
    lub = env1 * (
        1.90 * np.sin(f1_phase)
        + 0.85 * np.sin(2.0 * np.pi * 76.0 * t + 0.35) * np.exp(-t * 19.0)
        + 0.35 * np.sin(2.0 * np.pi * 115.0 * t) * np.exp(-t * 28.0)
    )

    # S2 ("DUB" - strong second valve pulse)
    t2 = np.maximum(0.0, t - s1_s2_gap)
    m2 = (t >= s1_s2_gap).astype(np.float64)
    env2 = m2 * (1.0 - np.exp(-t2 * 250.0)) * np.exp(-t2 * 17.0)
    f2_phase = 2.0 * np.pi * (58.0 * t2 + 16.0 * (1.0 - np.exp(-t2 * 15.0)) / 15.0)
    dub = env2 * (
        1.55 * np.sin(f2_phase)
        + 0.65 * np.sin(2.0 * np.pi * 94.0 * t2 + 0.65) * np.exp(-t2 * 24.0)
        + 0.22 * np.sin(2.0 * np.pi * 138.0 * t2) * np.exp(-t2 * 34.0)
    )

    sig = np.tanh((lub + 0.92 * dub) * 2.4) * (0.97 + 0.03 * prog)

    # Smooth attack at start and long zero-settling ramp at end so there is never a 'tick'
    attack_n = int(sample_rate * 0.006)
    if attack_n > 0:
        sig[:attack_n] *= 0.5 * (1.0 - np.cos(np.pi * np.linspace(0.0, 1.0, attack_n)))

    tail_n = int(sample_rate * 0.14)
    if tail_n > 0:
        tail_ramp = 0.5 * (1.0 + np.cos(np.pi * np.linspace(0.0, 1.0, tail_n)))
        sig[-tail_n:] *= tail_ramp
        sig[-1] = 0.0

    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _init_wav_files() -> dict[int, str]:
    paths: dict[int, str] = {}
    if not HAS_WINSOUND:
        return paths
    try:
        ctypes.windll.winmm.waveOutSetVolume(0, 0xFFFFFFFF)
    except Exception:
        pass
    tmp_dir = Path(tempfile.gettempdir()) / "biomedical_ai_heart_audio_v11"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for lvl in range(19):
        fpath = tmp_dir / f"lub_dub_{lvl:02d}.wav"
        fpath.write_bytes(_synthesize_lub_dub_wav(float(lvl)))
        paths[lvl] = str(fpath)
    return paths


_WAV_FILES = _init_wav_files()


# =============================================================================
# 2. Custom Application Icon Generator
# =============================================================================
def create_biomedical_icon(size: int = 128):
    if not HAS_PIL:
        return None
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(s * 0.05)
    rad = int(s * 0.22)
    draw.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=rad,
        fill=(18, 18, 20, 255),
        outline=(153, 27, 27, 255),
        width=max(4, s // 30),
    )

    grid_col = (44, 44, 50, 210)
    for frac in (0.32, 0.50, 0.68):
        pos = int(s * frac)
        draw.line([(int(s * 0.16), pos), (int(s * 0.84), pos)], fill=grid_col, width=2)
        draw.line([(pos, int(s * 0.16)), (pos, int(s * 0.84))], fill=grid_col, width=2)

    hx, hy = s * 0.44, s * 0.41
    hs = s * 0.21
    heart_pts = []
    for deg in range(0, 360, 6):
        t = math.radians(deg)
        px = 16.0 * (math.sin(t) ** 3)
        py = -(13.0 * math.cos(t) - 5.0 * math.cos(2 * t) - 2.0 * math.cos(3 * t) - math.cos(4 * t))
        heart_pts.append((hx + (px / 16.0) * hs, hy + (py / 16.0) * hs))
    draw.polygon(heart_pts, fill=(127, 29, 29, 245), outline=(248, 113, 113, 255))

    curve_pts = []
    for i in range(41):
        u = i / 40.0
        xm = u * 6.0
        ym = glucose_model(xm)
        norm_y = (ym - 123.0) / 27.0
        cx = s * (0.17 + 0.66 * u)
        cy = s * (0.79 - 0.24 * norm_y)
        curve_pts.append((cx, cy))
    draw.line(curve_pts, fill=(220, 38, 38, 255), width=max(5, s // 26), joint="curve")

    vx, vy = curve_pts[20]
    vr = max(7, s // 18)
    draw.ellipse([vx - vr, vy - vr, vx + vr, vy + vr], fill=(251, 191, 36, 255), outline=(18, 18, 20, 255), width=3)

    ecg_pts = [
        (s * 0.56, s * 0.33),
        (s * 0.63, s * 0.33),
        (s * 0.67, s * 0.20),
        (s * 0.72, s * 0.45),
        (s * 0.76, s * 0.33),
        (s * 0.84, s * 0.33),
    ]
    draw.line(ecg_pts, fill=(74, 222, 128, 255), width=max(4, s // 30), joint="curve")

    return img.resize((size, size), Image.Resampling.LANCZOS)


# =============================================================================
# 3. Fast Pre-Baked 3D Anatomical Heart
# =============================================================================
class FastAnatomicalHeart:
    NUM_FRAMES = 24

    def __init__(self, canvas: tk.Canvas, width: int = 276, height: int = 160):
        self.cv = canvas
        self.w = width
        self.h = height
        self._frames = []

        if HAS_PIL:
            self._bake_frames()
            self._img_id = self.cv.create_image(0, 0, anchor="nw", image=self._frames[0])
        else:
            self._img_id = None
            self._fallback_oval = self.cv.create_oval(78, 22, 198, 142, fill="#7f1d1d", outline="#b91c1c", width=2)

    def _bake_frames(self):
        height, width = self.h, self.w
        y, x = np.mgrid[0:height, 0:width].astype(np.float32)
        nx = (x - width * 0.45) / (height * 0.46)
        ny = (y - height * 0.54) / (height * 0.46)

        ang = math.radians(-24.0)
        ca, sa = math.cos(ang), math.sin(ang)
        ux = nx * ca - ny * sa
        uy = nx * sa + ny * ca

        t_y = np.clip((uy + 0.46) / 1.32, 0.0, 1.0)
        shoulder = np.sin(np.pi * (0.24 + 0.68 * ((1.0 - t_y) ** 0.85)))
        taper_apex = (1.0 - 0.58 * (t_y ** 2.2))
        half_w = 0.72 * (np.maximum(0.0, shoulder) ** 0.55) * taper_apex
        center_x = -0.04 * (1.0 - t_y) + 0.14 * (t_y ** 1.7)
        top_dome = -0.45 + 0.05 * ux

        dx_norm = (ux - center_x) / np.maximum(0.06, half_w)
        dy_top = np.maximum(0.0, top_dome - uy) / 0.16
        dy_bot = np.maximum(0.0, uy - 0.82) / 0.11
        r_heart = np.sqrt(dx_norm ** 2 + dy_top ** 2 + dy_bot ** 2)
        heart_body_mask = r_heart < 1.0

        def make_tube(points, r_start, r_end):
            tube_z = np.zeros_like(ux)
            tube_mask = np.zeros_like(heart_body_mask)
            n_segs = len(points) - 1
            for k in range(n_segs):
                x0, y0 = points[k]
                x1, y1 = points[k + 1]
                vx, vy = x1 - x0, y1 - y0
                seg_len = math.hypot(vx, vy) + 1e-6
                t_seg = np.clip(((ux - x0) * vx + (uy - y0) * vy) / (seg_len ** 2), 0.0, 1.0)
                px = x0 + t_seg * vx
                py = y0 + t_seg * vy
                dist = np.sqrt((ux - px) ** 2 + (uy - py) ** 2)
                frac = (k + t_seg) / max(1, n_segs)
                rad = r_start * (1.0 - frac) + r_end * frac
                inside = dist < rad
                cz = np.sqrt(np.maximum(0.0, 1.0 - np.minimum(1.0, dist / rad) ** 2))
                tube_z = np.where(inside, np.maximum(tube_z, cz), tube_z)
                tube_mask |= inside
            return tube_mask, tube_z

        aorta_mask, z_aorta = make_tube(
            [(-0.02, -0.32), (0.00, -0.55), (0.10, -0.74), (0.28, -0.82), (0.48, -0.75), (0.60, -0.60)],
            0.145, 0.122,
        )
        br1_mask, z_br1 = make_tube([(0.06, -0.70), (0.08, -0.90), (0.12, -1.02)], 0.044, 0.036)
        br2_mask, z_br2 = make_tube([(0.20, -0.78), (0.26, -0.96), (0.32, -1.05)], 0.040, 0.033)
        br3_mask, z_br3 = make_tube([(0.34, -0.80), (0.44, -0.94), (0.52, -1.02)], 0.038, 0.031)
        pulm_mask, z_pulm = make_tube(
            [(0.09, -0.28), (0.16, -0.49), (0.30, -0.61), (0.56, -0.56)],
            0.112, 0.078,
        )

        svc_mask, z_svc = make_tube([(-0.24, -0.32), (-0.25, -0.58), (-0.22, -0.88)], 0.095, 0.086)
        pv1_mask, z_pv1 = make_tube([(0.36, -0.30), (0.56, -0.35), (0.74, -0.33)], 0.060, 0.050)
        pv2_mask, z_pv2 = make_tube([(0.40, -0.16), (0.60, -0.19), (0.76, -0.15)], 0.056, 0.046)

        artery_mask = aorta_mask | br1_mask | br2_mask | br3_mask | pulm_mask
        vein_mask = svc_mask | pv1_mask | pv2_mask
        total_mask = heart_body_mask | artery_mask | vein_mask

        alpha_img = Image.fromarray((total_mask.astype(np.float32) * 255.0).astype(np.uint8))
        alpha_img = alpha_img.filter(ImageFilter.GaussianBlur(radius=1.15))
        alpha_f = np.asarray(alpha_img, dtype=np.float32) / 255.0

        coronary_arteries = [
            ([(0.02, -0.25), (0.00, -0.04), (0.04, 0.16), (0.09, 0.38), (0.14, 0.60), (0.17, 0.73)], 0.022, 0.00),
            ([(0.00, -0.02), (0.16, 0.07), (0.32, 0.21), (0.44, 0.35)], 0.015, 0.18),
            ([(0.16, 0.07), (0.24, -0.03), (0.36, -0.07)], 0.011, 0.28),
            ([(0.04, 0.17), (0.20, 0.28), (0.33, 0.43), (0.41, 0.53)], 0.013, 0.36),
            ([(0.09, 0.38), (0.21, 0.50), (0.28, 0.63)], 0.011, 0.52),
            ([(0.04, -0.25), (0.22, -0.19), (0.39, -0.10), (0.49, 0.04)], 0.016, 0.10),
            ([(-0.07, -0.25), (-0.25, -0.17), (-0.37, 0.02), (-0.35, 0.24), (-0.22, 0.47)], 0.017, 0.06),
            ([(-0.36, 0.08), (-0.21, 0.21), (-0.11, 0.36)], 0.012, 0.30),
        ]

        coronary_veins = [
            ([(-0.18, -0.22), (-0.12, -0.02), (-0.06, 0.20), (-0.02, 0.45), (0.02, 0.66)], 0.018, 0.14),
            ([(-0.12, -0.02), (-0.26, 0.09), (-0.33, 0.28)], 0.012, 0.32),
            ([(-0.06, 0.20), (-0.18, 0.34), (-0.25, 0.52)], 0.011, 0.46),
            ([(0.12, -0.18), (0.26, -0.08), (0.38, 0.08), (0.46, 0.24)], 0.013, 0.24),
        ]

        art_cor_int = np.zeros((height, width), dtype=np.float32)
        vein_cor_int = np.zeros((height, width), dtype=np.float32)
        flow_coord = np.zeros((height, width), dtype=np.float32)

        def trace_tree(paths, target_arr):
            nonlocal flow_coord
            for pts, base_r, phase_off in paths:
                cum_s = 0.0
                for k in range(len(pts) - 1):
                    x0, y0 = pts[k]
                    x1, y1 = pts[k + 1]
                    vx, vy = x1 - x0, y1 - y0
                    seg_len = math.hypot(vx, vy) + 1e-6
                    t_seg = np.clip(((ux - x0) * vx + (uy - y0) * vy) / (seg_len ** 2), 0.0, 1.0)
                    px = x0 + t_seg * vx
                    py = y0 + t_seg * vy
                    dist = np.sqrt((ux - px) ** 2 + (uy - py) ** 2)
                    taper = 1.0 - 0.35 * ((k + t_seg) / max(1, len(pts) - 1))
                    rad = base_r * taper
                    v_alpha = np.exp(-((dist / rad) ** 2) * 1.45)
                    s_here = phase_off + cum_s + t_seg * seg_len
                    upd = v_alpha > target_arr
                    flow_coord = np.where(upd, s_here, flow_coord)
                    np.maximum(target_arr, v_alpha, out=target_arr)
                    cum_s += seg_len

        trace_tree(coronary_arteries, art_cor_int)
        trace_tree(coronary_veins, vein_cor_int)
        art_cor_int = np.where(heart_body_mask, art_cor_int, 0.0)
        vein_cor_int = np.where(heart_body_mask, vein_cor_int, 0.0)
        any_cor = np.maximum(art_cor_int, vein_cor_int)

        z_body = np.sqrt(np.maximum(0.0, 1.0 - np.minimum(1.0, r_heart) ** 2))
        sulcus_x = -0.04 + 0.19 * t_y + 0.03 * np.sin(t_y * 4.2)
        sulcus_groove = 0.085 * np.exp(-((ux - sulcus_x) ** 2) / 0.005) * np.exp(-((uy - 0.12) ** 2) / 0.34)
        av_groove = 0.075 * np.exp(-((uy + 0.24 - 0.08 * ux) ** 2) / 0.004)
        z_body = np.maximum(0.0, z_body - sulcus_groove - av_groove + 0.036 * any_cor)

        z = np.zeros_like(z_body)
        z = np.where(vein_mask, np.maximum(z_svc * 0.66, np.maximum(z_pv1, z_pv2) * 0.64), z)
        z_arch_all = np.maximum(z_aorta * 0.78, np.maximum(z_br1, np.maximum(z_br2, z_br3)) * 0.68)
        z = np.where(aorta_mask | br1_mask | br2_mask | br3_mask, np.maximum(z, z_arch_all), z)
        z = np.where(heart_body_mask, np.maximum(z * 0.72, z_body), z)
        z = np.where(pulm_mask, np.maximum(z, z_pulm * 0.82), z)

        z_img = Image.fromarray(np.clip(z * 255.0, 0, 255).astype(np.uint8))
        z_img = z_img.filter(ImageFilter.GaussianBlur(radius=1.3))
        z = np.asarray(z_img, dtype=np.float32) / 255.0

        dz_dy, dz_dx = np.gradient(z, 0.016, 0.016)
        nx_s = -dz_dx
        ny_s = -dz_dy
        nz_s = np.ones_like(z)
        n_norm = np.sqrt(nx_s ** 2 + ny_s ** 2 + nz_s ** 2) + 1e-6
        nx_s /= n_norm
        ny_s /= n_norm
        nz_s /= n_norm

        lx, ly, lz = -0.45, -0.55, 0.70
        diff = np.clip(nx_s * lx + ny_s * ly + nz_s * lz, 0.0, 1.0)

        hx, hy, hz = -0.24, -0.30, 0.92
        h_len = math.sqrt(hx * hx + hy * hy + hz * hz)
        hx, hy, hz = hx / h_len, hy / h_len, hz / h_len
        ndoth = np.clip(nx_s * hx + ny_s * hy + nz_s * hz, 0.0, 1.0)
        spec_broad = np.power(ndoth, 14.0) * 0.30
        spec_sharp = np.power(ndoth, 56.0) * 0.85

        edge_shade = np.power(np.clip(z, 0.0, 1.0), 0.72)

        myo_r = 28.0 + 128.0 * diff * edge_shade
        myo_g = 3.0 + 13.0 * diff * edge_shade
        myo_b = 7.0 + 18.0 * diff * edge_shade

        art_r = 45.0 + 165.0 * diff * edge_shade
        art_g = 5.0 + 18.0 * diff * edge_shade
        art_b = 10.0 + 22.0 * diff * edge_shade

        vein_r = 16.0 + 44.0 * diff * edge_shade
        vein_g = 22.0 + 72.0 * diff * edge_shade
        vein_b = 58.0 + 155.0 * diff * edge_shade

        base_r = myo_r * (1.0 - 0.55 * art_cor_int - 0.55 * vein_cor_int) + art_r * (0.55 * art_cor_int) + vein_r * (0.55 * vein_cor_int)
        base_g = myo_g * (1.0 - 0.55 * art_cor_int - 0.55 * vein_cor_int) + art_g * (0.55 * art_cor_int) + vein_g * (0.55 * vein_cor_int)
        base_b = myo_b * (1.0 - 0.55 * art_cor_int - 0.55 * vein_cor_int) + art_b * (0.55 * art_cor_int) + vein_b * (0.55 * vein_cor_int)

        out_vein = vein_mask & ~heart_body_mask
        out_art = artery_mask & ~heart_body_mask
        base_r = np.where(out_vein, vein_r, np.where(out_art, art_r, base_r))
        base_g = np.where(out_vein, vein_g, np.where(out_art, art_g, base_g))
        base_b = np.where(out_vein, vein_b, np.where(out_art, art_b, base_b))

        base_r = base_r + 255.0 * (spec_broad + spec_sharp)
        base_g = base_g + 165.0 * spec_broad + 235.0 * spec_sharp
        base_b = base_b + 170.0 * spec_broad + 240.0 * spec_sharp

        bg_r = np.full_like(base_r, 18.0)
        bg_g = np.full_like(base_g, 18.0)
        bg_b = np.full_like(base_b, 20.0)

        inv_a = 1.0 - alpha_f
        comp_r0 = base_r * alpha_f + bg_r * inv_a
        comp_g0 = base_g * alpha_f + bg_g * inv_a
        comp_b0 = base_b * alpha_f + bg_b * inv_a

        art_cor_alpha = art_cor_int * alpha_f
        vein_cor_alpha = vein_cor_int * alpha_f

        dist_vent = np.sqrt(((ux - 0.06) / 0.50) ** 2 + ((uy - 0.16) / 0.46) ** 2)
        vent_falloff = np.exp(-(dist_vent ** 2) * 2.6) * (uy > -0.30)
        vent_alpha = vent_falloff * alpha_f
        dx_vent = (nx + 0.04) * vent_falloff
        dy_vent = (ny - 0.06) * vent_falloff

        gx, gy = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))

        for i in range(self.NUM_FRAMES):
            p = i / float(self.NUM_FRAMES)
            squeeze = (max(0.0, math.sin(math.pi * ((p - 0.10) / 0.42))) ** 1.5) if (0.10 <= p <= 0.52) else 0.0
            rebound = (-0.38 * (max(0.0, math.sin(math.pi * ((p - 0.46) / 0.40))) ** 1.5)) if (0.46 <= p <= 0.86) else 0.0
            amp = (squeeze + rebound) * 5.0

            wave_pos = (p * 1.35) % 1.35
            d1 = np.abs(((flow_coord - wave_pos + 0.675) % 1.35) - 0.675)
            pulse = np.exp(-((d1 / 0.15) ** 2))

            r = np.clip(comp_r0 + 195.0 * art_cor_alpha * pulse + 30.0 * vein_cor_alpha * pulse + 18.0 * squeeze * vent_alpha, 0, 255)
            g = np.clip(comp_g0 + 36.0 * art_cor_alpha * pulse + 95.0 * vein_cor_alpha * pulse, 0, 255)
            b = np.clip(comp_b0 + 40.0 * art_cor_alpha * pulse + 170.0 * vein_cor_alpha * pulse, 0, 255)
            frame = np.stack([r, g, b], axis=-1).astype(np.uint8)

            if abs(amp) > 0.02:
                src_x = np.clip(gx + dx_vent * amp, 0.0, width - 1.001)
                src_y = np.clip(gy + dy_vent * amp, 0.0, height - 1.001)
                x0 = np.floor(src_x).astype(np.int32)
                y0 = np.floor(src_y).astype(np.int32)
                x1 = np.minimum(x0 + 1, width - 1)
                y1 = np.minimum(y0 + 1, height - 1)
                wx = (src_x - x0)[:, :, None]
                wy = (src_y - y0)[:, :, None]
                top = frame[y0, x0] * (1.0 - wx) + frame[y0, x1] * wx
                bot = frame[y1, x0] * (1.0 - wx) + frame[y1, x1] * wx
                frame = (top * (1.0 - wy) + bot * wy).astype(np.uint8)

            self._frames.append(ImageTk.PhotoImage(Image.fromarray(frame, mode="RGB")))

    def render(self, cardiac_phase: float, _flow_time: float = 0.0, _rate_mag: float = 0.0):
        if not HAS_PIL:
            s = math.sin(math.pi * cardiac_phase) * 6.0
            self.cv.coords(self._fallback_oval, 78 + s, 22 + s, 198 - s, 142 - s)
            return
        idx = int(cardiac_phase * self.NUM_FRAMES) % self.NUM_FRAMES
        self.cv.itemconfig(self._img_id, image=self._frames[idx])


# =============================================================================
# 4. Main Application
# =============================================================================
class GlucoseTrendApp:
    TEAM_LEADER = (
        "Youssef Tamer Salama Elmetwaly Sarhan",
        "8261817",
        "CyberSecurity",
    )

    TEAM_MEMBERS = [
        ("Ahmed Mohamed Ghanam Mohamed Essa", "82611396", "Biomedical"),
        ("Adham Mohamed El-Hosseiny Hamed El-Saeed Shawarib", "8261821", "CyberSecurity"),
        ("Abd Elrahman Adel Mohamed Saleh Ahmed", "8261001", "Intelligence Systems"),
        ("Mohamed Ali Mohamed Ahmed Elseady", "8261831", "Data Science"),
        ("Mahmoud sameh rizk elsayed Alashry", "8261812", "Data Science"),
        ("Mariam ebrahim Ahmed Elbaily", "8261758", "Data Science"),
        ("Reem alsayed abdalnabi", "8251895", "Intelligence Systems"),
        ("Youssef Tarek Ahmd Abd Elrahman Ahmed", "8261514", "Cybersecurity"),
        ("Hana Hossam Eldin Abo elhassan Ibrahim Ali Farahat", "8261275", "Intelligence Systems"),
    ]

    def __init__(self):
        ctk.set_appearance_mode("dark")
        self.app = ctk.CTk(fg_color="#0b0b0d")
        self.app.title("Glucose & Heartbeat Trend Simulator")
        self.app.geometry("1420x740")
        self.app.minsize(1380, 720)

        self._setup_app_icon()

        self.x_val = 1.50
        self.gl_val = glucose_model(self.x_val)
        self.rate_val = glucose_rate(self.x_val)
        self.bpm_sim = 91.8
        self.heart_phase = 0.0
        self.flow_time = 0.0
        self.sound_enabled = True
        self._beat_played_this_cycle = False
        self._dragging_plot = False
        self._last_anim_ts = time.perf_counter()
        self._last_nearest_hr = None
        self._last_phase_key = None

        self._ecg_pts = [0.0] * 60

        self.entry_var = tk.StringVar(value="1.50")
        self.audio_var = ctk.BooleanVar(value=True)
        self.tangent_var = ctk.BooleanVar(value=True)
        self.right_panel_var = ctk.BooleanVar(value=True)

        self._build_left_sidebar()
        self._build_right_sidebar()
        self._build_center_workspace()
        self._build_derivation_modal()
        self._build_info_modal()

        self._bind_shortcuts()
        self.update_analysis(force=True)
        self.animate_heart()
        self.app.protocol("WM_DELETE_WINDOW", self.on_close)

    def _setup_app_icon(self):
        self.sidebar_ctk_icon = None
        if not HAS_PIL:
            return
        try:
            pil_icon = create_biomedical_icon(128)
            if pil_icon is None:
                return
            icon_dir = Path(tempfile.gettempdir())
            png_path = icon_dir / "biomedical_ai_icon.png"
            ico_path = icon_dir / "biomedical_ai_icon.ico"
            pil_icon.save(png_path, format="PNG")
            pil_icon.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])

            self.win_icon = ImageTk.PhotoImage(pil_icon)
            self.app.iconphoto(True, self.win_icon)
            try:
                self.app.wm_iconbitmap(str(ico_path))
            except Exception:
                pass
            self.sidebar_ctk_icon = ctk.CTkImage(light_image=pil_icon, dark_image=pil_icon, size=(38, 38))
        except Exception:
            pass

    def _header_bar(self, parent, title: str, badge_txt: str, fg="#1c1c20", px=8, py=(5, 0)):
        bar = ctk.CTkFrame(parent, fg_color=fg, corner_radius=8)
        bar.pack(fill="x", padx=px, pady=py)
        ctk.CTkLabel(
            bar, text=title, font=(FONT_UI, 10, "bold"), text_color="#b4b4bc"
        ).pack(side="left", padx=8, pady=3)
        badge = ctk.CTkLabel(
            bar,
            text=badge_txt,
            font=(FONT_MONO, 9.5, "bold"),
            text_color="#e4e4e7",
            fg_color="#242429",
            corner_radius=6,
            padx=7,
            pady=2,
        )
        badge.pack(side="right", padx=6, pady=3)
        return badge

    def _side_btn(self, parent, text: str, cmd, fg="#202024", hov="#3a1619", bd=0, bold=False, height=34, font_size=12):
        return ctk.CTkButton(
            parent,
            text=text,
            command=cmd,
            height=height,
            corner_radius=9,
            fg_color=fg,
            hover_color=hov,
            border_width=bd,
            border_color="#323238",
            text_color="#f4f4f5",
            font=(FONT_UI, font_size, "bold" if bold else "bold"),
        )

    # -------------------------------------------------------------------------
    # [1] Left Sidebar
    # -------------------------------------------------------------------------
    def _build_left_sidebar(self):
        self.sidebar = ctk.CTkFrame(
            self.app,
            width=268,
            fg_color="#141417",
            corner_radius=14,
            border_width=1,
            border_color="#26262b",
        )
        self.sidebar.pack(side="left", fill="y", padx=(10, 4), pady=10)
        self.sidebar.pack_propagate(False)

        if self.sidebar_ctk_icon is not None:
            ctk.CTkLabel(self.sidebar, image=self.sidebar_ctk_icon, text="").pack(pady=(9, 2))

        ctk.CTkLabel(
            self.sidebar,
            text="Glucose Trend Lab",
            font=(FONT_UI, 15, "bold"),
            text_color="#fafafa",
        ).pack(pady=(0, 1))

        ctk.CTkLabel(
            self.sidebar,
            text="y(x) = 3x² − 18x + 150",
            font=(FONT_MONO, 11, "bold"),
            text_color="#8a8a93",
        ).pack(pady=(0, 6))

        time_box = ctk.CTkFrame(
            self.sidebar, fg_color="#121214", corner_radius=10, border_width=1, border_color="#26262b"
        )
        time_box.pack(fill="x", padx=14, pady=(0, 6))

        top_t = ctk.CTkFrame(time_box, fg_color="transparent")
        top_t.pack(fill="x", padx=10, pady=(6, 3))

        ctk.CTkLabel(
            top_t, text="MEAL TIMELINE (0–6h)", font=(FONT_UI, 9.5, "bold"), text_color="#b4b4bc"
        ).pack(side="left")

        ctk.CTkButton(
            top_t,
            text="Go",
            width=38,
            height=24,
            corner_radius=6,
            fg_color="#991b1b",
            hover_color="#7f1d1d",
            font=(FONT_UI, 11, "bold"),
            command=self.on_manual_entry,
        ).pack(side="right")

        self.x_entry = ctk.CTkEntry(
            top_t,
            textvariable=self.entry_var,
            width=52,
            height=24,
            corner_radius=6,
            fg_color="#1c1c20",
            border_color="#323238",
            text_color="#fafafa",
            font=(FONT_MONO, 11, "bold"),
            justify="center",
        )
        self.x_entry.pack(side="right", padx=(0, 4))
        self.x_entry.bind(_ev("Return"), lambda e: self.on_manual_entry())

        self.slider = ctk.CTkSlider(
            time_box,
            from_=0.0,
            to=6.0,
            number_of_steps=120,
            height=16,
            progress_color="#991b1b",
            button_color="#fafafa",
            button_hover_color="#f87171",
            command=self.on_slider_move,
        )
        self.slider.set(self.x_val)
        self.slider.pack(fill="x", padx=10, pady=(3, 2))

        scale_lbls = ctk.CTkFrame(time_box, fg_color="transparent")
        scale_lbls.pack(fill="x", padx=10, pady=(0, 6))
        ctk.CTkLabel(scale_lbls, text="0h", font=(FONT_MONO, 10, "bold"), text_color="#8a8a93").pack(side="left")
        ctk.CTkLabel(scale_lbls, text="3h (Min)", font=(FONT_MONO, 10, "bold"), text_color="#fbbf24").pack(side="left", expand=True)
        ctk.CTkLabel(scale_lbls, text="6h", font=(FONT_MONO, 10, "bold"), text_color="#8a8a93").pack(side="right")

        ctk.CTkLabel(
            self.sidebar, text="POST-MEAL TIMES", font=(FONT_UI, 10, "bold"), text_color="#8a8a93"
        ).pack(anchor="w", padx=16, pady=(2, 3))

        presets = [
            ("0.0h  •  Start Peak", 0.0),
            ("1.5h  •  Dropping", 1.5),
            ("3.0h  •  Lowest Point", 3.0),
            ("4.5h  •  Climbing", 4.5),
            ("6.0h  •  6 Hours", 6.0),
        ]
        self.preset_btns = []
        for label, val in presets:
            b = self._side_btn(
                self.sidebar,
                label,
                lambda v=val: self.set_time(v),
                fg="#202024",
                hov="#3a1619",
                height=33,
                font_size=11.5,
            )
            b.configure(anchor="center")
            b.pack(fill="x", padx=14, pady=2.5)
            self.preset_btns.append((val, b))

        ctk.CTkSwitch(
            self.sidebar,
            text="Beat Sound",
            variable=self.audio_var,
            font=(FONT_UI, 11, "bold"),
            text_color="#e4e4e7",
            switch_width=32,
            switch_height=16,
            progress_color="#991b1b",
            button_color="#fafafa",
            command=self.toggle_audio,
        ).pack(anchor="w", padx=16, pady=(6, 2))

        for txt, var, cmd in [
            ("Slope Line", self.tangent_var, lambda: self.update_analysis(force=True)),
            ("Heart & Table", self.right_panel_var, self.toggle_right_panel),
        ]:
            ctk.CTkSwitch(
                self.sidebar,
                text=txt,
                variable=var,
                font=(FONT_UI, 11, "bold"),
                text_color="#e4e4e7",
                switch_width=32,
                switch_height=16,
                progress_color="#991b1b",
                button_color="#fafafa",
                command=cmd,
            ).pack(anchor="w", padx=16, pady=2)

        self._side_btn(
            self.sidebar,
            "Save Chart PNG",
            self.save_chart,
            fg="#991b1b",
            hov="#7f1d1d",
            bold=True,
            height=36,
            font_size=12,
        ).pack(side="bottom", fill="x", padx=14, pady=(4, 11))

        self._side_btn(
            self.sidebar,
            "Reset",
            lambda: self.set_time(1.5),
            fg="#202024",
            hov="#3a1619",
            bd=0,
            bold=True,
            height=34,
            font_size=12,
        ).pack(side="bottom", fill="x", padx=14, pady=2.5)

        self._side_btn(
            self.sidebar,
            "∑  Math Steps",
            lambda: self.toggle_modal(True),
            fg="#202024",
            hov="#3a1619",
            bd=0,
            bold=True,
            height=34,
            font_size=12,
        ).pack(side="bottom", fill="x", padx=14, pady=2.5)

        self._side_btn(
            self.sidebar,
            "ⓘ  Info",
            lambda: self.toggle_info_modal(True),
            fg="#202024",
            hov="#3a1619",
            bd=0,
            bold=True,
            height=34,
            font_size=12,
        ).pack(side="bottom", fill="x", padx=14, pady=2.5)

    # -------------------------------------------------------------------------
    # [2] Center Workspace (Equal 50/50 Split Between Curve & Slope)
    # -------------------------------------------------------------------------
    def _build_center_workspace(self):
        self.center = ctk.CTkFrame(self.app, fg_color="transparent")
        self.center.pack(side="left", expand=True, fill="both", padx=4, pady=10)

        kpi_row = ctk.CTkFrame(self.center, fg_color="transparent")
        kpi_row.pack(fill="x", pady=(0, 6))
        kpi_row.columnconfigure((0, 1, 2), weight=1, uniform="kpis")

        self.kpi_cards = []
        kpi_specs = [
            ("GLUCOSE y(x)", "mg/dL", "#4ade80"),
            ("SLOPE y'(x)", "RATE", "#4ade80"),
            ("TREND & PULSE", "MIN @ 3.0h", "#4ade80"),
        ]
        for col, (title, badge_txt, val_col) in enumerate(kpi_specs):
            card = ctk.CTkFrame(
                kpi_row, fg_color="#141417", corner_radius=12, border_width=1, border_color="#26262b"
            )
            card.grid(row=0, column=col, sticky="nsew", padx=(0, 4) if col == 0 else (4, 0) if col == 2 else 4)
            badge = self._header_bar(card, title, badge_txt, fg="#1c1c20", px=6, py=(5, 1))
            val_lbl = ctk.CTkLabel(
                card, text="—", font=(FONT_UI, 15, "bold"), text_color=val_col
            )
            val_lbl.pack(anchor="w", padx=12, pady=(1, 6))
            self.kpi_cards.append((val_lbl, badge))

        plot_card = ctk.CTkFrame(
            self.center, fg_color="#141417", corner_radius=14, border_width=1, border_color="#26262b"
        )
        plot_card.pack(expand=True, fill="both")

        self.plot_badge = self._header_bar(
            plot_card,
            "CURVE & SLOPE  (Click or Drag to Scrub)",
            "x = 1.50 hr",
            fg="#1c1c20",
            px=6,
            py=(6, 2),
        )

        plot_host = tk.Frame(plot_card, bg="#121214", bd=0, highlightthickness=0)
        plot_host.pack(expand=True, fill="both", padx=10, pady=(6, 10))

        self.fig = Figure(figsize=(7.6, 5.4), dpi=100, facecolor="#121214")
        gs = GridSpec(2, 1, figure=self.fig, height_ratios=[1.0, 1.0], hspace=0.28)
        self.ax1 = self.fig.add_subplot(gs[0, 0])
        self.ax2 = self.fig.add_subplot(gs[1, 0], sharex=self.ax1)
        self._init_static_plots()

        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_host)
        cw = self.canvas.get_tk_widget()
        cw.configure(bg="#121214", highlightthickness=0, bd=0, relief="flat", cursor="crosshair")
        cw.pack(expand=True, fill="both")

        self.canvas.mpl_connect("button_press_event", self._on_mpl_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_mpl_motion)
        self.canvas.mpl_connect("button_release_event", self._on_mpl_release)

    def _init_static_plots(self):
        xs = np.linspace(0.0, 6.0, 180)
        ys = glucose_model(xs)
        dys = glucose_rate(xs)

        self.ax1.set_facecolor("#0e0e10")
        self.ax2.set_facecolor("#0e0e10")

        self.ax1.plot(xs, ys, color="#dc2626", lw=2.3, label="y(x) = 3x² − 18x + 150")
        self.ax1.fill_between(xs, ys, 118.0, color="#dc2626", alpha=0.07)
        self.ax1.plot([3.0], [123.0], marker="v", markersize=9, color="#fbbf24", linestyle="None", zorder=8, label="Min (3.0h, 123.0)")

        (self.vline1,) = self.ax1.plot([1.5, 1.5], [118.0, 154.0], color="#a1a1aa", ls=":", lw=1.0, alpha=0.65, zorder=5)
        (self.tangent_line,) = self.ax1.plot([], [], color="#4ade80", ls="--", lw=1.8, zorder=6, label="Slope Line y'(x)")
        (self.pt1_artist,) = self.ax1.plot(
            [1.5], [129.75], marker="o", markersize=8.5, color="#f87171",
            markeredgecolor="#ffffff", markeredgewidth=1.2, linestyle="None", zorder=9
        )

        self.ax1.set_xlim(-0.15, 6.15)
        self.ax1.set_ylim(118.0, 154.0)
        self.ax1.set_ylabel("Glucose (mg/dL)", color="#d4d4d8", fontsize=9.5, fontweight="bold")
        self.ax1.tick_params(colors="#a1a1aa", labelsize=8.5, labelbottom=True)
        for spine in self.ax1.spines.values():
            spine.set_color("#26262b")
        self.ax1.grid(True, alpha=0.22, color="#3f3f46")
        self.ax1.legend(facecolor="#141417", edgecolor="#26262b", labelcolor="#f4f4f5", fontsize=8, loc="lower right")

        self.ax2.axhline(0.0, color="#fbbf24", ls="--", lw=1.0, alpha=0.75)
        self.ax2.plot(xs, dys, color="#f87171", lw=2.1, label="y'(x) = 6x − 18")
        self.ax2.fill_between(xs, dys, 0, where=(dys < 0), color="#4ade80", alpha=0.11)
        self.ax2.fill_between(xs, dys, 0, where=(dys >= 0), color="#dc2626", alpha=0.14)

        (self.vline2,) = self.ax2.plot([1.5, 1.5], [-21.0, 21.0], color="#a1a1aa", ls=":", lw=1.0, alpha=0.65, zorder=5)
        (self.pt2_artist,) = self.ax2.plot(
            [1.5], [-9.0], marker="o", markersize=8.0, color="#f87171",
            markeredgecolor="#ffffff", markeredgewidth=1.1, linestyle="None", zorder=9
        )

        self.ax2.set_xlim(-0.15, 6.15)
        self.ax2.set_ylim(-21.0, 21.0)
        self.ax2.set_xlabel("Time x (hours)", color="#d4d4d8", fontsize=9.5, fontweight="bold")
        self.ax2.set_ylabel("Slope y'(x)", color="#d4d4d8", fontsize=9.5, fontweight="bold")
        self.ax2.tick_params(colors="#a1a1aa", labelsize=8.5)
        for spine in self.ax2.spines.values():
            spine.set_color("#26262b")
        self.ax2.grid(True, alpha=0.22, color="#3f3f46")
        self.ax2.legend(facecolor="#141417", edgecolor="#26262b", labelcolor="#f4f4f5", fontsize=8, loc="upper left")

        self.fig.subplots_adjust(left=0.12, right=0.96, top=0.95, bottom=0.11)

    def _on_mpl_press(self, event):
        if event.inaxes in (self.ax1, self.ax2) and event.xdata is not None:
            self._dragging_plot = True
            self.set_time(max(0.0, min(6.0, float(event.xdata))))

    def _on_mpl_motion(self, event):
        if self._dragging_plot and event.inaxes in (self.ax1, self.ax2) and event.xdata is not None:
            self.set_time(max(0.0, min(6.0, float(event.xdata))))

    def _on_mpl_release(self, _event):
        self._dragging_plot = False

    # -------------------------------------------------------------------------
    # [3] Right Sidebar: Fast Heart + ECG + Hourly Table + Clinical Snapshot
    # -------------------------------------------------------------------------
    def _build_right_sidebar(self):
        self.right_side = ctk.CTkFrame(
            self.app,
            width=312,
            fg_color="#141417",
            corner_radius=14,
            border_width=1,
            border_color="#26262b",
        )
        self.right_side.pack(side="right", fill="y", padx=(4, 10), pady=10)
        self.right_side.pack_propagate(False)

        self.bpm_badge = self._header_bar(
            self.right_side, "HEART MONITOR", "92 BPM", fg="transparent", px=6, py=(2, 0)
        )

        heart_box = ctk.CTkFrame(
            self.right_side, fg_color="#121214", corner_radius=12, border_width=1, border_color="#26262b"
        )
        heart_box.pack(fill="x", padx=10, pady=(1, 3))

        self.heart_cv = tk.Canvas(
            heart_box, width=276, height=156, bg="#121214", highlightthickness=0, bd=0
        )
        self.heart_cv.pack(pady=(1, 0))
        self.heart_3d = FastAnatomicalHeart(self.heart_cv, width=276, height=156)

        self.ecg_cv = tk.Canvas(
            heart_box, width=276, height=24, bg="#0e0e10", highlightthickness=1, highlightbackground="#26262b"
        )
        self.ecg_cv.pack(padx=6, pady=(1, 2))
        self.ecg_line_id = self.ecg_cv.create_line(0, 12, 276, 12, fill="#dc2626", width=1.8, smooth=True)

        self.pulse_sub_lbl = ctk.CTkLabel(
            heart_box,
            text="Dropping  •  |Rate| = 9.0 mg/dL/h",
            font=(FONT_UI, 10.5, "bold"),
            text_color="#4ade80",
        )
        self.pulse_sub_lbl.pack(pady=(0, 2))

        self._header_bar(
            self.right_side, "HOURLY GLUCOSE LOG", "0–6h", fg="transparent", px=6, py=(1, 1)
        )

        tbl_container = ctk.CTkFrame(
            self.right_side, fg_color="#121214", corner_radius=10, border_width=1, border_color="#26262b"
        )
        tbl_container.pack(fill="x", padx=10, pady=(0, 4))

        hdr = ctk.CTkFrame(tbl_container, fg_color="#1c1c20", corner_radius=6)
        hdr.pack(fill="x", padx=6, pady=(3, 2))
        for txt, w, anc in [("Hr", 34, "center"), ("Glucose", 84, "center"), ("Rate", 72, "center"), ("State", 64, "center")]:
            ctk.CTkLabel(
                hdr, text=txt, width=w, anchor=anc, font=(FONT_UI, 10.5, "bold"), text_color="#f87171"
            ).pack(side="left", padx=2, pady=1)

        self.table_rows = []
        row_tags = {
            0: ("Peak", "#f87171"),
            1: ("Drop", "#4ade80"),
            2: ("Drop", "#4ade80"),
            3: ("Nadir", "#f87171"),
            4: ("Rise", "#4ade80"),
            5: ("Fast ↑", "#f87171"),
            6: ("Fast ↑", "#f87171"),
        }
        for h_val in range(7):
            yv = glucose_model(h_val)
            dyv = glucose_rate(h_val)
            st, st_col = row_tags[h_val]

            row_f = ctk.CTkFrame(tbl_container, fg_color="transparent", corner_radius=6, cursor="hand2")
            row_f.pack(fill="x", padx=6, pady=0)

            row_cells = [
                (f"{h_val}h", 34, "#f4f4f5", (FONT_MONO, 10.5, "bold"), "center"),
                (f"{yv:5.1f}", 84, "#e4e4e7", (FONT_MONO, 10.5, "bold"), "center"),
                (f"{dyv:+5.1f}", 72, "#d4d4d8", (FONT_MONO, 10.5, "bold"), "center"),
                (st, 64, st_col, (FONT_UI, 10, "bold"), "center"),
            ]
            for txt_v, w_v, col_v, fnt_v, anc_v in row_cells:
                lb = ctk.CTkLabel(row_f, text=txt_v, width=w_v, anchor=anc_v, font=fnt_v, text_color=col_v)
                lb.pack(side="left", padx=2, pady=1)
                lb.bind(_ev("Button-1"), lambda _e, hv=float(h_val): self.set_time(hv))
            row_f.bind(_ev("Button-1"), lambda _e, hv=float(h_val): self.set_time(hv))

            self.table_rows.append((h_val, row_f))

        ctk.CTkFrame(tbl_container, height=2, fg_color="transparent").pack()

        snap_box = ctk.CTkFrame(
            self.right_side, fg_color="#121214", corner_radius=10, border_width=1, border_color="#26262b"
        )
        snap_box.pack(fill="x", padx=10, pady=(0, 5))

        ctk.CTkLabel(
            snap_box,
            text="CLINICAL SNAPSHOT",
            font=(FONT_UI, 10, "bold"),
            text_color="#f87171",
        ).pack(anchor="w", padx=10, pady=(4, 2))

        self.snap_level_lbl = ctk.CTkLabel(
            snap_box,
            text="Status: Steady Drop (129.8 mg/dL)",
            font=(FONT_UI, 11, "bold"),
            text_color="#4ade80",
        )
        self.snap_level_lbl.pack(anchor="w", padx=10, pady=1)

        self.snap_nadir_lbl = ctk.CTkLabel(
            snap_box,
            text="Nadir Target: 123.0 mg/dL at x = 3.0h",
            font=(FONT_UI, 11, "bold"),
            text_color="#e4e4e7",
        )
        self.snap_nadir_lbl.pack(anchor="w", padx=10, pady=(1, 5))

    # -------------------------------------------------------------------------
    # [4] Native In-Window Modals (Math Steps & Team Info)
    # -------------------------------------------------------------------------
    def _build_derivation_modal(self):
        self.modal_card = ctk.CTkFrame(
            self.app,
            width=470,
            fg_color="#141417",
            corner_radius=16,
            border_width=2,
            border_color="#991b1b",
        )

        hdr = ctk.CTkFrame(self.modal_card, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(14, 8))

        tb = ctk.CTkFrame(hdr, fg_color="transparent")
        tb.pack(side="left")
        ctk.CTkLabel(
            tb, text="MATH STEPS", font=(FONT_UI, 14.5, "bold"), text_color="#fafafa"
        ).pack(anchor="w")
        ctk.CTkLabel(
            tb, text="How the Minimum Is Found", font=(FONT_UI, 11.5, "bold"), text_color="#a1a1aa"
        ).pack(anchor="w")

        ctk.CTkButton(
            hdr,
            text="✕",
            width=30,
            height=30,
            corner_radius=8,
            fg_color="#202024",
            hover_color="#7f1d1d",
            text_color="#fafafa",
            font=(FONT_UI, 12, "bold"),
            command=lambda: self.toggle_modal(False),
        ).pack(side="right", anchor="n")

        steps = [
            ("1. Glucose Formula", "y(x) = 3x² − 18x + 150   (mg/dL,  0 ≤ x ≤ 6)"),
            ("2. Rate Formula (Slope)", "y'(x) = 6x − 18   (mg/dL per hour)"),
            ("3. Where Slope = 0", "6x − 18 = 0  ⇒  x = 3.0 hours"),
            ("4. Lowest Glucose Value", "y(3.0) = 3(3)² − 18(3) + 150 = 123.0 mg/dL"),
            ("5. Curve Shape Check", "y''(x) = +6 > 0  ⇒  U-Shape (True Minimum)"),
        ]
        for idx, (st_title, st_eq) in enumerate(steps):
            box = ctk.CTkFrame(
                self.modal_card, fg_color="#121214", corner_radius=10, border_width=1, border_color="#26262b"
            )
            box.pack(fill="x", padx=18, pady=(0, 14 if idx == len(steps) - 1 else 6))
            ctk.CTkLabel(
                box, text=st_title, font=(FONT_UI, 11, "bold"), text_color="#f87171"
            ).pack(anchor="w", padx=12, pady=(6, 1))
            ctk.CTkLabel(
                box, text=st_eq, font=(FONT_MONO, 11.5, "bold"), text_color="#f4f4f5"
            ).pack(anchor="w", padx=12, pady=(0, 7))

    def _build_info_modal(self):
        self.info_modal_card = ctk.CTkFrame(
            self.app,
            width=640,
            height=540,
            fg_color="#121214",
            corner_radius=16,
            border_width=1,
            border_color="#3f3f46",
        )
        self.info_modal_card.pack_propagate(False)

        hdr = ctk.CTkFrame(self.info_modal_card, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(16, 8))

        tb = ctk.CTkFrame(hdr, fg_color="transparent")
        tb.pack(side="left")
        ctk.CTkLabel(
            tb, text="PROJECT TEAM", font=(FONT_UI, 15, "bold"), text_color="#f4f4f5"
        ).pack(anchor="w")
        ctk.CTkLabel(
            tb,
            text=f"Glucose & Heartbeat Trend Simulator  •  {len(self.TEAM_MEMBERS) + 1} Members",
            font=(FONT_UI, 11, "bold"),
            text_color="#8a8a93",
        ).pack(anchor="w")

        ctk.CTkButton(
            hdr,
            text="✕",
            width=32,
            height=32,
            corner_radius=10,
            fg_color="#18181b",
            hover_color="#7f1d1d",
            text_color="#a1a1aa",
            font=(FONT_UI, 13, "bold"),
            command=lambda: self.toggle_info_modal(False),
        ).pack(side="right", anchor="n")

        # Team Leader Card
        leader_name, leader_id, leader_major = self.TEAM_LEADER
        ldr_card = ctk.CTkFrame(
            self.info_modal_card,
            fg_color="#18181b",
            corner_radius=12,
            border_width=1,
            border_color="#991b1b",
        )
        ldr_card.pack(fill="x", padx=18, pady=(4, 8))

        ldr_top = ctk.CTkFrame(ldr_card, fg_color="transparent")
        ldr_top.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(
            ldr_top,
            text="★  TEAM LEADER",
            font=(FONT_UI, 10, "bold"),
            text_color="#fca5a5",
            fg_color="#7f1d1d",
            corner_radius=6,
            padx=8,
            pady=2,
        ).pack(side="left")
        ctk.CTkLabel(
            ldr_top,
            text=f"ID: {leader_id}  •  {leader_major}",
            font=(FONT_MONO, 11, "bold"),
            text_color="#fca5a5",
            fg_color="#450a0a",
            corner_radius=6,
            padx=8,
            pady=2,
        ).pack(side="right")

        ctk.CTkLabel(
            ldr_card,
            text=leader_name,
            font=(FONT_UI, 13, "bold"),
            text_color="#f4f4f5",
        ).pack(anchor="w", padx=14, pady=(2, 12))

        # Members Box with Middle Scroll
        mem_box = ctk.CTkFrame(
            self.info_modal_card,
            fg_color="#18181b",
            corner_radius=12,
            border_width=1,
            border_color="#27272a",
        )
        mem_box.pack(expand=True, fill="both", padx=18, pady=(0, 18))

        ctk.CTkLabel(
            mem_box,
            text="TEAM MEMBERS",
            font=(FONT_UI, 10, "bold"),
            text_color="#a1a1aa",
        ).pack(anchor="w", padx=14, pady=(10, 6))

        scroll_members = ctk.CTkScrollableFrame(
            mem_box,
            fg_color="transparent",
            scrollbar_button_color="#27272a",
            scrollbar_button_hover_color="#991b1b",
        )
        scroll_members.pack(expand=True, fill="both", padx=10, pady=(0, 10))

        for idx, (name, sid, major) in enumerate(self.TEAM_MEMBERS, 2):
            r = ctk.CTkFrame(scroll_members, fg_color="#121214", corner_radius=8)
            r.pack(fill="x", padx=2, pady=(0, 2 if idx == len(self.TEAM_MEMBERS) + 1 else 5))

            ctk.CTkLabel(
                r,
                text=f"{idx:02d}",
                font=(FONT_MONO, 11, "bold"),
                text_color="#f87171",
            ).pack(side="left", padx=(10, 8), pady=7)

            ctk.CTkLabel(
                r,
                text=name,
                font=(FONT_UI, 12, "bold"),
                text_color="#e4e4e7",
            ).pack(side="left", padx=(0, 12), pady=7)

            ctk.CTkLabel(
                r,
                text=f"{sid}  •  {major}",
                font=(FONT_MONO, 10.5, "bold"),
                text_color="#a1a1aa",
                fg_color="#27272a",
                corner_radius=6,
                padx=8,
                pady=2,
            ).pack(side="right", padx=10, pady=7)

    def toggle_modal(self, show=None):
        is_vis = self.modal_card.winfo_ismapped()
        target = (not is_vis) if show is None else bool(show)
        if target:
            self.info_modal_card.place_forget()
            self.modal_card.place(relx=0.5, rely=0.5, anchor="center")
            self.modal_card.lift()
        else:
            self.modal_card.place_forget()

    def toggle_info_modal(self, show=None):
        is_vis = self.info_modal_card.winfo_ismapped()
        target = (not is_vis) if show is None else bool(show)
        if target:
            self.modal_card.place_forget()
            self.info_modal_card.place(relx=0.5, rely=0.5, anchor="center")
            self.info_modal_card.lift()
        else:
            self.info_modal_card.place_forget()

    # -------------------------------------------------------------------------
    # Event Handlers & Plot Updates
    # -------------------------------------------------------------------------
    def _sync_preset_buttons(self, x: float):
        for p_val, btn in self.preset_btns:
            is_active = abs(x - p_val) < 0.03
            btn.configure(
                fg_color="#991b1b" if is_active else "#202024",
                hover_color="#7f1d1d" if is_active else "#3a1619",
                font=(FONT_UI, 11.5, "bold"),
            )

    def on_slider_move(self, val: float):
        self.x_val = round(float(val), 2)
        self.entry_var.set(f"{self.x_val:.2f}")
        self.update_analysis(force=False)

    def on_manual_entry(self):
        try:
            val = float(self.entry_var.get().strip())
        except ValueError:
            self.entry_var.set(f"{self.x_val:.2f}")
            return
        val = round(max(0.0, min(6.0, val)), 2)
        self.x_val = val
        self.entry_var.set(f"{val:.2f}")
        self.slider.set(val)
        self.update_analysis(force=True)

    def set_time(self, val: float):
        self.x_val = round(float(val), 2)
        self.entry_var.set(f"{self.x_val:.2f}")
        self.slider.set(self.x_val)
        self.update_analysis(force=True)

    def toggle_audio(self):
        self.sound_enabled = self.audio_var.get()
        if not self.sound_enabled and HAS_WINSOUND:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass

    def toggle_right_panel(self):
        if self.right_panel_var.get():
            self.right_side.pack(side="right", fill="y", padx=(4, 10), pady=10, before=self.center)
        else:
            self.right_side.pack_forget()

    def save_chart(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".png",
            initialfile=f"glucose_trend_x_{self.x_val:.2f}h.png",
            filetypes=[("PNG Image", "*.png")],
        )
        if path:
            self.fig.savefig(path, dpi=200, facecolor="#121214")
            self.canvas.draw_idle()

    def update_analysis(self, force: bool = False):
        x = self.x_val
        gl = glucose_model(x)
        rate = glucose_rate(x)

        self._sync_preset_buttons(x)

        is_critical = (abs(rate) < 1.5) or (abs(rate) >= 10.0)
        kpi_col = "#f87171" if is_critical else "#4ade80"

        if abs(rate) < 1.5:
            phase_key = "min"
            trend_short = "At Min"
            pace_txt = "Lowest Point"
            snap_txt = f"Status: Critical Low Nadir ({gl:.1f} mg/dL)"
        elif rate < 0:
            phase_key = "fall"
            trend_short = "Falling"
            pace_txt = "Fast Drop" if abs(rate) >= 10 else "Dropping"
            snap_txt = f"Status: {'Rapid Drop' if abs(rate) >= 10 else 'Steady Drop'} ({gl:.1f} mg/dL)"
        else:
            phase_key = "rise"
            trend_short = "Rising"
            pace_txt = "Fast Rise" if abs(rate) >= 10 else "Climbing"
            snap_txt = f"Status: {'Rapid Rise' if abs(rate) >= 10 else 'Steady Rise'} ({gl:.1f} mg/dL)"

        self.gl_val = gl
        self.rate_val = rate
        self.bpm_sim = 54.0 + min(18.0, abs(rate)) * 4.2

        self.kpi_cards[0][0].configure(text=f"{gl:.2f} mg/dL", text_color=kpi_col)
        self.kpi_cards[1][0].configure(text=f"{rate:+.2f} mg/dL/hr", text_color=kpi_col)
        self.kpi_cards[2][0].configure(text=f"{trend_short} • {self.bpm_sim:.0f} bpm", text_color=kpi_col)

        if force or phase_key != self._last_phase_key:
            self._last_phase_key = phase_key
            self.bpm_badge.configure(text_color=kpi_col)
            self.pulse_sub_lbl.configure(text_color=kpi_col)
            self.snap_level_lbl.configure(text_color=kpi_col)

        self.plot_badge.configure(text=f"x = {x:.2f} hr")
        self.bpm_badge.configure(text=f"{self.bpm_sim:.0f} BPM")
        self.pulse_sub_lbl.configure(text=f"{pace_txt}  •  |Rate| = {abs(rate):.1f} mg/dL/h")
        self.snap_level_lbl.configure(text=snap_txt)

        nearest_hr = int(round(x)) if abs(x - round(x)) < 0.26 else -1
        if force or nearest_hr != self._last_nearest_hr:
            self._last_nearest_hr = nearest_hr
            for h_val, row_frame in self.table_rows:
                row_frame.configure(fg_color="#450a0a" if h_val == nearest_hr else "transparent")

        self.vline1.set_data([x, x], [118.0, 154.0])
        self.vline2.set_data([x, x], [-21.0, 21.0])

        if self.tangent_var.get():
            tx = np.array([max(0.0, x - 0.85), min(6.0, x + 0.85)])
            ty = gl + rate * (tx - x)
            self.tangent_line.set_data(tx, ty)
        else:
            self.tangent_line.set_data([], [])

        self.pt1_artist.set_data([x], [gl])
        self.pt2_artist.set_data([x], [rate])
        self.canvas.draw_idle()

    # -------------------------------------------------------------------------
    # [5] Smooth Heartbeat Animation, Live ECG & Click-Free Lub-Dub
    # -------------------------------------------------------------------------
    def _ecg_sample(self, p: float) -> float:
        p_wave = 0.22 * math.exp(-(((p - 0.08) / 0.028) ** 2))
        q_dip = -0.18 * math.exp(-(((p - 0.16) / 0.012) ** 2))
        r_peak = 1.00 * math.exp(-(((p - 0.19) / 0.014) ** 2))
        s_dip = -0.32 * math.exp(-(((p - 0.22) / 0.014) ** 2))
        t_wave = 0.34 * math.exp(-(((p - 0.42) / 0.045) ** 2))
        return p_wave + q_dip + r_peak + s_dip + t_wave

    def _play_lub_dub(self, rate_mag: float, force_test: bool = False):
        if (not self.sound_enabled and not force_test) or not HAS_WINSOUND or not _WAV_FILES:
            return
        lvl = min(18, max(0, int(round(rate_mag))))
        wav_path = _WAV_FILES.get(lvl)
        if not wav_path:
            return
        try:
            winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
            pass

    def animate_heart(self):
        self.app.after(33, self.animate_heart)

        now = time.perf_counter()
        dt = min(0.06, max(0.01, now - self._last_anim_ts))
        self._last_anim_ts = now

        rate_mag = abs(self.rate_val)
        beats_per_sec = max(45.0, min(140.0, self.bpm_sim)) / 60.0
        new_phase = self.heart_phase + dt * beats_per_sec
        if new_phase >= 1.0:
            new_phase %= 1.0
            self._beat_played_this_cycle = False
        self.heart_phase = new_phase
        self.flow_time += dt

        if self.right_panel_var.get():
            self.heart_3d.render(self.heart_phase, self.flow_time, rate_mag)

            self._ecg_pts.pop(0)
            self._ecg_pts.append(self._ecg_sample(self.heart_phase))
            coords = []
            for idx, val in enumerate(self._ecg_pts):
                px = 4 + idx * (268.0 / 59.0)
                py = 14.0 - val * 9.5
                coords.extend((px, py))
            self.ecg_cv.coords(self.ecg_line_id, *coords)

        if self.heart_phase >= 0.16 and not self._beat_played_this_cycle:
            self._beat_played_this_cycle = True
            self._play_lub_dub(rate_mag)

    def _bind_shortcuts(self):
        self.app.bind(_ev("Control-s"), lambda e: self.save_chart())
        self.app.bind(_ev("Control-r"), lambda e: self.set_time(1.5))
        self.app.bind(_ev("Escape"), lambda e: (self.toggle_modal(False), self.toggle_info_modal(False)))

    def on_close(self):
        self.sound_enabled = False
        if HAS_WINSOUND:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        self.app.destroy()

    def run(self):
        self.app.mainloop()


if __name__ == "__main__":
    GlucoseTrendApp().run()
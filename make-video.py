#!/usr/bin/env python3
"""ASTRAL AGE — pilot for an 80s New Age space magic fantasy series.

Renders 8 original vertical stills with PIL/numpy (gradients, starfields,
nebulae, silhouettes — nothing borrowed), synthesises a 60-second ambient
pad score with numpy, and assembles video.mp4 (1080x1920, H.264 + AAC)
with ffmpeg: slow zooms, crossfades, one scene every 8 seconds.

Run: python3 make-video.py   (writes work/scene-*.png, work/audio.wav,
video.mp4; keyframes.jpg is made afterwards with the exact commands in
RULES.txt). Requires ffmpeg + ffprobe on PATH.
"""
import math
import os
import random
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, 'work')
W, H = 1080, 1920
FPS = 24
SEG = 8.0  # seconds per scene
N_SCENES = 8
SERIF = '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf'
SANS = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
SANS_R = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
SEED = 7


def font(path, size):
    return ImageFont.truetype(path, size)


def vgrad(top, bottom):
    """Vertical gradient, top colour to bottom colour."""
    t = np.linspace(0, 1, H)[:, None, None]
    top = np.array(top, dtype=np.float64)
    bottom = np.array(bottom, dtype=np.float64)
    arr = top[None, None, :] * (1 - t) + bottom[None, None, :] * t
    arr = np.repeat(arr, W, axis=1).astype(np.uint8)
    return Image.fromarray(arr, 'RGB').convert('RGBA')


def add_stars(img, rng, n, ymax=None):
    d = ImageDraw.Draw(img, 'RGBA')
    ymax = ymax or H
    for _ in range(n):
        x = rng.randint(0, W - 1)
        y = rng.randint(0, ymax - 1)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        a = rng.randint(120, 255)
        col = rng.choice([(255, 255, 255), (255, 240, 200),
                          (200, 225, 255), (255, 210, 230)])
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))
    return img


def nebula(img, rng, colors, n=14, blur=90):
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(n):
        x = rng.randint(0, W)
        y = rng.randint(0, H)
        rx = rng.randint(120, 420)
        ry = rng.randint(80, 300)
        c = rng.choice(colors)
        d.ellipse([x - rx, y - ry, x + rx, y + ry],
                  fill=c + (rng.randint(18, 46),))
    ov = ov.filter(ImageFilter.GaussianBlur(blur))
    img.alpha_composite(ov)
    return img


def orb(img, cx, cy, r, color, core=(255, 255, 255)):
    """A glowing disc: bright core fading into a coloured halo."""
    y, x = np.ogrid[:H, :W]
    dist = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / r
    glow = np.clip(1 - dist, 0, 1) ** 2.2
    arr = np.array(img).astype(np.float64)
    for ch in range(3):
        arr[..., ch] = arr[..., ch] * (1 - glow * 0.85) + color[ch] * glow * 0.85
    core_mask = (dist < 0.55).astype(np.float64)
    for ch in range(3):
        arr[..., ch] = arr[..., ch] * (1 - core_mask) + core[ch] * core_mask
    return Image.fromarray(arr.astype(np.uint8)).convert('RGBA')


def vignette(img, strength=0.35):
    y, x = np.ogrid[:H, :W]
    dx = (x - W / 2) / (W / 2)
    dy = (y - H / 2) / (H / 2)
    d = np.clip(np.sqrt(dx ** 2 + dy ** 2), 0, 1.4)
    dark = 1 - strength * np.clip(d - 0.55, 0, 1) ** 1.5
    arr = np.array(img).astype(np.float64)
    for ch in range(3):
        arr[..., ch] *= dark
    return Image.fromarray(arr.astype(np.uint8)).convert('RGBA')


def glow_text(img, cx, y, s, fnt, color, glow_color, tracking=8, blur=16):
    """Letterspaced text with a soft glow behind a sharp pass."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    widths = [d.textlength(ch, font=fnt) for ch in s]
    total = sum(widths) + tracking * (len(s) - 1)
    x = cx - total / 2
    for ch, w in zip(s, widths):
        d.text((x, y), ch, font=fnt, fill=glow_color + (255,))
        x += w + tracking
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    x = cx - total / 2
    for ch, w in zip(s, widths):
        d.text((x, y), ch, font=fnt, fill=color + (255,))
        x += w + tracking


def caption(img, s, y=1560, size=54, color=(255, 232, 180)):
    # Shrink the font until the letterspaced line fits the frame.
    probe = ImageDraw.Draw(img)
    while size > 26:
        fnt = font(SERIF, size)
        total = probe.textlength(s, font=fnt) + 6 * (len(s) - 1)
        if total <= 980:
            break
        size -= 4
    glow_text(img, W // 2, y, s, font(SERIF, size), color, (255, 180, 90),
              tracking=6, blur=12)


def subcaption(img, s, y=1650, size=34, color=(210, 225, 255)):
    glow_text(img, W // 2, y, s, font(SANS_R, size), color, (120, 150, 255),
              tracking=4, blur=8)


def mountains(img, rng, base_y, color, amp=180):
    pts = [(0, H)]
    x = 0
    while x < W:
        pts.append((x, base_y - rng.randint(0, amp)))
        x += rng.randint(90, 220)
    pts.append((W, H))
    d = ImageDraw.Draw(img, 'RGBA')
    d.polygon(pts, fill=color + (255,))
    return img


def clouds(img, rng, y0, y1, n=10, alpha=26):
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(n):
        x = rng.randint(-100, W)
        y = rng.randint(y0, y1)
        rx = rng.randint(120, 320)
        ry = rng.randint(24, 60)
        d.ellipse([x - rx, y - ry, x + rx, y + ry],
                  fill=(255, 220, 240, alpha))
    ov = ov.filter(ImageFilter.GaussianBlur(40))
    img.alpha_composite(ov)
    return img


# ---------------------------------------------------------------- scenes

def scene_title(rng):
    img = vgrad((16, 6, 48), (72, 20, 96))
    img = nebula(img, rng, [(150, 60, 200), (60, 120, 220), (220, 90, 140)])
    img = add_stars(img, rng, 420)
    img = orb(img, W // 2, 620, 210, (150, 90, 255), core=(235, 220, 255))
    # A thin ring around the glow, like a halo.
    d = ImageDraw.Draw(img, 'RGBA')
    d.ellipse([W // 2 - 300, 320, W // 2 + 300, 920], outline=(255, 210, 120, 200), width=4)
    glow_text(img, W // 2, 980, 'ASTRAL AGE', font(SERIF, 118),
              (255, 236, 180), (255, 170, 60), tracking=14, blur=20)
    subcaption(img, 'EPISODE ONE  ·  THE STARLIT KEY', y=1160, size=40)
    subcaption(img, 'a new-age space fantasy', y=1240, size=36,
               color=(200, 210, 255))
    return img


def scene_planet(rng):
    img = vgrad((10, 40, 70), (140, 60, 130))
    img = nebula(img, rng, [(40, 160, 180), (120, 60, 160)])
    img = add_stars(img, rng, 380)
    # Ringed crystal planet rising over the ridge.
    img = orb(img, W // 2, 780, 300, (90, 220, 210), core=(200, 250, 255))
    d = ImageDraw.Draw(img, 'RGBA')
    for k, a in enumerate((90, 60, 35)):
        d.ellipse([W // 2 - 460 + k * 30, 700 + k * 12,
                   W // 2 + 460 - k * 30, 860 - k * 12],
                  outline=(180, 240, 255, a), width=5)
    img = mountains(img, rng, 1500, (12, 10, 34), amp=220)
    img = mountains(img, rng, 1650, (6, 5, 20), amp=150)
    caption(img, 'THE CRYSTAL MOON RISES')
    return img


def scene_stargazer(rng):
    img = vgrad((8, 14, 44), (30, 90, 70))
    img = nebula(img, rng, [(60, 200, 140), (90, 90, 200)])
    img = add_stars(img, rng, 400)
    # Aurora bands.
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for i, col in enumerate([(80, 255, 170), (120, 200, 255), (200, 120, 255)]):
        pts = [(x, 420 + i * 90 + 90 * math.sin(x / 180 + i)) for x in range(0, W + 40, 40)]
        pts += [(W, 700 + i * 90), (0, 700 + i * 90)]
        d.polygon(pts, fill=col + (38,))
    ov = ov.filter(ImageFilter.GaussianBlur(30))
    img.alpha_composite(ov)
    # Cliff and the robed keeper with her glowing orb.
    img = mountains(img, rng, 1560, (8, 8, 26), amp=120)
    d = ImageDraw.Draw(img, 'RGBA')
    cx, base = W // 2, 1560
    d.polygon([(cx - 70, base), (cx - 26, base - 330), (cx + 26, base - 330),
               (cx + 70, base)], fill=(10, 8, 30, 255))  # cloak
    d.ellipse([cx - 34, base - 400, cx + 34, base - 332], fill=(10, 8, 30, 255))  # hood
    d.line([(cx + 60, base), (cx + 96, base - 420)], fill=(40, 30, 70, 255), width=10)  # staff
    img = orb(img, cx + 100, base - 450, 46, (255, 210, 110), core=(255, 245, 210))
    d = ImageDraw.Draw(img, 'RGBA')
    d.line([(cx + 30, base - 300), (cx + 92, base - 430)], fill=(16, 12, 40, 255), width=12)  # arm
    caption(img, 'LYRA, KEEPER OF THE STARLIGHT', size=48)
    return img


def scene_key(rng):
    img = vgrad((6, 4, 26), (50, 16, 70))
    img = nebula(img, rng, [(200, 160, 60), (120, 60, 200)])
    img = add_stars(img, rng, 460)
    # The floating golden key, tilted, ringed by runes.
    key = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(key)
    cx, cy = W // 2, 820
    d.ellipse([cx - 150, cy - 150, cx + 150, cy + 150],
              outline=(255, 210, 110), width=26)
    d.ellipse([cx - 95, cy - 95, cx + 95, cy + 95],
              outline=(255, 230, 150), width=8)
    d.rounded_rectangle([cx - 24, cy + 120, cx + 24, cy + 560], radius=24,
                        fill=(255, 210, 110))
    d.rectangle([cx + 24, cy + 430, cx + 120, cy + 470], fill=(255, 210, 110))
    d.rectangle([cx + 24, cy + 500, cx + 96, cy + 540], fill=(255, 210, 110))
    key = key.rotate(-18, center=(cx, cy), resample=Image.BICUBIC)
    key = key.filter(ImageFilter.GaussianBlur(2))
    glow = key.filter(ImageFilter.GaussianBlur(26))
    img.alpha_composite(glow)
    img.alpha_composite(key)
    # Glyph ring (shapes the font actually carries).
    d = ImageDraw.Draw(img, 'RGBA')
    runes = '✦◆○✦◆○✦◆○✦◆○'
    fnt = font(SANS, 44)
    for i, ch in enumerate(runes):
        a = -math.pi / 2 + i * 2 * math.pi / len(runes)
        x = cx + 380 * math.cos(a)
        y = cy + 380 * math.sin(a)
        d.text((x - 18, y - 22), ch, font=fnt, fill=(255, 220, 140, 220))
    caption(img, 'THE KEY REMEMBERS ITS MAKER')
    return img


def scene_temple(rng):
    img = vgrad((120, 50, 90), (255, 170, 120))
    img = nebula(img, rng, [(255, 140, 120), (180, 90, 220)])
    img = add_stars(img, rng, 200, ymax=900)
    img = orb(img, W - 220, 330, 150, (255, 190, 120), core=(255, 240, 200))
    img = clouds(img, rng, 900, 1250, n=12, alpha=30)
    # Floating temple: rings and pillars above the clouds.
    d = ImageDraw.Draw(img, 'RGBA')
    cx, cy = W // 2, 760
    for k, a in enumerate((70, 45, 26)):
        d.ellipse([cx - 330 + k * 26, cy - 90 + k * 10,
                   cx + 330 - k * 26, cy + 90 - k * 10],
                  outline=(255, 230, 190, a), width=6)
    for i, px in enumerate((-210, -70, 70, 210)):
        top = cy - 40 - (i % 2) * 60
        d.rectangle([cx + px - 26, top, cx + px + 26, cy + 130],
                    fill=(60, 30, 80, 255))
        d.rectangle([cx + px - 40, top - 26, cx + px + 40, top],
                    fill=(90, 50, 110, 255))
    d.polygon([(cx - 300, cy + 130), (cx + 300, cy + 130),
               (cx + 210, cy + 210), (cx - 210, cy + 210)],
              fill=(50, 26, 70, 255))
    img = clouds(img, rng, 1250, 1600, n=12, alpha=34)
    caption(img, 'THE MOON TEMPLE WAKES')
    return img


def scene_suns(rng):
    img = vgrad((60, 20, 60), (255, 150, 60))
    img = nebula(img, rng, [(255, 120, 60), (255, 200, 120)])
    img = add_stars(img, rng, 160, ymax=700)
    img = orb(img, 330, 640, 170, (255, 170, 60), core=(255, 240, 190))
    img = orb(img, 760, 560, 120, (255, 120, 90), core=(255, 220, 180))
    # Crystal sea: horizontal bands with sun reflections.
    d = ImageDraw.Draw(img, 'RGBA')
    for y in range(1180, H, 46):
        a = rng.randint(18, 60)
        d.rectangle([0, y, W, y + 16], fill=(255, 190, 110, a))
    for sx, sy, r in ((330, 640, 170), (760, 560, 120)):
        for k in range(1, 7):
            y = 1200 + k * 110
            wdt = r * (0.5 + k * 0.22)
            d.rectangle([sx - wdt, y, sx + wdt, y + 12],
                        fill=(255, 200, 130, max(8, 70 - k * 9)))
    img = mountains(img, rng, 1180, (40, 16, 50), amp=90)
    caption(img, 'TWO SUNS, ONE PROMISE')
    return img


def scene_council(rng):
    img = vgrad((8, 8, 40), (40, 20, 90))
    img = nebula(img, rng, [(90, 90, 220), (160, 80, 200)])
    img = add_stars(img, rng, 380)
    # Constellation figures joined by light.
    pts = [(300, 500), (520, 380), (780, 470), (700, 700), (420, 760),
           (240, 900), (560, 980), (830, 880), (880, 620)]
    d = ImageDraw.Draw(img, 'RGBA')
    d.line(pts, fill=(160, 200, 255, 160), width=3)
    d.line([pts[0], pts[4], pts[8]], fill=(160, 200, 255, 110), width=2)
    for i, (x, y) in enumerate(pts):
        r = 12 if i % 3 == 0 else 8
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
        d.ellipse([x - r * 2, y - r * 2, x + r * 2, y + r * 2],
                  outline=(150, 190, 255, 120), width=2)
    img = orb(img, W // 2, 1080, 60, (180, 210, 255), core=(255, 255, 255))
    caption(img, 'THE COUNCIL OF STARS CONVENES')
    return img


def scene_end(rng):
    img = vgrad((10, 6, 40), (60, 18, 90))
    img = nebula(img, rng, [(150, 60, 200), (60, 120, 220)])
    img = add_stars(img, rng, 460)
    # Crescent moon.
    d = ImageDraw.Draw(img, 'RGBA')
    d.ellipse([W // 2 - 190, 330, W // 2 + 190, 710], fill=(245, 235, 210, 255))
    d.ellipse([W // 2 - 110, 300, W // 2 + 270, 680], fill=(10, 6, 40, 255))
    glow_text(img, W // 2, 900, 'ASTRAL AGE', font(SERIF, 108),
              (255, 236, 180), (255, 170, 60), tracking=14, blur=20)
    subcaption(img, 'NEXT WEEK  ·  THE MOON TEMPLE WAKES', y=1080, size=38)
    subcaption(img, 'an original series  ·  made by an agent', y=1160, size=32,
               color=(180, 190, 230))
    return img


SCENES = [scene_title, scene_planet, scene_stargazer, scene_key,
          scene_temple, scene_suns, scene_council, scene_end]


# ---------------------------------------------------------------- audio

def make_audio(path, seconds=60.0, sr=44100):
    """A slow New Age pad: four chords crossfading, a pentatonic shimmer
    above, a breath of wind underneath. All synthesis, nothing sampled."""
    rng = random.Random(SEED + 1)
    n = int(seconds * sr)
    t = np.arange(n) / sr
    # Chord roots + colour tones, one chord every 15 seconds.
    chords = [
        [110.00, 196.00, 246.94, 261.63, 329.63],   # Am9
        [87.31, 220.00, 261.63, 329.63, 349.23],   # Fmaj7
        [130.81, 164.81, 196.00, 246.94, 329.63],  # Cmaj7
        [98.00, 246.94, 293.66, 329.63, 392.00],   # G6
    ]
    sig = np.zeros(n)
    seg = n // 4
    for i, chord in enumerate(chords):
        a = i * seg
        b = min(n, a + seg + sr)  # 1 s overlap into the next chord
        env = np.ones(b - a)
        fade = int(sr * 1.0)
        env[:fade] = np.linspace(0, 1, fade) ** 2
        env[-fade:] = np.linspace(1, 0, fade) ** 2
        tt = np.arange(b - a) / sr
        for f in chord:
            sig[a:b] += 0.10 * np.sin(2 * np.pi * f * tt) * env
            sig[a:b] += 0.04 * np.sin(2 * np.pi * f * 2 * tt + 0.7) * env
    # Shimmer: pentatonic notes drifting in, 0.4 s apart, long release.
    penta = [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50]
    at = 2.0
    while at < seconds - 3:
        f = rng.choice(penta) * rng.choice([1, 1, 2])
        dur = rng.uniform(2.5, 4.5)
        a = int(at * sr)
        b = min(n, a + int(dur * sr))
        tt = np.arange(b - a) / sr
        env = np.exp(-tt * 1.1) * np.minimum(1, tt * 8)
        sig[a:b] += 0.05 * np.sin(2 * np.pi * f * tt) * env
        at += rng.uniform(1.2, 2.8)
    # Wind: brown-ish noise, very quiet, slow swell.
    noise = np.cumsum(rng_random_noise(rng, n))
    noise = noise / (np.max(np.abs(noise)) + 1e-9)
    sig += 0.012 * noise * (0.6 + 0.4 * np.sin(2 * np.pi * t / 23))
    # Fades and level.
    sig[: 2 * sr] *= np.linspace(0, 1, 2 * sr) ** 2
    sig[-4 * sr:] *= np.linspace(1, 0, 4 * sr) ** 2
    sig = sig / (np.max(np.abs(sig)) + 1e-9) * 0.72
    stereo = np.stack([sig, sig], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(path, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def rng_random_noise(rng, n):
    return np.array([rng.uniform(-1, 1) for _ in range(n)], dtype=np.float64)


# ---------------------------------------------------------------- build

def run(cmd):
    print('+', ' '.join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main():
    os.makedirs(WORK, exist_ok=True)
    rng = random.Random(SEED)
    stills = []
    for i, fn in enumerate(SCENES):
        img = fn(rng)
        img = vignette(img)
        path = os.path.join(WORK, f'scene-{i}.png')
        img.convert('RGB').save(path)
        stills.append(path)
        print(f'scene {i}: {path}', flush=True)
    audio = os.path.join(WORK, 'audio.wav')
    make_audio(audio, seconds=N_SCENES * SEG)
    print(f'audio: {audio}', flush=True)

    # Slow zoom on each still, crossfaded: 8 x 8 s minus 7 x 0.8 s = 58.4 s.
    frames = int(SEG * FPS)
    fc = []
    inputs = []
    for i, path in enumerate(stills):
        inputs += ['-i', path]
        fc.append(
            f'[{i}:v]zoompan=z=\'min(zoom+0.0006,1.08)\':d={frames}'
            f':s={W}x{H}:fps={FPS},format=yuv420p[v{i}]')
    prev = 'v0'
    for i in range(1, N_SCENES):
        off = round(SEG * i - 0.8 * i, 2)
        fc.append(
            f'[{prev}][v{i}]xfade=transition=fade:duration=0.8:'
            f'offset={off}[x{i}]')
        prev = f'x{i}'
    filt = ';'.join(fc)
    out = os.path.join(HERE, 'video.mp4')
    run(['ffmpeg', '-y'] + inputs + ['-i', audio,
         '-filter_complex', filt,
         '-map', f'[{prev}]', '-map', f'{N_SCENES}:a',
         '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
         '-pix_fmt', 'yuv420p', '-r', str(FPS),
         '-c:a', 'aac', '-b:a', '128k', '-shortest',
         '-movflags', '+faststart', out])
    print(f'video: {out} ({os.path.getsize(out)} bytes)', flush=True)


if __name__ == '__main__':
    main()

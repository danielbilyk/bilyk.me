#!/usr/bin/env python3
"""Rebuild optimized media. Requires Pillow, ffmpeg and cwebp.

Pass key prefixes to rebuild only some of it: prepare_media.py dino icon
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from PIL import Image, ImageOps, ImageSequence

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'static' / 'optimized'


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    only = tuple(sys.argv[1:])
    manifest = json.loads((OUTPUT / 'manifest.json').read_text()) if only else {}
    with tempfile.TemporaryDirectory(prefix='bilyk-media-') as directory:
        temp = Path(directory)

        def save(key, extension, command):
            if only and not key.startswith(only):
                return
            target = temp / f'{key}.{extension}'
            if callable(command):
                command(target)
            else:
                subprocess.run([*command, str(target)], check=True)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()[:12]
            name = f'{key}.{digest}.{extension}'
            shutil.copyfile(target, OUTPUT / name)
            manifest[key] = f'/static/optimized/{name}'

        def webp(key, source, width):
            save(key, 'webp', ['cwebp', '-quiet', '-q', '84', '-resize', str(width), '0', str(ROOT / source), '-o'])

        def ink(frame):
            # The dinosaurs are black lines on white. Keeping only their darkness as opacity, in 16 steps,
            # makes a lossless file several times smaller than a lossy one.
            paper = Image.alpha_composite(Image.new('RGBA', frame.size, 'white'), frame).convert('L')
            alpha = paper.point([255 - round(value / 17) * 17 for value in range(256)])
            black = Image.new('L', frame.size, 0)
            return Image.merge('RGBA', (black, black, black, alpha))

        def poster(key, source, width, drawing=False):
            def encode(target):
                with Image.open(ROOT / source) as original:
                    frame = original.convert('RGBA')
                    frame.thumbnail((width, width), Image.Resampling.LANCZOS)
                    if drawing:
                        ink(frame).save(target, 'WEBP', lossless=True, quality=100, method=6)
                    else:
                        frame.save(target, 'WEBP', quality=85, method=6)
            save(key, 'webp', encode)

        def animation(key, source, width, drawing=False):
            def encode(target):
                frames, durations = [], []
                with Image.open(ROOT / source) as original:
                    for frame in ImageSequence.Iterator(original):
                        durations.append(frame.info.get('duration', 100))
                        copy = frame.convert('RGBA')
                        copy.thumbnail((width, width), Image.Resampling.LANCZOS)
                        frames.append(ink(copy) if drawing else copy)
                frames[0].save(target, 'WEBP', save_all=True, append_images=frames[1:], duration=durations,
                               loop=0, lossless=drawing, quality=100 if drawing else 82, method=6)
            save(key, 'webp', encode)

        def tile(key, item, size):
            # Wishlist pictures come in every shape. Each becomes a square: cut from the middle, from
            # "crop" [left, top, side], or shown whole on a "mat" [colour, margin as a share of the side].
            def encode(target):
                with Image.open(ROOT / item['image'].lstrip('/')) as original:
                    picture = original.convert('RGB')
                if 'crop' in item:
                    left, top, side = item['crop']
                    picture = picture.crop((left, top, left + side, top + side))
                if 'mat' in item:
                    colour, margin = item['mat']
                    if colour == 'white':  # Studio white is rarely quite white: lift it, or its edge shows on the mat.
                        picture = picture.point([min(255, round(value * 255 / 244)) for value in range(256)] * 3)
                    inside = round(size * (1 - 2 * margin))
                    picture = ImageOps.pad(ImageOps.contain(picture, (inside, inside)), (inside, inside), color=colour)
                    picture = ImageOps.expand(picture, (size - inside) // 2, colour)
                ImageOps.fit(picture, (size, size), Image.Resampling.LANCZOS).save(target, 'WEBP', quality=82, method=6)
            save(key, 'webp', encode)

        def video(key, source, width):
            save(key, 'mp4', ['ffmpeg', '-v', 'error', '-i', str(ROOT / source), '-an', '-vf', f'scale={width}:-2', '-c:v', 'libx264', '-crf', '26', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-y'])

        for size in (120, 180):
            webp(f'dino-avatar-{size}', 'static/dino-userpic.png', size)
            webp(f'command-{size}', 'static/command.png', size)
        for size in (300, 480):
            webp(f'cv-photo-{size}', 'static/cv-photo.jpg', size)
        for name, width in [('dino-skating', 300), ('dino-neck', 397)]:
            poster(f'{name}-still', f'static/{name}.gif', width, drawing=True)
            animation(name, f'static/{name}.gif', width, drawing=True)
        poster('cv-alternate-still', 'static/cv-second-photo.gif', 480)
        video('cv-alternate', 'static/cv-second-photo.gif', 480)
        poster('hot-pie-still', 'projects/hot-pie.gif', 420)
        video('hot-pie', 'projects/hot-pie.gif', 420)
        projects = json.loads((ROOT / 'projects.json').read_text())
        for project in projects:
            if project['id'] == 'hot-pie':
                continue
            source = project['image'].lstrip('/')
            if source.startswith('https:'):
                source = 'static/sources/transponster.png'
            for size in (400, 800):
                webp(f"project-{project['id']}-{size}", source, size)
        for item in json.loads((ROOT / 'data/wishlist.json').read_text()):
            for size in (320, 480):
                tile(f"wish-{item['id']}-{size}", item, size)
        for icon in sorted((ROOT / 'static/contact').iterdir()):
            if icon.suffix in ('.png', '.webp'):
                poster(f'icon-{icon.stem}', icon.relative_to(ROOT), 84)
        # Keep the nail-art easter egg without downloading its GIF on page entry.
        poster('nails-still', 'static/contact/nails.gif', 180)
        animation('nails', 'static/contact/nails.gif', 180)
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    total = sum((ROOT / path.lstrip('/')).stat().st_size for path in manifest.values())
    print(f'Prepared {len(manifest)} media assets: {total / 1_000_000:.2f} MB total.')


if __name__ == '__main__':
    main()

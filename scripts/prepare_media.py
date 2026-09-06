#!/usr/bin/env python3
"""Rebuild optimized media. Requires Pillow, ffmpeg and cwebp."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from PIL import Image, ImageSequence

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'static' / 'optimized'


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    with tempfile.TemporaryDirectory(prefix='bilyk-media-') as directory:
        temp = Path(directory)

        def save(key, extension, command):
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

        def poster(key, source, width):
            def encode(target):
                with Image.open(ROOT / source) as original:
                    frame = original.convert('RGBA')
                    frame.thumbnail((width, width), Image.Resampling.LANCZOS)
                    frame.save(target, 'WEBP', quality=85, method=6)
            save(key, 'webp', encode)

        def animation(key, source, width):
            def encode(target):
                frames, durations = [], []
                with Image.open(ROOT / source) as original:
                    for frame in ImageSequence.Iterator(original):
                        durations.append(frame.info.get('duration', 100))
                        copy = frame.convert('RGBA')
                        copy.thumbnail((width, width), Image.Resampling.LANCZOS)
                        frames.append(copy)
                frames[0].save(target, 'WEBP', save_all=True, append_images=frames[1:],
                               duration=durations, loop=0, quality=72 if key == 'dino-skating' else 82, method=6)
            save(key, 'webp', encode)

        def video(key, source, width):
            save(key, 'mp4', ['ffmpeg', '-v', 'error', '-i', str(ROOT / source), '-an', '-vf', f'scale={width}:-2', '-c:v', 'libx264', '-crf', '26', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-y'])

        for size in (120, 180):
            webp(f'dino-avatar-{size}', 'static/dino-userpic.png', size)
            webp(f'command-{size}', 'static/command.png', size)
        for size in (300, 480):
            webp(f'cv-photo-{size}', 'static/cv-photo.jpg', size)
        for name, width in [('dino-skating', 200), ('dino-neck', 397)]:
            poster(f'{name}-still', f'static/{name}.gif', width)
            animation(name, f'static/{name}.gif', width)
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
        # Keep the nail-art easter egg without downloading its GIF on page entry.
        poster('nails-still', 'static/contact/nails.gif', 180)
        animation('nails', 'static/contact/nails.gif', 180)
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    total = sum((ROOT / path.lstrip('/')).stat().st_size for path in manifest.values())
    print(f'Prepared {len(manifest)} media assets: {total / 1_000_000:.2f} MB total.')


if __name__ == '__main__':
    main()

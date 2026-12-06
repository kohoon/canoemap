#!/usr/bin/env python3
"""Export the approved 2026-12-06 Canoemap option-2 mark at browser/app sizes."""
from pathlib import Path
from PIL import Image
import vtracer

ROOT = Path(__file__).resolve().parents[1]
source = Image.open(ROOT / 'assets/brand/canoemap-logo-option2-source.png').convert('RGB')
for name, size in [('favicon-16.png', 16), ('favicon-32.png', 32),
                   ('apple-touch-icon.png', 180), ('icon-192.png', 192), ('icon-512.png', 512)]:
    source.resize((size, size), Image.Resampling.LANCZOS).save(ROOT / name, optimize=True)
source.resize((256, 256), Image.Resampling.LANCZOS).save(ROOT / 'favicon.ico', sizes=[(16,16), (32,32), (48,48), (64,64), (256,256)])
profile = source.resize((640, 640), Image.Resampling.LANCZOS)
profile.save(ROOT / 'assets/brand/canoemap-profile-option2.png', optimize=True)
# Trace the approved mark to four solid colors for a self-contained native SVG.
config = vtracer.Config(max_colors=4, filter_speckle=16, mode='spline', path_precision=2)
vtracer.convert_file(str(ROOT / 'icon-512.png'), str(ROOT / 'pwa-icon.svg'), config)
svg = (ROOT / 'pwa-icon.svg').read_text()
(ROOT / 'tour/pwa-icon.svg').write_text(svg)
print('Exported approved logo: favicon 16/32, ICO, Apple 180, app 192/512, profile 640, traced SVG.')

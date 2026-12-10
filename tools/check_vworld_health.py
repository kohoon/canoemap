#!/usr/bin/env python3
"""Read-only VWorld production probes. No API keys or map data mutations."""
import argparse
import concurrent.futures
import datetime as dt
import json
import math
import os
from pathlib import Path
import struct
import time
import urllib.request
import zlib

BASE = 'https://xdworld.vworld.kr/2d/'
SITE = 'https://canoe.crowdbase.kr/'


def validate_image(body, layer):
    if layer == 'Satellite':
        # Reject HTTP-200 XML errors and truncated/non-tile JPEG responses.
        if not (body.startswith(b'\xff\xd8\xff') and body.endswith(b'\xff\xd9')):
            raise ValueError('위성사진 JPEG 응답이 아님 또는 잘림')
        pos = 2
        while pos + 4 <= len(body):
            if body[pos] != 255:
                break
            marker = body[pos + 1]
            pos += 2
            if marker in (0xD8, 0xD9):
                continue
            size = int.from_bytes(body[pos:pos + 2], 'big')
            if marker in (0xC0, 0xC1, 0xC2):
                if struct.unpack('>HH', body[pos + 3:pos + 7]) != (256, 256):
                    raise ValueError('위성 타일 크기 이상')
                return
            if size < 2:
                break
            pos += size
        raise ValueError('JPEG 크기를 확인할 수 없음')
    if not body.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('지명 PNG 응답이 아님')
    pos = 8
    while pos + 12 <= len(body):
        size = int.from_bytes(body[pos:pos + 4], 'big')
        chunk = body[pos + 4:pos + 8 + size]
        crc = body[pos + 8 + size:pos + 12 + size]
        if len(crc) != 4 or zlib.crc32(chunk) != int.from_bytes(crc, 'big'):
            raise ValueError('PNG 손상')
        if chunk[:4] == b'IHDR' and struct.unpack('>II', chunk[4:12]) != (256, 256):
            raise ValueError('지명 타일 크기 이상')
        if chunk[:4] == b'IEND':
            return  # Fully transparent Hybrid tiles are valid.
        pos += size + 12
    raise ValueError('PNG 응답 잘림')


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'CanoeMap-Health/1.0', 'Referer': SITE})
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.read(6_000_000)


def check(name, url, layer=None):
    for attempt in range(3):
        try:
            body = fetch(url)
            if layer:
                validate_image(body, layer)
            else:
                html = body.decode('utf-8')
                for endpoint in ('Satellite/service/{z}/{x}/{y}.jpeg', 'Hybrid/service/{z}/{x}/{y}.png'):
                    if BASE + endpoint not in html:
                        raise ValueError('운영 지도 타일 연결 설정 이상')
                if 'api.vworld.kr/req/wmts' in html:
                    raise ValueError('만료 가능 인증키 WMTS 연결 재도입')
            return {'name': name, 'ok': True}
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    return {'name': name, 'ok': False, 'error': error}


def probes(site_only=False):
    jobs = [('운영 지도', SITE, None)]
    for place, lat, lon, zoom in [('충주호', 36.9314, 128.0413, 17), ('서울', 37.55, 126.97, 12), ('소양호', 37.94, 127.86, 19)]:
        n = 2 ** zoom
        x = int((lon + 180) / 360 * n)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        for layer, ext in [('Satellite', 'jpeg'), ('Hybrid', 'png')]:
            jobs.append((f'{place} {layer} z{zoom}', f'{BASE}{layer}/service/{zoom}/{x}/{y}.{ext}', layer))
    if site_only:
        jobs = jobs[:1]
    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
        return list(pool.map(lambda job: check(*job), jobs))


def transition(previous, failures):
    fingerprint = sorted(item['name'] for item in failures)
    old = previous.get('failures', [])
    return 'incident' if fingerprint and fingerprint != old else 'recovered' if old and not fingerprint else 'unchanged'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path)
    parser.add_argument('--site-only', action='store_true', help='Check production configuration only; overseas runners cannot reach VWorld tiles reliably')
    args = parser.parse_args()
    results = probes(site_only=args.site_only)
    failures = [item for item in results if not item['ok']]
    previous = {}
    if args.state and args.state.exists():
        previous = json.loads(args.state.read_text())
    result = {'checked_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'ok': not failures,
              'event': transition(previous, failures), 'failures': sorted(item['name'] for item in failures), 'checks': results}
    if args.state:
        args.state.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.state.with_suffix('.tmp')
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        os.replace(temporary, args.state)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())

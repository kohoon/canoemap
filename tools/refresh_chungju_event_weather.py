#!/usr/bin/env python3
"""Refresh dated, source-labelled forecasts for the January Chungju camp dates."""
import argparse
from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'review/chungju-camp/weather.json'
KST = ZoneInfo('Asia/Seoul')
LAT, LNG = 36.9313956, 128.0413298
END = date(2027, 1, 17)
EVENTS = [
    {'id': 'primary', 'label': '잠정 행사 일정', 'dates': ['2027-01-09', '2027-01-10']},
    {'id': 'backup', 'label': '예비 일정', 'dates': ['2027-01-16', '2027-01-17']},
]
MODELS = {'gfs_seamless': '미국 GFS', 'ecmwf_ifs025': '유럽 ECMWF'}
FIELDS = ['temperature_2m_min', 'temperature_2m_max', 'precipitation_sum',
          'snowfall_sum', 'wind_speed_10m_max', 'wind_gusts_10m_max']


def fetch_json(url):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'CanoeMap event weather/1.0'}), timeout=30) as r:
                data = json.load(r)
            if data.get('error'):
                raise ValueError(data.get('reason', 'Provider error'))
            return data
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def number(value):
    return round(value, 1) if isinstance(value, (int, float)) and math.isfinite(value) else None


def at(block, key, index):
    values = block.get(key, [])
    return number(values[index]) if index < len(values) else None


def daily_rows(payload, dates):
    """Missing final-day/model values stay missing, never become calm/dry zeros."""
    block = payload.get('daily', {})
    times = block.get('time', [])
    result = []
    for day in dates:
        models = []
        if day in times:
            i = times.index(day)
            for model, label in MODELS.items():
                values = {f: at(block, f + '_' + model, i) for f in FIELDS}
                # A few isolated values beyond the model horizon do not form a daily forecast.
                if any(values[f] is None for f in FIELDS[:3]):
                    continue
                models.append({'model': model, 'label': label, **values})
        result.append({'date': day, 'models': models})
    return result


def week_for(payload, day):
    block = payload.get('weekly', {})
    for i, start in enumerate(block.get('time', [])):
        if date.fromisoformat(start) <= date.fromisoformat(day) < date.fromisoformat(start) + timedelta(days=7):
            values = {f: at(block, f, i) for f in ['temperature_2m_mean', 'temperature_2m_anomaly',
                                                 'precipitation_mean', 'precipitation_anomaly']}
            if any(v is None for v in values.values()):
                return None
            return {'start': start, 'end': str(date.fromisoformat(start) + timedelta(days=6)), **values}
    return None


def build_event(event, daily, seasonal):
    rows = daily_rows(daily, event['dates'])
    week = week_for(seasonal, event['dates'][0])
    if all(row['models'] for row in rows):
        stage = 'daily'
    elif any(row['models'] for row in rows):
        stage = 'partial'
    elif week:
        stage = 'weekly'
    else:
        stage = 'unavailable'
    return {**event, 'stage': stage, 'daily': rows, 'weekly': week}


def change_messages(old, events):
    if not old:
        return ['일기예보 추적 시작']
    previous = {e['id']: e for e in old.get('events', [])}
    messages = []
    labels = {'temperature_2m_min': '최저기온', 'temperature_2m_max': '최고기온',
              'precipitation_sum': '강수량', 'snowfall_sum': '적설량',
              'wind_speed_10m_max': '최대 풍속', 'wind_gusts_10m_max': '최대 돌풍'}
    units = {'temperature_2m_min': '℃', 'temperature_2m_max': '℃',
             'precipitation_sum': 'mm', 'snowfall_sum': 'cm',
             'wind_speed_10m_max': 'm/s', 'wind_gusts_10m_max': 'm/s'}
    stages = {'daily': '날짜별 예보', 'partial': '일부 날짜 예보', 'weekly': '주간 장기 전망', 'unavailable': '예보 미제공'}
    for event in events:
        prior = previous.get(event['id'])
        if not prior:
            messages.append(event['label'] + ' 추적 시작')
            continue
        if event['stage'] != prior.get('stage'):
            messages.append(f"{event['label']}: {stages.get(prior.get('stage'), '미제공')} → {stages[event['stage']]}")
        if event['stage'] in ('daily', 'partial'):
            prior_days = {r['date']: r for r in prior.get('daily', [])}
            for row in event['daily']:
                prior_models = {m['model']: m for m in prior_days.get(row['date'], {}).get('models', [])}
                for model in row['models']:
                    before = prior_models.get(model['model'])
                    if not before:
                        messages.append(f"{row['date']} {model['label']} 날짜별 예보 제공 시작")
                        continue
                    for field, label in labels.items():
                        a, b = before.get(field), model.get(field)
                        if a != b:
                            fmt = lambda v: '미제공' if v is None else f'{v:g}{units[field]}'
                            messages.append(f"{row['date']} {model['label']} {label}: {fmt(a)} → {fmt(b)}")
        elif event.get('weekly') != prior.get('weekly'):
            before, after = prior.get('weekly'), event.get('weekly')
            if before and after:
                for field, label, unit in [('temperature_2m_mean', '주간 평균기온', '℃'),
                                           ('temperature_2m_anomaly', '모델평년 대비 기온', '℃'),
                                           ('precipitation_mean', '주간 강수량', 'mm')]:
                    if before.get(field) != after.get(field):
                        messages.append(f"{event['label']} {label}: {before[field]:g}{unit} → {after[field]:g}{unit}")
            else:
                messages.append(event['label'] + ': 행사 주간 장기 전망 제공 범위 변경')
    return messages


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-schedule', action='store_true')
    args = parser.parse_args()
    now = datetime.now(KST)
    active = now.date() <= END
    # Allow a delayed scheduler run instead of requiring an exact wall-clock hour.
    due = active and (now.date() >= date(2027, 1, 2) or 6 <= now.hour < 12 or 18 <= now.hour < 24)
    if args.check_schedule:
        print('true' if due else 'false')
        return
    if not active:
        print('Event weather tracking ended on 2027-01-17; existing snapshots retained.')
        return
    daily_params = dict(latitude=LAT, longitude=LNG, timezone='Asia/Seoul', forecast_days=16,
                        models=','.join(MODELS), daily=','.join(FIELDS), wind_speed_unit='ms')
    weekly_params = dict(latitude=LAT, longitude=LNG, timezone='Asia/Seoul', forecast_days=46,
                         models='ecmwf_ec46_ensemble_mean',
                         weekly='temperature_2m_mean,temperature_2m_anomaly,precipitation_mean,precipitation_anomaly')
    daily_url = 'https://api.open-meteo.com/v1/forecast?' + urlencode(daily_params)
    weekly_url = 'https://seasonal-api.open-meteo.com/v1/seasonal?' + urlencode(weekly_params)
    daily, weekly = fetch_json(daily_url), fetch_json(weekly_url)
    if daily.get('timezone') != 'Asia/Seoul' or weekly.get('timezone') != 'Asia/Seoul':
        raise ValueError('Unexpected forecast timezone')
    old = json.loads(DEST.read_text()) if DEST.exists() else None
    previous = {e['id']: e for e in (old or {}).get('events', [])}
    stamp = now.isoformat(timespec='seconds')
    events = []
    for event in EVENTS:
        if date.fromisoformat(event['dates'][-1]) < now.date() and event['id'] in previous:
            events.append({**previous[event['id']], 'elapsed': True})
        else:
            events.append({**build_event(event, daily, weekly), 'checked_at': stamp})
    if any(e['stage'] == 'unavailable' for e in events):
        raise ValueError('Target event has no complete daily or weekly data; keeping last valid snapshot')
    messages = change_messages(old, events)
    history = (old or {}).get('history', [])
    if messages:
        history = [{'checked_at': stamp, 'changes': messages}, *history][:200]
    result = {'schema': 1, 'checked_at': stamp, 'tracking_until': str(END),
              'location': {'name': '푸들섬(악어섬) 제보 좌표', 'latitude': LAT, 'longitude': LNG},
              'events': events, 'sources': {
                  'daily': {'url': daily_url, 'label': 'GFS·ECMWF 날짜별 모델',
                            'grid': {k: daily.get(k) for k in ['latitude', 'longitude', 'elevation']}},
                  'weekly': {'url': weekly_url, 'label': 'ECMWF EC46 주간 앙상블 평균',
                             'grid': {k: weekly.get(k) for k in ['latitude', 'longitude', 'elevation']}},
              }, 'history': history}
    # Successful validation precedes atomic replacement. A failed fetch never updates the timestamp.
    temp = DEST.with_suffix('.tmp')
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    temp.replace(DEST)
    print(f"Updated {DEST.relative_to(ROOT)} at {stamp}: " + ', '.join(e['stage'] for e in events))


if __name__ == '__main__':
    main()

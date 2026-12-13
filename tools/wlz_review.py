"""Apply reviewed legal attributes without regenerating approximate boundaries."""
import json
from pathlib import Path


def apply_review(collection, data_dir=None):
    data_dir = Path(data_dir) if data_dir else Path(__file__).resolve().parents[1] / 'data'
    path = data_dir / 'wlz_review_overrides.json'
    patches = json.loads(path.read_text(encoding='utf-8'))['patches']
    for feature in collection['features']:
        props = feature.setdefault('properties', {})
        patch = patches.get(props.get('name'))
        if patch:
            props.update(patch)
    return collection

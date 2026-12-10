#!/usr/bin/env python3
"""Rebuild lake/station footprints from the local OSM water tiles and audited IDs."""
import hashlib
import json
from pathlib import Path
from shapely.geometry import Polygon, mapping
from shapely.ops import unary_union
ROOT=Path(__file__).resolve().parent.parent


def main():
    source=json.loads((ROOT/'data/waterlevel-lake-sources.json').read_text())
    owners={}
    for record in source['sources']:
        for ref in record['sourceIds']:
            kind,number=ref.split('/');owners.setdefault(2*int(number)+(kind=='relation'),[]).append(record['cd'])
    parts={r['cd']:{} for r in source['sources']}
    for filename in (ROOT/'water_tiles').glob('*.json'):
        if filename.name=='manifest.json':continue
        for poly in json.loads(filename.read_text()).get('polygons',[]):
            if poly['id'] not in owners:continue
            key=hashlib.sha1(json.dumps(poly['outer']).encode()).hexdigest()
            shape=Polygon([(p[1],p[0]) for p in poly['outer']], [[(p[1],p[0]) for p in ring] for ring in poly.get('inner',[])])
            if not shape.is_valid:shape=shape.buffer(0)
            for cd in owners[poly['id']]:parts[cd][key]=shape
    features=[]
    for record in source['sources']:
        if not parts[record['cd']]:raise ValueError('missing source footprint: '+record['lake'])
        shape=unary_union(list(parts[record['cd']].values())).simplify(.00006,preserve_topology=True)
        features.append({'type':'Feature','properties':record,'geometry':mapping(shape)})
    result={'type':'FeatureCollection','metadata':{'checkedAt':source['checkedAt'],'nearShoreMeters':300,'source':'OSM water tiles and audited named source IDs','excluded':['군남홍수조절지','한탄강댐 저수지: permanent lake footprint not established']},'features':features}
    (ROOT/'assets/waterlevel-lakes.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')))
    print('Lake/station footprints:',len(features))


if __name__=='__main__':main()

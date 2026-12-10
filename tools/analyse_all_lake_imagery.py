#!/usr/bin/env python3
"""Resumable full z16 lake-and-shore coverage scan, rather than selected POIs."""
import argparse
import concurrent.futures
import datetime as dt
import fcntl
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
import urllib.parse
import urllib.request

HOME=Path.home()/'.local/share/canoemap-imagery'
ROOT=Path(__file__).resolve().parent.parent
BATCH=HOME/'full-lake-analysis-20261210'
DB=BATCH/'analysis.sqlite3'
STATUS=BATCH/'progress.json'


def connection():
    BATCH.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS regions (tile TEXT PRIMARY KEY, ordinal INTEGER, payload TEXT, attempts INTEGER DEFAULT 0, result TEXT, published INTEGER DEFAULT 0)')
    return db


def plan(catalog):
    from shapely.geometry import shape,box,Point
    from shapely.ops import transform
    from shapely.prepared import prep
    from pyproj import Transformer
    forward=Transformer.from_crs(4326,5179,always_xy=True).transform
    inverse=Transformer.from_crs(5179,4326,always_xy=True).transform
    z=16;n=2**z
    def tile(lon,lat):return int((lon+180)/360*n),int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n)
    def lon(x):return x/n*360-180
    def lat(y):return math.degrees(math.atan(math.sinh(math.pi*(1-2*y/n))))
    regions={};per_lake={}
    for f in json.loads(Path(catalog).read_text())['features']:
        name=f['properties']['lake'];water=shape(f['geometry']);tm=transform(forward,water)
        geometry=transform(inverse,tm.buffer(300));shore=transform(inverse,tm.boundary.buffer(80));prepared=prep(geometry)
        w,s,e,no=geometry.bounds;x0,y0=tile(w,no);x1,y1=tile(e,s);rows=[]
        for x in range(x0,x1+1):
            for y in range(y0,y1+1):
                cell=box(lon(x),lat(y+1),lon(x+1),lat(y))
                if not prepared.intersects(cell):continue
                key=f'{z}:{x}:{y}'
                if key in regions:regions[key]['lakes'].append(f['properties']);continue
                chosen=cell.intersection(shore)
                if chosen.is_empty:chosen=cell.intersection(geometry)
                point=chosen.representative_point()
                # Stay inside this exact tile after API coordinate quantization.
                px=round(min(lon(x+1)-.00011,max(lon(x)+.00011,point.x)),4)
                py=round(min(lat(y)-.00011,max(lat(y+1)+.00011,point.y)),4)
                row={'tile':key,'lat':py,'lng':px,'z':z,'cacheTiles':True,'lakes':[f['properties']]}
                regions[key]=row;rows.append(row)
        per_lake[name]=rows
    # First cover every lake and its major branches, then process remaining cells
    # in geographic order to reuse original aerial images and descriptors.
    order=[];seen=set()
    for step in range(8):
        for name,rows in per_lake.items():
            if not rows:continue
            row=rows[min(len(rows)-1,int(step*len(rows)/8))]
            if row['tile'] not in seen:order.append(row);seen.add(row['tile'])
    for row in regions.values():
        if row['tile'] not in seen:order.append(row);seen.add(row['tile'])
    db=connection()
    for i,row in enumerate(order):db.execute('INSERT OR IGNORE INTO regions(tile,ordinal,payload) VALUES(?,?,?)',(row['tile'],i,json.dumps(row,ensure_ascii=False)))
    db.commit();db.close()
    manifest={'createdAt':dt.datetime.now(dt.timezone.utc).isoformat(),'zoom':16,'shoreBufferMeters':300,'totalRegions':len(order),'lakeCount':len(per_lake),'perLake':{name:sum(name in [p['lake'] for p in r['lakes']] for r in regions.values()) for name in per_lake},'method':'Every intersecting z16 tile, with one analysis point per tile; no assumption of one capture date per lake.'}
    (BATCH/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False),flush=True)


def summary(db):
    counts={'matched':0,'unresolved':0,'failed':0,'reused':0};lakes={};total=0;processed=0;published=0;retry_pending=0;esri_matched=0;esri_failed=0
    for payload,result,pub,attempts in db.execute('SELECT payload,result,published,attempts FROM regions'):
        row=json.loads(payload);total+=1;record=json.loads(result) if result else None
        done=record is not None
        if done:
            processed+=1;counts[record['vworld']['status']]+=1
            esri_matched+=int(record['esri']['status']=='matched');esri_failed+=int(record['esri']['status']=='failed')
            if attempts<3 and (record['vworld']['status']=='failed' or record['esri']['status']=='failed'):retry_pending+=1
        if pub:published+=1
        for lake in row['lakes']:
            r=lakes.setdefault(lake['lake'],{'lake':lake['lake'],'total':0,'processed':0,'matched':0})
            r['total']+=1;r['processed']+=int(done);r['matched']+=int(bool(record and record['vworld']['status']=='matched'))
    state={'status':'complete' if processed==total and published==total and retry_pending==0 else 'running','checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'total':total,'processed':processed,'matched':counts['matched'],'additionalReview':counts['unresolved'],'failed':counts['failed'],'published':published,'esriMatched':esri_matched,'esriFailed':esri_failed,'retryPending':retry_pending,'lakes':list(lakes.values())}
    tmp=STATUS.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n');tmp.replace(STATUS)
    return state


def module():
    file=Path(__file__).with_name('process_imagery_dates.py')
    spec=importlib.util.spec_from_file_location('image_processor',file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m


class Survey:
    def __init__(self,m):
        import threading
        self.m=m;self.water_key=None;self.station_cache={};self.lock=threading.Lock()
        try:
            req=urllib.request.Request('https://canoe.crowdbase.kr/',headers={'User-Agent':'Mozilla/5.0 (compatible; CanoeMapImagery/1.0)'})
            html=urllib.request.urlopen(req,timeout=25).read().decode()
            found=re.search(r'const HRFCO_KEY\s*=\s*"([^"]+)"',html)
            self.water_key=found[1] if found else None
        except Exception:pass

    def water(self,cd,date=None):
        if not self.water_key:return None
        cache_key=(cd,date)
        with self.lock:
            old=self.station_cache.get(cache_key)
        if old and time.time()-old[0]<(86400 if date else 600):return old[1]
        suffix=f'1D/{cd}/{date}/{date}.json' if date else f'10M/{cd}.json'
        try:
            raw=json.loads(self.m.get('https://api.hrfco.go.kr/'+self.water_key+'/dam/list/'+suffix,cache=bool(date)))
            row=next((r for r in raw.get('content',[]) if not date or r.get('ymdhm')==date),None)
            value=float(row['swl']) if row and str(row.get('swl','')).strip() else None
            out={'time':row['ymdhm'],'level':value} if value is not None and value>0 else None
            if out and not date:
                try:
                    observed=dt.datetime.strptime(out['time'],'%Y%m%d%H%M').replace(tzinfo=dt.timezone(dt.timedelta(hours=9)))
                    age=(dt.datetime.now(dt.timezone.utc)-observed).total_seconds();out['fresh']=-600<=age<=5400
                except ValueError:out['fresh']=False
        except Exception:out=None
        with self.lock:self.station_cache[cache_key]=(time.time(),out)
        return out

    def esri(self,point):
        q=urllib.parse.urlencode({'f':'json','geometry':f"{point['lng']},{point['lat']}",'geometryType':'esriGeometryPoint','inSR':'4326','spatialRel':'esriSpatialRelIntersects','outFields':'SRC_DATE,MinMapLevel,MaxMapLevel,DrawOrder','returnGeometry':'false'})
        j=json.loads(self.m.get('https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/4/query?'+q,cache=True,max_age=86400))
        if j.get('error'):raise ValueError('Esri metadata unavailable')
        rows=[r['attributes'] for r in j.get('features',[]) if int(r['attributes']['MinMapLevel'])<=16<=int(r['attributes']['MaxMapLevel'])]
        rows.sort(key=lambda x:int(x.get('DrawOrder') or 0),reverse=True)
        value=rows[0].get('SRC_DATE') if rows else None
        date=str(value) if value else None
        if date:
            try:dt.datetime.strptime(date,'%Y%m%d')
            except ValueError:date=None
        return {'status':'matched' if date else 'unresolved','date':date,'confidence':'provider_metadata'}

    def analyse(self,row):
        started=time.monotonic()
        try:esri=self.esri(row)
        except Exception:esri={'status':'failed','date':None}
        try:vw=self.m.analyse(row)
        except Exception as exc:vw={'status':'failed','reason':'source_unavailable','errorType':type(exc).__name__}
        water=[]
        for lake in row['lakes']:
            cd=lake['cd'];water.append({'lake':lake['lake'],'station':cd,'current':self.water(cd),'esriDay':self.water(cd,esri['date']) if esri.get('date') else None,'vworldDay':self.water(cd,vw['date']) if vw.get('date') else None})
        return {'checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'point':{k:row[k] for k in ['lat','lng','z']},'tile':row['tile'],'esri':esri,'vworld':vw,'water':water,'elapsedSeconds':round(time.monotonic()-started,2)}


def publish(m,row,record):
    p=record['point'];point_id=f"{p['z']}:{p['lat']:.4f}:{p['lng']:.4f}"
    return m.processor_api('POST',{'batch':True,'point':p,'id':point_id,'result':record['vworld']})


def run(limit,workers):
    if not DB.exists():raise SystemExit('Run --plan with the lake catalogue first')
    with (BATCH/'running.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        db=connection();m=module();survey=Survey(m)
        # Publish any successfully analysed records left by a prior API outage.
        for key,payload,result in db.execute('SELECT tile,payload,result FROM regions WHERE result IS NOT NULL AND published=0 LIMIT 10').fetchall():
            try:publish(m,json.loads(payload),json.loads(result));db.execute('UPDATE regions SET published=1 WHERE tile=?',(key,));db.commit()
            except Exception:break
        rows=db.execute("SELECT tile,payload FROM regions WHERE result IS NULL OR (attempts<3 AND (json_extract(result,'$.vworld.status')='failed' OR json_extract(result,'$.esri.status')='failed')) ORDER BY (result IS NOT NULL),ordinal LIMIT ?",(limit,)).fetchall()
        last_status=0
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            iterator=iter(rows);pending={}
            def submit():
                try:key,payload=next(iterator)
                except StopIteration:return False
                row=json.loads(payload);pending[pool.submit(survey.analyse,row)]=(key,row);return True
            for _ in range(workers):submit()
            while pending:
                done,_=concurrent.futures.wait(pending,timeout=30,return_when=concurrent.futures.FIRST_COMPLETED)
                for future in done:
                    key,row=pending.pop(future)
                    try:record=future.result()
                    except Exception as exc:record={'point':{k:row[k] for k in ['lat','lng','z']},'tile':key,'esri':{'status':'failed'},'vworld':{'status':'failed','reason':'source_unavailable'},'errorType':type(exc).__name__}
                    db.execute('UPDATE regions SET attempts=attempts+1,result=?,published=0 WHERE tile=?',(json.dumps(record,ensure_ascii=False),key));db.commit()
                    try:publish(m,row,record);db.execute('UPDATE regions SET published=1 WHERE tile=?',(key,));db.commit()
                    except Exception as exc:print('Publish pending:',type(exc).__name__,flush=True)
                    print(json.dumps({'tile':key,'lakes':[p['lake'] for p in row['lakes']],'esri':record['esri'].get('date'),'vworld':record['vworld'].get('date'),'status':record['vworld']['status']},ensure_ascii=False),flush=True)
                    submit()
                if time.monotonic()-last_status>30:
                    state=summary(db)
                    try:m.processor_api('POST',state,path='/imagery-analysis-status')
                    except Exception as exc:print('Status publish pending:',type(exc).__name__,flush=True)
                    last_status=time.monotonic()
        state=summary(db)
        try:m.processor_api('POST',state,path='/imagery-analysis-status')
        except Exception:pass
        print(json.dumps(state,ensure_ascii=False),flush=True)
        if state['status']=='complete':
            export=BATCH/'results.jsonl'
            with export.open('w') as out:
                for payload,result in db.execute('SELECT payload,result FROM regions ORDER BY ordinal'):out.write(json.dumps({'region':json.loads(payload),'analysis':json.loads(result)},ensure_ascii=False)+'\n')
        db.close()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--plan',type=Path);parser.add_argument('--limit',type=int,default=40);parser.add_argument('--workers',type=int,default=2);args=parser.parse_args()
    if args.plan:plan(args.plan)
    else:
        if STATUS.exists() and json.loads(STATUS.read_text()).get('status')=='complete':return
        run(args.limit,max(1,min(2,args.workers)))


if __name__=='__main__':main()

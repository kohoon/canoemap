#!/usr/bin/env python3
"""Match requested VWorld imagery to dated NGII source photographs in Korea.
No year-only fallback: dates require local image-feature evidence.
"""
import argparse
import concurrent.futures
import datetime as dt
import fcntl
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import time
import threading
import uuid
from collections import OrderedDict
import urllib.parse
import urllib.request

import cv2
import numpy as np
from PIL import Image
from pyproj import Transformer
from shapely import wkb
from shapely.geometry import Point

BASE='https://mycanoe-map.kohoon0140.workers.dev'
CACHE=Path.home()/'.local/share/canoemap-imagery/cache'
SECRET=Path.home()/'.local/share/canoemap-imagery/processor-key'
cv2.setNumThreads(2)
_FEATURES=OrderedDict()
_FEATURE_LOCK=threading.Lock()
TO_TM=Transformer.from_crs(4326,5179,always_xy=True)
Image.MAX_IMAGE_PIXELS=150_000_000


def get(url,post=None,cache=True,max_age=7*86400):
    CACHE.mkdir(parents=True,exist_ok=True)
    target=CACHE/(hashlib.sha256((url+str(post)).encode()).hexdigest()+'.bin')
    if cache and target.exists() and time.time()-target.stat().st_mtime<max_age:
        return target.read_bytes()
    headers={'User-Agent':'CanoeMap imagery date verification/1.0','Referer':'https://map.ngii.go.kr/'}
    data=None if post is None else urllib.parse.urlencode(post).encode()
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers),timeout=25) as r:
                body=r.read(50_000_001)
            if len(body)>50_000_000:raise ValueError('source image too large')
            if 'airImage.do' in url or '/Satellite/service/' in url:
                if not (body.startswith(b'\xff\xd8\xff') or body.startswith(b'\x89PNG\r\n\x1a\n')):raise ValueError('source did not return imagery')
            elif 'Query.do' in url and 'MetaQuery.do' not in url:
                if not isinstance(json.loads(body),dict):raise ValueError('invalid source catalogue')
            elif 'airMetaQuery.do' in url and '촬영일자' not in body.decode('utf-8'):
                raise ValueError('source metadata unavailable')
            if cache:
                tmp=target.with_name(target.name+'.'+uuid.uuid4().hex+'.tmp');tmp.write_bytes(body);tmp.replace(target)
            return body
        except Exception:
            if attempt==2:raise
            time.sleep(1+attempt)


def image(body):
    im=Image.open(io.BytesIO(body));im.draft('RGB',(1800,1800));im.thumbnail((1800,1800))
    return cv2.cvtColor(np.asarray(im.convert('RGB')),cv2.COLOR_RGB2BGR)


def fingerprints_and_patch(job):
    z=job['z'];n=2**z;gx=(job['lng']+180)/360*n;gy=(1-math.asinh(math.tan(math.radians(job['lat'])))/math.pi)/2*n
    x,y=math.floor(gx),math.floor(gy)
    patch=np.zeros((768,768,3),dtype=np.uint8);fingerprints=[]
    def tile(offset):
        dx,dy=offset;url=f'https://xdworld.vworld.kr/2d/Satellite/service/{z}/{x+dx}/{y+dy}.jpeg'
        body=get(url,cache=job.get('cacheTiles',False),max_age=3600);im=cv2.imdecode(np.frombuffer(body,np.uint8),cv2.IMREAD_COLOR)
        if im is None or im.shape[:2]!=(256,256):raise ValueError('invalid VWorld imagery')
        return dx,dy,url,body,im
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for dx,dy,url,body,im in pool.map(tile,[(i,j) for i in [-1,0,1] for j in [-1,0,1]]):
            patch[(dy+1)*256:(dy+2)*256,(dx+1)*256:(dx+2)*256]=im
            fingerprints.append({'url':url,'sha256':hashlib.sha256(body).hexdigest()})
    return patch,fingerprints,((gx-x+1)*256,(gy-y+1)*256)


def match_features(ref_k,ref_d,source,selected):
    sift=cv2.SIFT_create(nfeatures=8000)
    digest=hashlib.sha256(source.tobytes()).hexdigest()
    with _FEATURE_LOCK:
        cached=_FEATURES.get(digest)
    if cached is None:
        cached=sift.detectAndCompute(cv2.cvtColor(source,cv2.COLOR_BGR2GRAY),None)
        with _FEATURE_LOCK:
            _FEATURES[digest]=cached
            while len(_FEATURES)>32:_FEATURES.popitem(last=False)
    k,d=cached
    if d is None or ref_d is None:return 0,0,[]
    pairs=cv2.BFMatcher().knnMatch(d,ref_d,k=2)
    good=[pair[0] for pair in pairs if len(pair)==2 and pair[0].distance<.65*pair[1].distance]
    if len(good)<8:return 0,0,[]
    src=np.float32([k[m.queryIdx].pt for m in good]);dst=np.float32([ref_k[m.trainIdx].pt for m in good])
    _,mask=cv2.findHomography(src,dst,cv2.RANSAC,3)
    if mask is None:return 0,0,[]
    pts=dst[mask.ravel().astype(bool)]
    near=int((np.linalg.norm(pts-np.array(selected),axis=1)<=180).sum())
    hull=cv2.convexHull(pts).reshape(-1,2).tolist() if len(pts)>=3 else []
    return len(pts),near,hull


def source_meta(item):
    layer=item['zoneCode'].replace('A','')+item['phCourse'].zfill(4)+item['phNum'].zfill(4)
    params={'objid':int(item['objectid']),'layer':layer,**{k:item[k] for k in ['minx','miny','maxx','maxy']}}
    url='https://map.ngii.go.kr/ms/map/airMetaQuery.do?'+urllib.parse.urlencode(params)
    text=get(url,post={}).decode('utf-8')
    plain=re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',text))
    m=re.search(r'촬영일자\s+(\d{4})-(\d{2})-(\d{2})',plain)
    if not m:return None
    date=''.join(m.groups())
    if dt.datetime.strptime(date,'%Y%m%d').date()>dt.datetime.now().date():return None
    return date,url,layer


def analyse(job):
    patch,fps,selected=fingerprints_and_patch(job)
    sift=cv2.SIFT_create(nfeatures=8000);rk,rd=sift.detectAndCompute(cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY),None)
    if rd is None or len(rk)<35:return {'status':'unresolved','reason':'low_texture'}
    x,y=TO_TM.transform(job['lng'],job['lat'])
    params={'minx':x-80,'miny':y-80,'maxx':x+80,'maxy':y+80,'sYear':2000,'eYear':dt.datetime.now().year}
    ortho=json.loads(get('https://map.ngii.go.kr/ms/map/pictureQuery.do',post=params)).get('items',[])
    ranked=[]
    for item in sorted(ortho,key=lambda a:a['zoneYy'],reverse=True)[:10]:
        try:
            layer=item['zoneCode']+item['map5000Nu'];q={'file_nam':layer,'air_type':'ort','zone_code':item['zoneCode']}
            im=image(get('https://map.ngii.go.kr/search/airImage.do?'+urllib.parse.urlencode(q)))
            count,near,hull=match_features(rk,rd,im,selected)
            ranked.append((count,near,item['zoneYy']))
        except Exception:continue
    if ortho and not ranked:return {'status':'failed','reason':'source_unavailable'}
    ranked.sort(reverse=True)
    years={r[2] for r in ranked[:2] if r[0]>=15}
    if not years:return {'status':'unresolved','reason':'source_not_matched'}
    air=json.loads(get('https://map.ngii.go.kr/ms/map/airQuery.do',post=params)).get('items',[])
    candidates=[]
    for a in air:
        if a.get('zoneYy') not in years:continue
        try:
            if not wkb.loads(bytes.fromhex(a['geom'])).covers(Point(x,y)):continue
            meta=source_meta(a)
            if meta:
                distance=math.hypot((a['minx']+a['maxx'])/2-x,(a['miny']+a['maxy'])/2-y)
                candidates.append((distance,a,meta))
        except Exception:continue
    # Two nearest overlapping originals per capture day, so repeated flight strips
    # do not crowd out a different date in the same orthophoto production year.
    groups={}
    for distance,a,meta in sorted(candidates,key=lambda v:v[0]):groups.setdefault(meta[0],[]).append((a,meta))
    matches=[]
    for group in groups.values():
        for a,meta in group[:2]:
            try:
                date,url,layer=meta;q={'file_nam':layer,'air_type':'air','zone_code':a['zoneCode'],'ph_course':a['phCourse'],'ph_num':a['phNum']}
                im=image(get('https://map.ngii.go.kr/search/airImage.do?'+urllib.parse.urlencode(q)))
                count,near,hull=match_features(rk,rd,im,selected)
                matches.append({'date':date,'inliers':count,'nearInliers':near,'pixelHull':hull,'originalPhoto':layer,'metadataUrl':url})
            except Exception:continue
    matches.sort(key=lambda r:(r['nearInliers'],r['inliers']),reverse=True)
    if not matches:return {'status':'failed','reason':'source_unavailable'} if candidates else {'status':'unresolved','reason':'original_records_unavailable','productionYear':ranked[0][2]}
    best=matches[0]
    runner=max((r['nearInliers'] for r in matches if r['date']!=best['date']),default=0)
    if best['inliers']<30 or best['nearInliers']<8 or (runner and best['nearInliers']<runner*1.5):
        return {'status':'unresolved','reason':'source_not_matched'}
    hull=best.pop('pixelHull',[])
    n=2**job['z'];tx=math.floor((job['lng']+180)/360*n);ty=math.floor((1-math.asinh(math.tan(math.radians(job['lat'])))/math.pi)/2*n)
    coverage=[]
    for px,py in hull:
        lon=((tx-1)*256+px)/(n*256)*360-180
        lat=math.degrees(math.atan(math.sinh(math.pi*(1-2*((ty-1)*256+py)/(n*256)))))
        coverage.append([round(lon,7),round(lat,7)])
    if coverage:coverage.append(coverage[0])
    return {'status':'matched',**best,'fingerprints':fps,'coverage':coverage}


def processor_api(method,body=None,path='/imagery-date-jobs'):
    key=SECRET.read_text().strip()
    req=urllib.request.Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,method=method,headers={'X-Imagery-Processor-Key':key,'Content-Type':'application/json','User-Agent':'Mozilla/5.0 (compatible; CanoeMapImagery/1.0)'})
    with urllib.request.urlopen(req,timeout=25) as r:return json.load(r)


def prune_cache():
    files=sorted(CACHE.glob('*.bin'),key=lambda p:p.stat().st_mtime)
    total=sum(p.stat().st_size for p in files)
    if total>2_000_000_000:
        for p in files:
            size=p.stat().st_size;p.unlink();total-=size
            if total<1_500_000_000:break


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--point',nargs=2,type=float);parser.add_argument('--limit',type=int,default=2);args=parser.parse_args()
    CACHE.mkdir(parents=True,exist_ok=True)
    prune_cache()
    with (CACHE.parent/'running.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        jobs=[{'lat':args.point[0],'lng':args.point[1],'z':16}] if args.point else processor_api('GET')['jobs'][:args.limit]
        outcomes=[]
        for job in jobs:
            started=time.monotonic()
            try:result=analyse(job)
            except Exception as exc:result={'status':'failed','reason':'source_unavailable'};print('source check failed:',type(exc).__name__,flush=True)
            if not args.point:processor_api('POST',{'id':job['id'],'revision':job['revision'],'result':result})
            outcomes.append({'id':job.get('id'),'status':result['status'],'elapsedSeconds':round(time.monotonic()-started),'date':result.get('date')})
            print(json.dumps(outcomes[-1],ensure_ascii=False),flush=True)
            if args.point:print(json.dumps(result,ensure_ascii=False,indent=2))
        if not args.point:
            p=CACHE.parent/'status.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'jobs':outcomes},ensure_ascii=False));tmp.replace(p)


if __name__=='__main__':main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""자체포함 Leaflet 지도 map.html 생성 (키 노출 없음).
- 베이스: OpenStreetMap
- 상수원보호구역 면: protect_polygons.geojson 런타임 fetch
- 카누 즐겨찾기 점: data/synced_seqs.json 임베드
- 주소: 프록시(Cloudflare Worker)를 통한 V-World 역지오코딩(지번) + Nominatim 폴백
- 외부지도 딥링크: 모바일 앱(intent/scheme) / 데스크톱 웹
PROXY_URL 은 proxy_url.txt 에서 읽음(없으면 Nominatim 폴백만).
"""
import json, os, sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
# 브라우저가 V-World를 직접 호출(JSONP). 키는 도메인잠금 상태로 공개됨(사용자 승인).
_kf = BASE / "vworld_key.txt"
VKEY = (os.environ.get("VWORLD_KEY", "").strip()
        or (_kf.read_text(encoding="utf-8").strip() if _kf.exists() else ""))
# 카카오 JS 키(로드뷰 인앱 임베드). 도메인잠금이라 공개되어도 등록 도메인에서만 동작.
_kjf = BASE / "kakao_js_key.txt"
KAKAO_JS_KEY = (os.environ.get("KAKAO_JS_KEY", "").strip()
                or (_kjf.read_text(encoding="utf-8").strip() if _kjf.exists() else "7dfaf9d396a83c4be5e67285dc805c88"))
# HRFCO 수위 키: API가 해외 IP(워커)를 차단해 브라우저 직접 호출(CORS 허용 확인).
# 도메인잠금이 없는 키라 노출됨 — 남용 시 재발급으로 교체.
_hkf = BASE / "hrfco_key.txt"
HRFCO_KEY = (os.environ.get("HRFCO_KEY", "").strip()
             or (_hkf.read_text(encoding="utf-8").strip() if _hkf.exists() else ""))

# 카카오 로그인 OAuth Worker (Redirect URI 와 동일, 끝 슬래시 포함)
WORKER_URL = "https://mycanoe-map.kohoon0140.workers.dev/"
# GA4 측정 ID (G-XXXXXXXXXX). 받으면 채움. 비면 추적 비활성(no-op).
GA_ID = "G-W75JHWTDYS"
if GA_ID.startswith("G-"):
    GTAG = ('<script async src="https://www.googletagmanager.com/gtag/js?id=' + GA_ID + '"></script>\n'
            '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}'
            'gtag("js",new Date());gtag("config","' + GA_ID + '");</script>')
else:
    GTAG = '<script>function gtag(){}</script>'

items = json.loads((DATA / "synced_seqs.json").read_text(encoding="utf-8"))["items"]
spot_links = json.loads((DATA / "spot_links.json").read_text(encoding="utf-8")).get("items", [])

# ---- 안정적 장소 ID 레지스트리(즐겨찾기 key -> 고정 ID). 새 장소만 다음 번호 부여 ----
_idf = DATA / "place_ids.json"
_reg = json.loads(_idf.read_text(encoding="utf-8")) if _idf.exists() else {"next": 1, "ids": {}}
_ids = _reg["ids"]
_newk = [k for k in items if k not in _ids and items[k].get("lat") is not None]
_newk.sort(key=lambda k: items[k].get("name", ""))   # 최초 부여는 이름순(이후엔 추가 순서로 고정)
for k in _newk:
    _ids[k] = _reg["next"]; _reg["next"] += 1
_idf.write_text(json.dumps(_reg, ensure_ascii=False, indent=0), encoding="utf-8")

# ---- 로드뷰 존재 여부(사전계산: build_roadview.py) ----
_rvf = DATA / "roadview.json"
_rv = json.loads(_rvf.read_text(encoding="utf-8")) if _rvf.exists() else {}

# ---- 전국 보 위치(해수부 어도 현황) — 빌드 시 현재 장소·코스 기준 자동 선별 ----
# weirs_all.json(전체, build_weirs.py가 생성)에서 국가하천 8km / 지방 소하천 1.5km 규칙으로 필터.
# 장소(synced_seqs)나 코스가 늘면 다음 빌드에서 근처 보가 자동 포함된다.
from weir_selection import select_weirs
weirs = []
_waf = DATA / "weirs_all.json"
if _waf.exists():
    _allw = json.loads(_waf.read_text(encoding="utf-8"))
    _wpts = [(v["lat"], v["lng"]) for v in items.values() if v.get("lat") is not None]
    try:
        _cgj = json.loads((DATA / "courses.geojson").read_text(encoding="utf-8"))
        # 거리·방향만 바꾼 코스가 주변 보 선별 결과까지 바꾸지 않도록 샘플 시작점을 고정한다.
        for _f in _cgj["features"]:
            _coords = _f["geometry"]["coordinates"]
            if _coords and _coords[0] < _coords[-1]:
                _coords = list(reversed(_coords))
            _wpts += [(c[1], c[0]) for c in _coords[::10]]
    except Exception:
        pass
    weirs = select_weirs(_allw, _wpts)
elif (BASE / "weirs.json").exists():
    weirs = json.loads((BASE / "weirs.json").read_text(encoding="utf-8"))
print(f"보(어도 기반) {len(weirs)}곳 (빌드 시 자동 선별)")

# ---- 수위관측소(HRFCO, build_hrfco.py 선별) ----
_wsf = DATA / "hrfco_stations.json"
wlstn = json.loads(_wsf.read_text(encoding="utf-8")) if _wsf.exists() else []
# 공식 관측소 좌표가 교량 중심과 크게 어긋나는 지점은 build_hrfco 갱신 전에도 동일하게 보정한다.
_wl_coord_overrides = {
    "1014696": (37.675137, 127.607544),  # 홍천군(모곡교) → 모곡2교
    "1014695": (37.675711, 127.611365),  # 한덕교
}
_wl_coord_file = DATA / "waterlevel_coord_overrides.json"
if _wl_coord_file.exists():
    for _cd, _point in json.loads(_wl_coord_file.read_text(encoding="utf-8")).items():
        _wl_coord_overrides[_cd] = (float(_point["lat"]), float(_point["lng"]))
for _st in wlstn:
    if _st.get("cd") in _wl_coord_overrides:
        _st["lat"], _st["lng"] = _wl_coord_overrides[_st["cd"]]
print(f"수위관측소 {len(wlstn)}곳")

# ---- 수위관측 CCTV(홍수정보시스템, build_cctv.py) ----
_cctvf = DATA / "cctv_stations.json"
cctvs = json.loads(_cctvf.read_text(encoding="utf-8")) if _cctvf.exists() else []
print(f"수위관측 CCTV {len(cctvs)}곳")

# ---- 일본 위성지도 호수명(국토지리원 조사 호수 목록) ----
_jlf = DATA / "japan_lakes.json"
japan_lakes = json.loads(_jlf.read_text(encoding="utf-8")).get("items", []) if _jlf.exists() else []
print(f"일본 호수 라벨 {len(japan_lakes)}곳")

# ---- 수상레저 금지구역: 해수면(해경청 SHP) + 내수면(고시 도면 디지타이징) ----
# 외부 fetch용 단일 wlz.geojson 으로 병합 생성(런타임에 줌인 시 fetch). HTML 임베드 안 함.
wlz = {"type": "FeatureCollection", "features": []}
from wlz_review import apply_review
for _wf in ("wlz_polygons.geojson", "wlz_inland.geojson"):
    _p = DATA / _wf
    if _p.exists():
        _wfc = json.loads(_p.read_text(encoding="utf-8"))
        if _wf == "wlz_inland.geojson":
            apply_review(_wfc, DATA)
        wlz["features"] += _wfc["features"]
(BASE / "wlz.geojson").write_text(json.dumps(wlz, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"수상레저금지 {len(wlz['features'])}구역(해수면+내수면) → wlz.geojson")

pfeats = [{"type": "Feature",
           "geometry": {"type": "Point", "coordinates": [v["lng"], v["lat"]]},
           "properties": {"name": v.get("name", ""), "memo": v.get("memo", ""), "id": _ids.get(k),
                          "rv": bool((_rv.get(str(k)) or {}).get("rv")),
                          "rvline": (_rv.get(str(k)) or {}).get("line")}}
          for k, v in items.items() if v.get("lat") is not None]
points = {"type": "FeatureCollection", "features": pfeats}
print(f"로드뷰 있음 {sum(1 for f in pfeats if f['properties']['rv'])}/{len(pfeats)}")
polygons = json.loads((BASE / "protect_polygons.geojson").read_text(encoding="utf-8"))
# 외부 fetch 캐시버스팅: 데이터 파일 내용 해시(8자). 데이터 실제 변경 시에만 무효화.
import hashlib as _hl
def _datahash(_name):
    _p = BASE / _name
    return _hl.sha1(_p.read_bytes()).hexdigest()[:8] if _p.exists() else "0"
PROTECT_VER = _datahash("protect_polygons.geojson")
WLZ_VER = _datahash("wlz.geojson")
RIVERS_VER = _datahash("rivers.geojson")
OWOL_VER = _datahash("owol_waterways_v2.json")
SOYANG_VER = _datahash("soyang_water.geojson")
CHUNGJU_VER = _datahash("chungju_water.geojson")
ROADS_VER = _datahash("roads.geojson")
WATERPLAY_VER = _datahash("waterplay.geojson")
DAISO_VER = _datahash("daiso_stores.geojson")
HANARO_VER = _datahash("hanaro_stores.geojson")
HJD_VER = _datahash("admin_dong_index.json")
walking_trails = json.loads((DATA / "walking_trails.geojson").read_text(encoding="utf-8"))

_cf = DATA / "courses.geojson"
courses = json.loads(_cf.read_text(encoding="utf-8")) if _cf.exists() else {"type": "FeatureCollection", "features": []}
_mdlf = DATA / "military_demarcation_line.geojson"
military_demarcation_line = (json.loads(_mdlf.read_text(encoding="utf-8"))["features"][0]["geometry"]["coordinates"]
                              if _mdlf.exists() else [])
# 코스에도 ID 부여(코스명 기준 고정)
_creg = json.loads((DATA / "course_ids.json").read_text(encoding="utf-8")) if (DATA / "course_ids.json").exists() else {"next": 1, "ids": {}}
for _f in courses["features"]:
    _nm = _f["properties"]["name"]
    if _nm not in _creg["ids"]:
        _creg["ids"][_nm] = _creg["next"]; _creg["next"] += 1
    _f["properties"]["cid"] = _creg["ids"][_nm]
(DATA / "course_ids.json").write_text(json.dumps(_creg, ensure_ascii=False, indent=0), encoding="utf-8")
# The Worker renders combined previews from the same approved static geometries.
_preview_courses = {str(f["properties"]["cid"]): {**f["properties"], "geometry": f["geometry"]} for f in courses["features"]}
_preview_trails = {str(f["id"]): {**f["properties"], "geometry": f["geometry"]} for f in walking_trails["features"]}
(BASE / "workers" / "static-route-geometry.mjs").write_text(
    "// Generated by tools/build_map.py from the map's static course and walking data.\n"
    + "export const STATIC_PREVIEW_COURSES = " + json.dumps(_preview_courses, ensure_ascii=False, separators=(",", ":")) + ";\n"
    + "export const STATIC_PREVIEW_TRAILS = " + json.dumps(_preview_trails, ensure_ascii=False, separators=(",", ":")) + ";\n",
    encoding="utf-8",
)
print(f"점 {len(pfeats)} / 면 {len(polygons['features'])} / 코스 {len(courses['features'])} / VKEY {'있음' if VKEY else '없음'}")

_participant_file = DATA / "expedition_participants.json"
participant_records = json.loads(_participant_file.read_text(encoding="utf-8")) if _participant_file.exists() else []
if not isinstance(participant_records, list):
    raise ValueError("expedition_participants.json must contain an attendance-record array")

HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover">
<title>카누맵 — 카누 명소·코스·물길 거리측정</title>
<meta property="og:type" content="website">
<meta property="og:url" content="https://canoe.crowdbase.kr/">
<meta property="og:title" content="카누맵">
<meta property="og:description" content="전국 카누 명소·런칭/랜딩·카누잉 코스·물길 거리측정. 카누 타는 곳을 한눈에.">
<meta property="og:image" content="https://canoe.crowdbase.kr/og.png?v=20260928-safe">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="카누맵">
<meta name="twitter:description" content="전국 카누 명소·코스·물길 거리측정">
<meta name="twitter:image" content="https://canoe.crowdbase.kr/og.png?v=20260928-safe">
<meta name="theme-color" content="#0f6174">
<link rel="manifest" href="./manifest.webmanifest">
<link rel="icon" href="./favicon.ico?v=20261206-logo2" sizes="any">
<link rel="icon" href="./favicon-32.png?v=20261206-logo2" type="image/png" sizes="32x32">
<link rel="icon" href="./favicon-16.png?v=20261206-logo2" type="image/png" sizes="16x16">
<link rel="icon" href="./pwa-icon.svg?v=20261206-logo2" type="image/svg+xml">
<link rel="apple-touch-icon" href="./apple-touch-icon.png?v=20261206-logo2" sizes="180x180">
__GTAG__
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<style>
  :root{--app-height:100vh;--mc-control-height:40px;--mc-icon-target:36px}@supports(height:100dvh){:root{--app-height:100dvh}}
  html,body{width:100%;height:var(--app-height);margin:0;padding:0;overflow:hidden;background:#dce7eb}
  #map{position:fixed;inset:0;width:100%;height:var(--app-height)}
  .leaflet-top{top:env(safe-area-inset-top,0px)}.leaflet-bottom{bottom:env(safe-area-inset-bottom,0px)}
  .leaflet-left{left:env(safe-area-inset-left,0px)}.leaflet-right{right:env(safe-area-inset-right,0px)}
  .legend{background:#fff;padding:8px 10px;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.3);font:13px/1.5 sans-serif}
  .legend b{display:block;margin-bottom:4px}
  .sw{display:inline-block;width:12px;height:12px;vertical-align:middle;margin-right:5px;border-radius:2px}
  .leaflet-popup-content{font:13px/1.55 sans-serif}
  .search input{box-sizing:border-box;height:var(--mc-control-height);padding:5px 9px;border:1px solid #bbb;border-radius:8px;width:44vw;max-width:200px;font-size:13px}
  .search button{box-sizing:border-box;min-height:var(--mc-control-height);padding:5px 11px;margin-left:3px;border-radius:8px;cursor:pointer;font-size:13px}
  #srchRes{max-height:min(58vh,460px);overflow-y:auto;overscroll-behavior:contain;padding-right:2px}
  .sr-item{margin-top:5px;font-size:12px;border-top:1px solid #edf1f4;padding-top:5px}
  .sr-item:first-of-type{border-top:0}
  .sr-item a{display:block;color:#1565c0;text-decoration:none}
  .sr-title{display:block;font-weight:700;line-height:1.25;color:#1565c0;word-break:keep-all;overflow-wrap:anywhere}
  .sr-sub{display:block;margin-top:1px;font-size:11px;line-height:1.3;color:#74808a;word-break:keep-all;overflow-wrap:anywhere}
  .sr-head{margin-top:7px;font-size:10.5px;font-weight:700;color:#99a}
  .admin-focus-bar{display:none;align-items:center;gap:8px;max-width:min(360px,82vw);box-sizing:border-box;background:#0b7285;color:#fff;padding:8px 8px 8px 11px;border-radius:6px;box-shadow:0 2px 8px rgba(0,0,0,.38);font:700 13px/1.2 sans-serif}
  .admin-focus-bar.on{display:flex}
  .admin-focus-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .admin-focus-x{display:flex;align-items:center;justify-content:center;flex:none;width:var(--mc-icon-target);height:var(--mc-icon-target);padding:0;border:0;border-radius:50%;background:rgba(255,255,255,.18);color:#fff;font:700 18px/1 sans-serif;cursor:pointer}
  .admin-focus-x:hover,.admin-focus-x:focus{background:rgba(255,255,255,.32);outline:none}
  .admin-focus-source{flex:none;color:#fff;font:700 12px/1 sans-serif;text-decoration:underline;text-underline-offset:2px;white-space:nowrap}
  .search-pin{font-size:30px;line-height:30px;text-align:center;filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))}
  .course-share{color:#1565c0;cursor:pointer;text-decoration:none;font-weight:600}
  .river-focus-bar{display:none;align-items:center;gap:8px;max-width:min(260px,65vw);box-sizing:border-box;background:#087fa9;color:#fff;padding:8px 8px 8px 11px;border-radius:6px;box-shadow:0 2px 8px rgba(0,0,0,.38);font:700 13px/1.2 sans-serif}
  .river-focus-bar.on{display:flex}
  .river-focus-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .river-focus-x{display:flex;align-items:center;justify-content:center;flex:none;width:var(--mc-icon-target);height:var(--mc-icon-target);padding:0;border:0;border-radius:50%;background:rgba(255,255,255,.18);color:#fff;font:700 18px/1 sans-serif;cursor:pointer}
  .river-focus-x:hover,.river-focus-x:focus{background:rgba(255,255,255,.32);outline:none}
  .course-focus-bar{display:none;align-items:center;gap:8px;max-width:min(360px,82vw);box-sizing:border-box;background:#5e2b97;color:#fff;padding:7px 8px 7px 11px;border-radius:6px;box-shadow:0 2px 8px rgba(0,0,0,.38);font:700 13px/1.2 sans-serif}
  .course-focus-bar.on{display:flex}
  .course-focus-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .course-focus-off{flex:none;min-height:var(--mc-icon-target);padding:6px 9px;border:0;border-radius:7px;background:rgba(255,255,255,.2);color:#fff;font:700 12px/1 sans-serif;cursor:pointer}
  .course-focus-off:hover,.course-focus-off:focus{background:rgba(255,255,255,.34);outline:none}
  .leaflet-div-icon.course-dir-icon{background:transparent;border:0;pointer-events:none}
  .course-dir-arrow{display:block;width:18px;height:18px;transform-origin:50% 50%;filter:drop-shadow(0 1px 1px rgba(0,0,0,.55))}
  #map.course-directions-hidden .course-dir-icon{display:none!important}
  .leaflet-div-icon.river-wave-icon{background:transparent;border:0;pointer-events:none}
  .river-wave-mark{display:block;width:20px;height:12px;transform-origin:50% 50%;filter:drop-shadow(0 1px 1px rgba(10,111,149,.42))}
  #hint{position:absolute;left:50%;bottom:10px;transform:translateX(-50%);z-index:1000;
        background:rgba(0,0,0,.62);color:#fff;padding:5px 12px;border-radius:14px;
        max-width:calc(100vw - 24px);box-sizing:border-box;text-align:center;overflow-wrap:anywhere;
        font:12px/1.35 sans-serif;transition:opacity .6s;pointer-events:none}
  html.tour-mode #hint{z-index:1250}
  .course-hover-tooltip{box-sizing:border-box;width:max-content;max-width:min(320px,calc(100vw - 32px));white-space:normal;word-break:keep-all;overflow-wrap:break-word;line-height:1.35;box-shadow:0 2px 9px rgba(0,0,0,.24)}
  .course-picker{width:min(290px,calc(100vw - 76px));max-height:min(48vh,360px);overflow-y:auto;color:#173a34}
  .course-picker h3{margin:0 0 8px;font-size:15px;line-height:1.35}
  .course-picker-list{display:grid;gap:6px}
  .course-picker-item{display:flex;align-items:center;gap:9px;width:100%;min-height:44px;padding:8px 10px;border:1px solid #d8e5e2;border-radius:10px;background:#fff;color:#173a34;text-align:left;font:inherit;cursor:pointer}
  .course-picker-item:hover,.course-picker-item:focus-visible{background:#edf8f5;border-color:#138477;outline:none}
  .course-picker-swatch{flex:none;width:16px;height:16px;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 1px #9bb7b0;background:var(--course-color)}
  .course-picker-text{min-width:0;display:grid;gap:1px}.course-picker-text b{font-size:13px;line-height:1.35;overflow-wrap:anywhere}.course-picker-text small{font-size:11px;color:#61746f}
  .course-hover-meta{display:block;margin-top:3px;color:#405c57;font-size:12px;font-weight:700}
  .leaflet-control-zoom a{width:40px;height:40px;line-height:40px;font-size:22px}
  .measbtn{cursor:pointer;font:600 13px/1.25 sans-serif;background:#fff;color:#222;padding:7px 10px;border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.3);white-space:nowrap;user-select:none;min-width:112px;min-height:var(--mc-control-height);box-sizing:border-box;text-align:center}
  .measbtn .meas-sub{font-size:11px;font-weight:500;color:#667}
  .measbtn.on{width:auto}
  .measbtn.on{background:#ff7043;color:#fff}
  .measmode{display:none;box-sizing:border-box;width:min(236px,calc(100vw - 24px));padding:10px;background:#fff;border:1px solid #c8ddd4;border-radius:11px;box-shadow:0 2px 9px rgba(0,0,0,.16);font:600 12px/1.3 sans-serif;color:#24453a}
  .meas-mode-label{display:block;margin-bottom:7px;text-align:left}
  .meas-mode-options{display:grid;grid-template-columns:1fr 1fr;gap:5px}
  .meas-mode-options button{min-width:0;min-height:38px;padding:6px 5px;border:1px solid #cadfd5;border-radius:8px;background:#fff;color:#44665a;font:600 12px/1.2 sans-serif;cursor:pointer;white-space:nowrap}
  .meas-mode-options button[aria-pressed="true"]{border-color:#087e74;background:#087e74;color:#fff}
  .meas-mode-options button:focus-visible{outline:2px solid #e96933;outline-offset:2px}
  .measbtn .mx{margin-left:8px;background:rgba(255,255,255,.35);border-radius:8px;padding:1px 7px;cursor:pointer}
  .obsbtn.on{background:#e53935;color:#fff}
  .obs-ic{display:inline-flex;align-items:center;gap:3px;padding:3px 8px 3px 6px;border-radius:12px;font:700 12px sans-serif;color:#fff;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,.35);border:2px solid #fff}
  .obs-ic.obs-icon-only{justify-content:center;width:26px;height:26px;box-sizing:border-box;padding:0;border-radius:50%;font-size:14px;line-height:1}
  .obs-bo{background:#e53935}
  .obs-jing{background:#fb8c00}
  .obs-shal{background:#fdd835;color:#5a4500}
  .obs-lowbridge{background:#6d4c41}
  .obs-yeoul{background:#1e88e5}
  .obs-spot{background:#2e9e5b}
  .obs-birdwatching{background:#527c3b}
  .obs-wind{background:#7e57c2}
  .obs-dragons{background:#455a64}
  .obs-food{background:#00897b}
  .obs-food.obs-icon-only{width:34px;height:34px;font-size:18px}
  .obs-camp{background:#33691e}
  .obs-valley{background:#00796b}
  .obs-rock{background:#616161}
  .obs-parking{background:#1565c0}
  .obs-toilet{background:#457a83}
  .admin-only-badge{display:inline-flex;align-items:center;gap:3px;padding:2px 5px;border:1px solid #ccd5dc;border-radius:5px;background:#eef2f5;color:#455a64;font:600 10px/1.35 sans-serif;white-space:nowrap;vertical-align:middle}
  .obs-private-lock{position:absolute;right:-7px;top:-7px;display:flex;align-items:center;justify-content:center;width:15px;height:15px;border:1px solid #fff;border-radius:50%;background:#eef2f5;color:#455a64;font-size:10px;box-shadow:0 1px 3px #0003}
  #obBody .seg-b .admin-only-badge{display:flex;width:max-content;margin:4px auto 0;font-size:9px}
  .obs-pass{background:#087e8b}
  .obs-pass.obs-icon-only{font-size:20px;font-weight:900;line-height:1}
  .leaflet-div-icon.wp-div{background:transparent;border:0}
  .wp-ring{display:block;width:18px;height:18px;box-sizing:border-box;border:5px solid #1976d2;border-radius:50%;background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.5),0 0 0 2px rgba(255,255,255,.9)}
  .wp-ring.risk{width:20px;height:20px;border-color:#d32f2f;box-shadow:0 1px 5px rgba(0,0,0,.55),0 0 0 2px #fff}
  #obName,#obKakaoUrl{width:100%;box-sizing:border-box;padding:9px;border:1px solid #ccd;border-radius:9px;font-size:13.5px;margin-bottom:10px}
  .obs-div{background:transparent;border:0}
  .obs-div .obs-ic{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%)}
  #obBody .seg{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-rows:1fr;gap:7px}
  #obBody .seg-b{min-width:0;min-height:40px;padding:9px 5px;font-size:12px;line-height:1.35;display:flex;flex-direction:column;align-items:center;justify-content:center}
  #obNote{width:100%;box-sizing:border-box;padding:11px;border:1px solid #ccd;border-radius:11px;font-size:14px;resize:vertical;font-family:inherit}
  #obMsg{font-size:13px;color:#888;margin-top:9px;min-height:18px;text-align:center}
  .leaflet-control-layers{padding:6px 9px!important;border-radius:8px!important;box-shadow:0 1px 5px rgba(0,0,0,.3)!important;font:13px/1.35 sans-serif}
  .leaflet-control-layers-expanded{width:232px;max-width:calc(100vw - 48px);color:#222}
  .lc-title{font-weight:700;font-size:13px;color:#13312a;margin-bottom:3px;display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;user-select:none}
  .lc-title-actions{display:inline-flex;align-items:center;gap:8px}
  .lc-map-shortcut{padding:2px 5px;border:1px solid #d9e2e5;border-radius:5px;background:#f6f9fa;color:#61737b;font:600 10px/1.2 sans-serif;white-space:nowrap}
  @media(max-width:600px){.lc-map-shortcut{display:none}}
  .lc-arrow{font-size:11px;color:#789;transition:transform .15s}
  .lc-collapsed .lc-arrow{transform:rotate(-90deg)}
  .lc-collapsed .lc-title{margin-bottom:0}
  .lc-collapsed .leaflet-control-layers-list{display:none}
  .leaflet-control-layers:not(.lc-collapsed){box-sizing:border-box;max-height:max(80px,calc(var(--app-height) - var(--legend-top-clearance,190px) - 32px));overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;scrollbar-width:thin}
  .leaflet-control-layers:not(.lc-collapsed) .lc-title{position:sticky;top:0;z-index:3;background:#fff;padding:2px 0 5px}
  .leaflet-control-layers:not(.lc-collapsed)::-webkit-scrollbar{width:5px}
  .leaflet-control-layers:not(.lc-collapsed)::-webkit-scrollbar-thumb{background:#b8c5cb;border-radius:5px}
  .leaflet-control-layers.lc-collapsed{overflow:hidden}
  .leaflet-control-layers label{margin:1px 0;cursor:pointer}
  .leaflet-control-layers-base>label{display:flex;align-items:center;min-height:28px;margin:0!important}
  .leaflet-control-layers-base>label>span{display:flex;align-items:center;width:100%;min-width:0;line-height:1.2}
  .leaflet-control-layers-base .leaflet-control-layers-selector{position:static;margin:0 4px 0 0}
  .leaflet-control-layers-separator{margin:4px 0}
  .lc-group-tag{display:none!important}
  .lc-section{margin-top:4px;padding-top:4px;border-top:1px solid #e5eaec}
  .lc-section:first-child{margin-top:0;padding-top:0;border-top:0}
  .lc-section-title{margin:0 0 1px;color:#718087;font:800 10px/1.2 sans-serif;letter-spacing:.02em}
  .lc-section-body>label{display:block}
  .lc-water-row{display:grid;grid-template-columns:.88fr 1.12fr 1fr;gap:4px}
  .lc-water-row label{display:flex;align-items:center;min-width:0;box-sizing:border-box;margin:0;padding:4px 3px;border:1px solid #dbe4e8;border-radius:8px;background:#f7fafb;font-size:10.5px;line-height:1;white-space:nowrap;overflow:hidden}
  .lc-water-row label>span{display:flex;align-items:center;gap:2px;width:100%;min-width:0}
  .lc-water-row input[type=checkbox]{width:14px;height:14px;flex:0 0 14px;margin:0 1px 0 0;accent-color:#1687d9}
  .lc-water-row .rv-sw{display:inline-flex;align-items:center;justify-content:center;width:14px;flex:0 0 14px;margin:0;font-size:12px;line-height:1}
  .lc-store-row{display:grid;grid-template-columns:.92fr 1.08fr;gap:4px}
  .lc-store-row label{display:flex;align-items:center;min-width:0;box-sizing:border-box;margin:0;padding:4px 3px;border:1px solid #e1e7e9;border-radius:8px;background:#fff;font-size:10.5px;line-height:1;white-space:nowrap;overflow:hidden}
  .lc-store-row label>span{display:flex;align-items:center;gap:3px;width:100%;min-width:0}
  .lc-store-row input[type=checkbox]{width:14px;height:14px;flex:0 0 14px;margin:0 1px 0 0;accent-color:#1687d9}
  .lc-store-row .daiso-key,.lc-store-row .hanaro-key{flex:none;margin-right:0}
  .wp-key-note{display:inline-flex;align-items:center;gap:3px;margin-left:3px;color:#53656b;font-size:10px;white-space:nowrap}
  .wp-key-dot{display:inline-block;width:11px;height:11px;box-sizing:border-box;border:3px solid #1976d2;border-radius:50%;background:#fff;vertical-align:middle}
  .wp-key-dot.risk{border-color:#d32f2f}
  .sat-src{display:none;align-items:center;gap:6px;margin:3px 0 6px 4px}
  .sat-src .sat-seg{display:inline-flex;border:1px solid #b9cadf;border-radius:9px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.08)}
  .sat-src button{font:600 12.5px sans-serif;border:0;border-left:1px solid #d3def0;background:#fff;color:#41566b;padding:7px 12px;cursor:pointer;white-space:nowrap;line-height:1}
  .sat-src button:first-of-type{border-left:0}
  .sat-src button.on{background:#185fa5;color:#fff;font-weight:700}
  .sat-base-row{gap:4px}
  .sat-base-row>span{display:flex;align-items:center;flex:1;min-width:0}
  .wayback-open{display:inline-flex;align-items:center;justify-content:center;flex:none;height:26px;box-sizing:border-box;border:1px solid #90a4ae;border-radius:7px;background:#f7fbff;color:#254b65;padding:0 7px;font:700 11px/1 sans-serif;white-space:nowrap;cursor:pointer;box-shadow:0 1px 2px rgba(0,0,0,.08)}
  .wayback-ctl{display:none;margin:5px 0 7px 4px;padding:8px;border:1px solid #b9cadf;border-radius:7px;background:#f7fbff;color:#31465a}
  .wayback-ctl.on{display:block}
  .wayback-head{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;font-size:12px;font-weight:700}
  .wayback-head button{border:0;background:transparent;color:#607d8b;font-size:18px;line-height:1;cursor:pointer;padding:0 2px}
  .wayback-ctl select{display:block;width:100%;box-sizing:border-box;border:1px solid #afc2d4;border-radius:5px;background:#fff;padding:6px;font:12px sans-serif;color:#263746}
  .wayback-mode{display:flex;margin-top:6px;border:1px solid #afc2d4;border-radius:6px;overflow:hidden;background:#fff}
  .wayback-mode button{flex:1;border:0;border-left:1px solid #d3def0;background:#fff;color:#41566b;padding:6px 4px;font:700 11px/1.1 sans-serif;cursor:pointer}
  .wayback-mode button:first-child{border-left:0}
  .wayback-mode button.on{background:#185fa5;color:#fff}
  .wayback-note{display:block;margin-top:5px;color:#718292;font-size:10.5px;line-height:1.35}
  .wayback-compare{display:none;position:absolute;inset:0;z-index:650;pointer-events:none}
  .wayback-compare.on{display:block}
  .wayback-divider{position:absolute;left:50%;top:0;bottom:0;width:2px;transform:translateX(-1px);background:rgba(255,255,255,.92);box-shadow:0 0 0 1px rgba(0,0,0,.35),0 0 8px rgba(0,0,0,.45)}
  .wayback-side{position:absolute;top:12px;transform:translateX(-50%);padding:6px 10px;border-radius:6px;background:rgba(20,31,42,.84);color:#fff;font:700 12px/1.2 sans-serif;box-shadow:0 2px 7px rgba(0,0,0,.28);white-space:nowrap}
  .wayback-now{left:25%}
  .wayback-old{left:75%}
  .wayback-compare:not(.split) .wayback-now,.wayback-compare:not(.split) .wayback-divider{display:none}
  .wayback-compare:not(.split) .wayback-old{left:50%}
  .sw-course{background:linear-gradient(90deg,#7c4dff 0 33%,#d500f9 33% 66%,#00897b 66% 100%)!important}
  .rv-sw{display:inline-block;width:14px;margin-right:6px;text-align:center;font-size:12px;flex:none}
  .leaflet-div-icon.rv-div{background:transparent;border:0;width:auto!important;height:auto!important}
  .rv-div .rv-badge{position:absolute;transform:translate(-50%,-150%);font-size:15px;cursor:pointer;filter:drop-shadow(0 1px 1px rgba(0,0,0,.55))}
  .leaflet-div-icon.wl-div{background:transparent;border:0;width:auto!important;height:auto!important}
  .wl-div .wl-badge{position:absolute;transform:translate(-50%,-50%);font-size:14px;cursor:pointer;filter:drop-shadow(0 1px 1px rgba(0,0,0,.5))}
  .leaflet-div-icon.dam-div{background:transparent;border:0;width:auto!important;height:auto!important}
  .dam-div .dam-badge{position:absolute;transform:translate(-50%,-50%);font-size:18px;cursor:pointer;filter:drop-shadow(0 1px 2px rgba(0,0,0,.55))}
  .leaflet-div-icon.cctv-div{background:transparent;border:0;width:auto!important;height:auto!important}
  .cctv-div .cctv-badge{position:absolute;transform:translate(-50%,-50%);display:flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:50%;background:#ffeb3b;border:2px solid #111;font-size:18px;line-height:1;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.55)}
  .wl-year-meta{display:flex;flex-wrap:wrap;gap:2px 7px;max-width:100%;min-width:0;margin-top:1px;font-size:11px;line-height:1.35;color:#99a}
  .wl-year-meta b{font-weight:800}
  .wl-year-meta span{display:inline-block;white-space:normal;overflow-wrap:anywhere;word-break:keep-all}
  .info-tip{display:inline-flex;align-items:center;justify-content:center;width:14px;height:14px;margin-left:3px;border-radius:50%;background:#eef3f6;color:#546e7a;border:1px solid #cfd8dc;font:800 10px/1 sans-serif;cursor:help;position:relative;vertical-align:middle}
  .info-tip::after{content:attr(data-tip);display:none;position:absolute;left:50%;bottom:18px;transform:translateX(-50%);z-index:20;width:210px;box-sizing:border-box;padding:7px 8px;border-radius:6px;background:#263238;color:#fff;font:12px/1.45 sans-serif;text-align:left;white-space:normal;box-shadow:0 2px 8px rgba(0,0,0,.25)}
  .info-tip:hover::after,.info-tip:focus::after{display:block}
  .wl-loading{color:#889;font-size:12.5px}
  #pmCat{display:flex;align-items:center;gap:7px;margin:0 0 8px;flex-wrap:wrap}
  #pmCat:empty{display:none}
  .pm-catlbl{font-size:11.5px;color:#889}
  #pmCat a{font-size:12.5px;font-weight:700;color:#789;cursor:pointer;border:1px solid #d6dee2;border-radius:13px;padding:3px 10px}
  #pmCat a.on{background:#1565c0;color:#fff;border-color:#1565c0}
  #pmRate{display:flex;align-items:center;gap:10px;margin:2px 0 9px;flex-wrap:wrap}
  .rate-avg{font-weight:800;color:#f59f00;font-size:15px}
  .rate-avg small{color:#99a;font-weight:400}
  .rate-mine a{font-size:19px;color:#ccd;cursor:pointer;padding:0 1px;text-decoration:none}
  .rate-mine a.on{color:#f59f00}
  .pm-compose{margin-top:6px}
  .pm-rateline{font-size:12.5px;color:#778;margin-bottom:3px;display:flex;align-items:center;gap:4px}
  .rating-stars{display:inline-flex;white-space:nowrap;letter-spacing:-1px}
  .rating-stars .filled{color:#f59f00}
  .rating-stars .empty{color:#aeb8bd}
  .pm-cmt-stars{font-size:12px}
  .fav-btn{margin-left:auto;border:1.5px solid #e5808f;background:#fff;color:#d6336c;border-radius:14px;padding:4px 11px;font:700 12.5px sans-serif;cursor:pointer}
  .fav-btn.on{background:#d6336c;color:#fff;border-color:#d6336c}
  #myBody h3{margin:2px 30px 10px 0;font-size:18px;color:#1b3a2b}
  .my-toggle{display:flex;align-items:center;gap:8px;font-size:13.5px;color:#345;cursor:pointer}
  .my-fav{display:flex;align-items:center;gap:8px;padding:8px 2px;border-bottom:1px solid #f0f2f4;font-size:14px}
  .my-fav .mf-go{flex:1;color:#1b3a2b;cursor:pointer}
  .my-fav .mf-del{color:#bbb;cursor:pointer;padding:0 6px}
  .authbox .who a#mypageA{color:#0d47a1;font-weight:700;text-decoration:none;cursor:pointer}
  .pm-wx{font-size:13px;color:#345;background:#f2f7fa;border-radius:9px;padding:7px 11px;margin-bottom:8px}
  .pm-wx:empty{display:none}
  .pm-wx-now{display:flex;gap:12px;flex-wrap:wrap}
  .pm-wx-tabs{display:flex;gap:6px;margin-top:8px}
  .pm-wx-tabs a{font-size:11.5px;font-weight:700;color:#789;cursor:pointer;padding:2px 9px;border-radius:11px;background:#e8eef3}
  .pm-wx-tabs a.on{background:#1565c0;color:#fff}
  .pm-wx-days{display:flex;gap:2px;margin-top:6px;padding-top:6px;border-top:1px solid #e2eaf0}
  .pm-wx-hscroll{overflow-x:auto;padding-bottom:3px;-webkit-overflow-scrolling:touch}
  .pm-wx-hscroll .wxd{flex:0 0 auto;min-width:38px}
  .cm-analysis{font-size:13px;color:#345;background:#f4f8fc;border-radius:10px;padding:10px 12px;margin:10px 0 8px;border:1px solid #dce7f1}
  .cm-analysis:empty{display:none}
  .cm-analysis-h{display:flex;align-items:center;justify-content:space-between;gap:8px;font-weight:800;color:#1f3a34;margin-bottom:8px}
  .cm-analysis-close{border:0;background:#e9eff5;color:#445;border-radius:50%;width:var(--mc-icon-target);height:var(--mc-icon-target);font-size:18px;line-height:1;cursor:pointer;flex:none}
  .cm-analysis-close:hover{background:#dce7f1}
  .cm-row-hint{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:8px 0 5px;font-size:11px;color:#688;font-weight:700}
  .cm-row-hint span{display:inline-flex;align-items:center;gap:6px}
  .cm-row-hint b{font-size:12px;color:#456}
  .cm-row{display:flex;gap:8px;overflow-x:auto;padding-bottom:4px;scrollbar-width:thin}
  .cm-row::-webkit-scrollbar{height:6px}
  .cm-row::-webkit-scrollbar-thumb{background:#c7d4df;border-radius:999px}
  .cm-ana-card{background:#fff;border:1px solid #e3ebf3;border-radius:8px;padding:8px 9px;flex:0 0 auto}
  .cm-day-card{min-width:126px;max-width:126px}
  .cm-station-card{min-width:240px;max-width:240px}
  .cm-station-relation{display:inline-block;padding:2px 6px;margin-right:3px;border-radius:6px;background:#dcefe9;color:#08695e;font-size:11px;white-space:nowrap}
  .cm-ana-title{font-weight:800;font-size:12.5px;color:#1f3a34;margin-bottom:4px}
  .cm-ana-line{font-size:12.5px;color:#445;line-height:1.45;word-break:break-word}
  .cm-ana-note{margin-top:8px;font-size:12.5px;color:#23527c;background:#eaf4ff;border-radius:8px;padding:8px 9px}
  .cm-ana-bad{background:#fff4e5;color:#8a4b00}
  .wxd-day{flex:0 0 auto;writing-mode:vertical-rl;text-align:center;font:700 9.5px sans-serif;color:#1565c0;background:#eef4fb;border-radius:5px;padding:3px 1px;margin:0 1px;align-self:stretch}
  .wxd{flex:1;text-align:center;font-size:11px;line-height:1.45;color:#456;border-radius:7px;padding:2px 0}
  .wxd-we{background:#eaf1f8}
  .wxd-n{font-weight:700;color:#667;font-size:10.5px}
  .wxd-t{font-weight:700}
  .wxd-w{font-size:10.5px}
  .wxd-p{font-size:10px;color:#1565c0;min-height:13px}
  #rvModal .rv-pmodal{box-sizing:border-box;width:min(900px,calc(100% - 32px));max-width:900px;max-height:90vh}
  .rv-head{display:flex;align-items:center;gap:10px;position:sticky;top:0;z-index:2;background:#fff}
  .rv-head h3{flex:1;min-width:0;margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #rvModal .rv-head .pmodal-x{position:static;flex:none}
  .rv-share{flex:none;border:1px solid #90caf9;background:#eaf5ff;color:#0d579b;border-radius:999px;padding:7px 11px;font:700 12px sans-serif;cursor:pointer}
  #rvView{width:100%;height:70vh;max-height:640px;min-height:300px;border-radius:10px;overflow:hidden;background:#000;margin-top:4px}
  #rvDate{font-size:12px;color:#778;margin-top:7px;min-height:15px;text-align:right}
  #rvMsg{display:none;text-align:center;color:#667;padding:26px 10px;font-size:14px}
  .rv-compare{margin-top:9px;padding:9px 10px;border:1px solid #dde7ed;border-radius:10px;background:#f7fafc}
  .rv-compare-title{display:block;margin-bottom:6px;color:#40545f;font:800 12px sans-serif}
  .rv-compare-links{display:flex;flex-wrap:wrap;gap:6px}
  .rv-provider{display:inline-flex;align-items:center;gap:6px;border:1px solid #cbd8df;background:#fff;color:#274a5c;border-radius:999px;padding:7px 10px;font:700 11.5px sans-serif;cursor:pointer}
  .rv-provider.naver{color:#067a3a;border-color:#8dd8ae}.rv-provider.google{color:#174ea6;border-color:#a9c4f5}
  .rv-provider-status{padding:1px 5px;border-radius:999px;background:#e8eef2;color:#667780;font:800 9.5px sans-serif;white-space:nowrap}
  .rv-provider[data-state="available"] .rv-provider-status{background:#dcf6e7;color:#13743e}
  .rv-provider:disabled{cursor:not-allowed;opacity:.62;background:#f0f3f5;border-color:#d8dfe3;color:#6f7c82}
  .rv-compare-note{display:block;margin-top:6px;color:#75858d;font:10.5px/1.4 sans-serif}
  .lg-sub{font-weight:700;font-size:11.5px;color:#2a3b34;margin:6px 0 2px;padding-top:5px;border-top:1px solid #eee}
  .lg-note{font-weight:400;color:#8a948e;font-size:10px}
  .lg-row{display:flex;align-items:center;margin:2px 0;line-height:1.4}
  .ln{display:inline-block;width:16px;height:4px;border-radius:2px;margin-right:6px;flex:none;vertical-align:middle}
  .lg-pills{display:flex;flex-wrap:wrap;gap:4px;margin-top:3px}
  .lg-pills .obs-ic{font-size:10px;padding:1px 6px;border-width:1.5px;box-shadow:0 1px 3px rgba(0,0,0,.3)}
  .meas-pill{background:#ff7043;color:#fff;border-radius:11px;padding:2px 8px;font:700 12px sans-serif;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.35);cursor:pointer;text-align:center}
  .meas-seg-label{background:transparent;border:0;pointer-events:none}
  .meas-seg-card{position:relative;width:112px;box-sizing:border-box;background:rgba(255,255,255,.98);border:1.5px solid #ef6c00;border-radius:10px;box-shadow:0 3px 10px rgba(42,44,45,.22);font-family:-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Noto Sans KR',sans-serif;text-align:left}
  .meas-seg-card:after{content:'';position:absolute;left:50%;bottom:-7px;width:12px;height:12px;background:#fff;border-right:1.5px solid #ef6c00;border-bottom:1.5px solid #ef6c00;transform:translateX(-50%) rotate(45deg)}
  .meas-seg-net{position:relative;z-index:1;color:#bf360c;font:800 11px/1.15 sans-serif;padding:6px 7px 4px;white-space:nowrap}
  .meas-seg-cum{position:relative;z-index:1;color:#00695c;font:800 10px/1.15 sans-serif;padding:4px 7px 6px;border-top:1px solid #f1e4dc;white-space:nowrap}
  .meas-seg-num{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;border-radius:50%;background:#ef6c00;color:#fff;font-size:9px;margin-right:3px;vertical-align:middle}
  .leaflet-div-icon.course-segment-marker{display:flex;align-items:center;justify-content:center;background:transparent;border:0}
  .course-segment-dot{display:flex;align-items:center;justify-content:center;width:28px;height:28px;border:2px solid #fff;border-radius:50%;background:#ef6c00;color:#fff;box-shadow:0 2px 7px rgba(0,0,0,.35);font:800 12px/1 sans-serif}
  .course-segment-dot.approx{border-style:dashed}
  .leaflet-tooltip.course-segment-tooltip{padding:0;background:transparent;border:0;box-shadow:none}
  .leaflet-tooltip.course-segment-tooltip:before{display:none}
  .course-segment-estimate{padding:3px 7px 5px;border-top:1px solid #f1e4dc;color:#667;font:700 9px/1.2 sans-serif}
  .course-segment-name{padding:5px 7px 2px;color:#174f47;font:800 11px/1.2 sans-serif;overflow-wrap:anywhere}
  .locbtn{cursor:pointer;background:#fff;width:var(--mc-control-height);height:var(--mc-control-height);border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.3);user-select:none;display:flex;align-items:center;justify-content:center}
  .locbtn.loading{opacity:.45}
  .locbtn.active{background:#1976d2;box-shadow:0 1px 4px rgba(0,0,0,.3),0 0 0 3px rgba(25,118,210,.2)}
  .locbtn.active svg{fill:#fff!important}
  .loc-dot{filter:drop-shadow(0 0 3px rgba(25,118,210,.6))}
  .addplace-btn{margin-top:7px;background:#00b894;color:#fff;border:0;border-radius:6px;padding:6px 11px;font:600 12px sans-serif;cursor:pointer}
  .addplace-btn.sugg{background:#1565c0}
  .addplace-btn.landcheck{background:#455a64}
  .addplace-btn.landcheck:disabled{opacity:.62;cursor:wait}
  .addr-drag-handle{display:flex;align-items:center;justify-content:center;height:18px;margin:-8px 26px 3px 0;cursor:grab;user-select:none;touch-action:none}
  .addr-drag-handle:active{cursor:grabbing}
  .addr-drag-grip{display:block;width:34px;height:4px;border-radius:999px;background:#c9d3d8;transition:width .12s ease,background .12s ease}
  .addr-drag-handle:hover .addr-drag-grip,.addr-drag-handle:active .addr-drag-grip{width:42px;background:#8ea1aa}
  .leaflet-popup.addr-popup{will-change:margin-left,margin-bottom}
  .addr-actions{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:9px}
  .addr-actions .addplace-btn{margin-top:0;min-height:32px;border-radius:8px;padding:7px 10px;line-height:1.1}
  .land-own-result{margin-top:9px;max-width:280px}
  .land-own-card{padding:11px 12px;border:1px solid #e4e9eb;border-radius:10px;background:#f7f9fa;color:#263238;font-size:12px;line-height:1.4;box-shadow:0 1px 2px rgba(38,50,56,.04)}
  .land-own-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:9px}
  .land-own-head b{font-size:13px;letter-spacing:-.2px}
  .land-own-badge{display:inline-flex;align-items:center;min-height:22px;padding:1px 8px;border-radius:12px;color:#fff;font-size:11px;font-weight:700;white-space:nowrap}
  .land-own-badge.private{background:#ef6c00}.land-own-badge.national{background:#1565c0}.land-own-badge.public{background:#00897b}.land-own-badge.unknown{background:#757575}
  .land-own-grid{display:grid;grid-template-columns:58px minmax(0,1fr);gap:5px 8px}.land-own-grid span:nth-child(odd){color:#748087}.land-own-grid b{font-weight:700;color:#263238}
  .land-own-link{display:flex;align-items:center;justify-content:center;margin-top:9px;padding:7px 9px;border:1px solid #b7cbd5;border-radius:7px;background:#fff;color:#1565c0!important;text-decoration:none!important;font:700 11px/1.2 sans-serif}
  .addform .ap-name{font:700 14px sans-serif;color:#1f3a34;margin:6px 0 4px}
  .addform .ap-meta{font:600 12px sans-serif;color:#778;margin:4px 0 4px}
  .addform #apName{width:100%;box-sizing:border-box;padding:8px 9px;margin:0 0 8px;border:1px solid #bbb;border-radius:5px;font-size:14px}
  .addform .aprow{font:12px sans-serif;margin-bottom:8px;display:grid;grid-template-columns:1fr 1fr;gap:6px}
  .addform .aprow label{display:flex;align-items:center;gap:6px;line-height:1.1;padding:8px 8px;border:1px solid #d6dee2;border-radius:8px;background:#fff;cursor:pointer}
  .addform .aprow label:last-child{grid-column:1/-1}
  .addform .aprow input{margin:0}
  .addform .aprow strong{display:block;font-weight:700}
  .addform #apSeg{display:grid;grid-template-columns:1fr 1fr;gap:6px}
  .addform #apSeg .seg-b{min-width:0;padding:8px 7px;font-size:12px;line-height:1.1;white-space:normal}
  .addform #apSeg .seg-b[data-v="candidate"]{grid-column:1/-1}
  .addform #apSeg .seg-b span{display:inline-block}
  .addform #apMemo{width:100%;box-sizing:border-box;padding:8px 9px;margin:0 0 10px;border:1px solid #bbb;border-radius:5px;font-size:13px;resize:vertical;min-height:66px;line-height:1.35;background:#fff}
  .addform #apSave{background:#00b894;color:#fff;border:0;border-radius:5px;padding:6px 13px;font:600 13px sans-serif;cursor:pointer}
  .addform #apMsg{font-size:12px;color:#666;margin-left:6px}
  .canoe-pin-in{width:26px;height:26px;border-radius:50%;background:#2196f3;border:1.5px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center}
  .canoe-pin-in.candidate{background:#ff9800}
  .canoe-pin-in svg{width:17px;height:auto}
  .loc-transport-in{display:flex;align-items:center;justify-content:center;width:46px;height:42px;filter:drop-shadow(0 2px 4px rgba(13,71,161,.65))}
  .loc-transport-in svg{width:44px;max-height:40px;height:auto;overflow:visible}
  .loc-transport-in{transform-origin:50% 50%;transition:transform .2s ease-out;will-change:transform}
  .loc-transport-in.person svg{width:30px}
  @media(prefers-reduced-motion:reduce){.loc-transport-in{transition:none}}
  .admin-actions{display:none;align-items:stretch;gap:6px}
  .admin-sheet-card,.admin-members-card,.admin-suggest-card{align-items:center;gap:8px;box-sizing:border-box;min-height:var(--mc-control-height);background:#fff;padding:7px 12px 7px 7px;border:0;border-radius:12px;box-shadow:0 3px 12px rgba(0,0,0,.2);text-decoration:none;cursor:pointer}
  .admin-sheet-card .cf-t,.admin-members-card .cf-t,.admin-suggest-card .cf-t{font:800 13px sans-serif;color:#1f2d25;white-space:nowrap}
  .admin-sheet-card,.admin-members-card,.admin-suggest-card{display:none;width:112px}
  .admin-sheet-card .sheet-badge,.admin-members-card .sheet-badge,.admin-suggest-card .sheet-badge{width:30px;height:30px;flex:none;border-radius:8px;background:#188038;color:#fff;display:flex;align-items:center;justify-content:center;font:800 19px/1 sans-serif}
  .admin-members-card .sheet-badge{background:#1565c0}
  .admin-suggest-card .sheet-badge{background:#ae542e}
  .jp-lake-label{background:transparent!important;border:0!important;pointer-events:none!important}
  .jp-lake-label span{display:inline-block;transform:translate(-50%,-50%);white-space:nowrap;color:#dff6ff;font:800 12px/1.1 sans-serif;letter-spacing:-.2px;text-shadow:-1px -1px 0 #07547a,1px -1px 0 #07547a,-1px 1px 0 #07547a,1px 1px 0 #07547a,0 1px 4px rgba(0,0,0,.95)}
  .legend-c{width:150px;box-sizing:border-box}
  .spot-pin-in{width:30px;height:30px;border-radius:50%;background:#fff;border:2px solid #ec407a;box-shadow:0 1px 4px rgba(0,0,0,.35);display:flex;align-items:center;justify-content:center}
  .spot-pin-in svg{width:23px;height:auto;overflow:visible}
  .wreck-in{width:34px;height:34px;border-radius:50%;background:#c62828;border:2px solid #fff;box-shadow:0 1px 5px rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;overflow:hidden}
  .wreck-in svg{width:30px;height:30px}
  .dotpin{border-radius:50%;border:1.5px solid #fff;box-sizing:border-box;box-shadow:0 0 3px rgba(0,0,0,.5)}
  .dot-canoe{background:#2196f3}
  .dot-candidate{background:#ff9800}
  .dot-spot{background:#ec407a}
  .dot-wreck{background:#c62828}
  .daiso-pin{display:flex;align-items:center;justify-content:center;width:34px;height:34px;filter:drop-shadow(0 2px 3px rgba(0,0,0,.48))}
  .daiso-pin svg{display:block;width:34px;height:34px;overflow:visible}
  .daiso-cluster{display:flex;align-items:center;justify-content:center;width:38px;height:38px;box-sizing:border-box;border:3px solid #fff;border-radius:50%;background:#e31b3d;color:#fff;box-shadow:0 2px 5px rgba(0,0,0,.45);font:800 12px/1 sans-serif}
  .daiso-key{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;margin-right:5px;border:2px solid #e31b3d;border-radius:50%;box-sizing:border-box;background:#fff;color:#e31b3d;font:900 9px/1 sans-serif;vertical-align:middle}
  .hanaro-pin{display:flex;align-items:center;justify-content:center;width:34px;height:34px;filter:drop-shadow(0 2px 3px rgba(0,0,0,.48))}
  .hanaro-pin svg{display:block;width:34px;height:34px;overflow:visible}
  .hanaro-cluster{display:flex;align-items:center;justify-content:center;width:38px;height:38px;box-sizing:border-box;border:3px solid #fff;border-radius:50%;background:#168447;color:#fff;box-shadow:0 2px 5px rgba(0,0,0,.45);font:800 12px/1 sans-serif}
  .hanaro-key{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;margin-right:5px;border:2px solid #168447;border-radius:50%;box-sizing:border-box;background:#168447;color:#fff;font:900 9px/1 sans-serif;vertical-align:middle}
  .locbtn svg{width:22px;height:22px;display:block;margin:auto}
  .pmodal-wrap{position:fixed;inset:0;z-index:3500;display:none;align-items:flex-end;justify-content:center}
  .pmodal-wrap.open{display:flex}
  .pmodal-bg{position:absolute;inset:0;background:rgba(0,0,0,.45)}
  .pmodal{position:relative;background:#fff;width:100%;max-width:460px;max-height:82vh;overflow:auto;border-radius:16px 16px 0 0;padding:20px 18px 24px;box-shadow:0 -6px 30px rgba(0,0,0,.25);animation:pmUp .25s ease}
  @keyframes pmUp{from{transform:translateY(30px);opacity:.6}to{transform:none;opacity:1}}
  @media(min-width:520px){.pmodal-wrap{align-items:center}.pmodal{border-radius:16px}}
  .pmodal-x{position:absolute;top:12px;right:12px;border:0;background:#eee;border-radius:50%;width:var(--mc-icon-target);height:var(--mc-icon-target);font-size:18px;cursor:pointer}
  .pmodal h3{margin:0 44px 8px 0;font-size:18px;color:#1b3a2b}
  #myModal .pmodal{max-width:760px;width:min(760px,calc(100% - 24px));padding:0;overflow:hidden}
  #myBody{height:min(680px,86vh);display:flex;flex-direction:column;color:#263238}
  .my-head{padding:20px 22px 14px;border-bottom:1px solid #e4eaed;background:#fff}
  .my-head h3{margin:0 38px 3px 0;font-size:20px}.my-head p{margin:0;color:#728087;font-size:12px}
  .my-tabs{display:flex;gap:2px;padding:0 18px;border-bottom:1px solid #dfe6e9;background:#fff;overflow-x:auto;flex:none}
  .my-tab{border:0;border-bottom:3px solid transparent;background:none;padding:13px 15px 11px;color:#66777f;font:700 13px sans-serif;white-space:nowrap;cursor:pointer}
  .my-tab.on{color:#0d5c78;border-bottom-color:#0d88a6}
  .my-pane{padding:18px 22px 28px;overflow:auto;flex:1;background:#f8fafb}
  .my-profile{display:flex;align-items:center;gap:13px;padding-bottom:17px;border-bottom:1px solid #dde5e8}
  .my-avatar{width:48px;height:48px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#0d6d79;color:#fff;font:800 19px sans-serif;flex:none}
  .my-profile b{font-size:17px}.my-profile span{display:block;color:#718087;font-size:12px;margin-top:3px}
  .my-section-title{margin:20px 0 9px;font:800 13px sans-serif;color:#37474f}
  .my-info-row,.my-list-row{display:flex;align-items:center;gap:12px;padding:12px 2px;border-bottom:1px solid #e2e8eb;min-width:0}
  .my-info-row span:first-child{width:88px;color:#718087;font-size:12px}.my-info-row b{font-size:13px}
  .my-nick-value{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0}.my-nick-value b{overflow-wrap:anywhere}.my-nick-note{margin:7px 0 0 100px;color:#718087;font-size:12px;line-height:1.45}.my-nick-form{display:flex;gap:7px;margin:10px 0 0 100px;flex-wrap:wrap}.my-nick-form[hidden]{display:none}.my-nick-form input{height:34px;min-width:140px;max-width:220px;box-sizing:border-box;border:1px solid #b8cbd1;border-radius:7px;padding:0 9px;font-size:13px}.my-nick-form button{height:34px}.my-nick-error{color:#c62828;font-size:12px;min-height:16px;margin:5px 0 0 100px}
  .my-stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-top:1px solid #dce4e7;border-bottom:1px solid #dce4e7;background:#fff}
  .my-stats.compact{grid-template-columns:repeat(2,minmax(0,1fr))}
  .my-stat{padding:15px 8px;text-align:center;border-right:1px solid #e3e9eb}.my-stat:last-child{border-right:0}
  .my-stat b{display:block;font-size:19px;color:#0d6478}.my-stat span{font-size:11px;color:#718087}
  .my-tools{display:flex;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap}
  .my-tools input,.my-tools select{height:36px;box-sizing:border-box;border:1px solid #ccd8dd;border-radius:6px;background:#fff;padding:0 10px;font-size:12px}
  .my-tools input{flex:1;min-width:150px}.my-toggle{font-size:12px;color:#52656e;margin-left:auto;white-space:nowrap}
  .my-list-row .my-list-main{min-width:0;flex:1;cursor:pointer}.my-list-main b{display:block;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.my-list-main small{color:#7c8b92;font-size:11px}
  .my-kind{width:32px;height:32px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#e8f2f4;flex:none;font-size:15px}
  .my-actions{display:flex;gap:4px;flex:none}.my-icon-btn{border:1px solid #ccd8dd;background:#fff;color:#52656e;border-radius:8px;min-width:var(--mc-icon-target);min-height:var(--mc-icon-target);padding:0 8px;cursor:pointer;font-size:12px}.my-icon-btn.del{color:#c62828;border-color:#ecc5c5}
  .my-withdraw-note{margin:9px 0 0;color:#64747c;font:12px/1.55 sans-serif;word-break:keep-all}.my-withdraw-note a{color:#087561;text-decoration:underline;text-underline-offset:2px}
  .my-empty{text-align:center;color:#829097;font-size:13px;padding:44px 12px}.my-empty b{display:block;color:#4c6068;margin-bottom:5px;font-size:14px}
  .my-diary-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:16px}.my-diary-stat{min-width:0;padding:15px;background:#fff;border:1px solid #dce7e8;border-radius:12px}.my-diary-stat span{display:block;color:#607780;font-size:12px}.my-diary-stat strong{display:block;margin-top:4px;color:#123f49;font-size:22px;line-height:1.2}.my-diary-stat small{font-size:12px;font-weight:600}.my-diary-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 0 10px}.my-diary-head h4{margin:0;color:#244951;font-size:15px}.my-diary-add{display:inline-flex;align-items:center;justify-content:center;min-height:40px;padding:0 15px;border:1px solid #087f77;border-radius:9px;background:#087f77;color:#fff;font-size:13px;font-weight:750;white-space:nowrap;cursor:pointer}.my-diary-add:hover,.my-diary-add:focus-visible{background:#066a64}.my-diary-table-wrap{width:100%;overflow-x:auto;border:1px solid #dce7e8;border-radius:12px;background:#fff}.my-diary-table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}.my-diary-table th{padding:12px;color:#607780;background:#f1f6f5;font-size:12px;font-weight:750;white-space:nowrap}.my-diary-table td{padding:0 12px;border-top:1px solid #e8eeee;vertical-align:middle}.my-diary-table tbody tr:hover{background:#f3faf8}.my-diary-table td:not(:nth-child(2)){white-space:nowrap}.my-diary-row{display:block;width:100%;min-height:48px;padding:10px 0;border:0;background:transparent;text-align:left;color:#164d58;font-size:13px;font-weight:750;cursor:pointer;overflow-wrap:anywhere}.my-diary-row:hover,.my-diary-row:focus-visible{text-decoration:underline;outline:2px solid #087f77;outline-offset:-2px}.my-diary-note{margin:10px 0 0;color:#6b7f83;font-size:11px;line-height:1.5}.my-diary-message{padding:24px 16px;color:#607780;text-align:center;font-size:13px}
  .my-diary-kind{display:none}
  .my-diary-tour-link{display:inline-flex;align-items:center;min-height:28px;margin:0 0 8px;padding:0 6px 0 0;border:0;background:transparent;color:#087f77;font-size:11px;font-weight:750;cursor:pointer}.my-diary-tour-link:hover{text-decoration:underline}.my-diary-tour-link:focus-visible{outline:2px solid #087f77;border-radius:4px}
  @media(max-width:620px){.my-diary-summary{gap:6px}.my-diary-stat{padding:11px 8px}.my-diary-stat span{font-size:11px}.my-diary-stat strong{font-size:17px}.my-diary-table{table-layout:fixed}.my-diary-table th,.my-diary-table td{padding-left:8px;padding-right:8px}.my-diary-table th:first-child{width:91px}.my-diary-table th:nth-child(3){width:86px}.my-diary-table th:nth-child(4),.my-diary-table td:nth-child(4){display:none}.my-diary-kind{display:block;margin-top:3px;color:#758a8d;font-size:11px;font-weight:500}}
  @media(max-width:620px){#myModal{height:100vh;height:100dvh;bottom:auto}#myModal .pmodal{width:100%;height:88%;max-height:calc(100% - env(safe-area-inset-top,0px) - 16px);box-sizing:border-box;border-radius:14px 14px 0 0}#myBody{height:100%}.my-head{padding:17px 16px 12px}.my-tabs{padding:0 7px}.my-tab{padding:12px 11px 10px}.my-pane{padding:14px 15px 24px}.my-stats{grid-template-columns:repeat(2,1fr)}.my-stat:nth-child(2){border-right:0}.my-stat:nth-child(-n+2){border-bottom:1px solid #e3e9eb}.my-stats.compact .my-stat{border-bottom:0}.my-tools{align-items:stretch}.my-toggle{width:100%;margin-left:0}.my-actions .label{display:none}.my-nick-note,.my-nick-form,.my-nick-error{margin-left:0}}
  #pmLinks{font-size:13px;margin-bottom:10px}
  .pm-memo{color:#556;font-size:13px;margin-top:6px}
  .course-segments{margin:12px 0 4px;border:1px solid #d9e6e2;border-radius:12px;background:#f8fbfa;overflow:hidden}
  .course-segments h3{margin:0;padding:10px 12px;color:#24463d;font-size:14px;line-height:1.4}
  .course-segments table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13px;font-variant-numeric:tabular-nums}
  .course-segments th,.course-segments td{padding:8px 12px;border-top:1px solid #e1ebe8;text-align:right;vertical-align:top}
  .course-segments th:first-child,.course-segments td:first-child{width:44%;text-align:left;overflow-wrap:anywhere}
  .course-segments th{color:#5c746d;font-size:12px;font-weight:700}
  .course-segments td{color:#24463d}
  @media(max-width:480px){.course-segments th,.course-segments td{padding:8px 7px;font-size:12px}.course-segments th:first-child,.course-segments td:first-child{padding-left:10px}}
  .pm-note{font-size:12.5px;font-weight:700;line-height:1.45;border-radius:8px;padding:7px 9px;margin:0 0 8px}
  .pm-note-warn{background:#fff4e5;color:#8a4b00;border:1px solid #ffd59e}
  .course-actions{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
  .course-btn{display:inline-flex;align-items:center;justify-content:center;gap:5px;border:1px solid #cbd8e5;background:#f7fbff;color:#154b86;border-radius:999px;padding:7px 11px;font:700 12px sans-serif;cursor:pointer;text-decoration:none;line-height:1}
  .course-btn.on{background:#1565c0;color:#fff;border-color:#1565c0}
  .course-btn.ghost{background:#fff;color:#455a64}
  .course-btn.danger{background:#fff;color:#c62828;border-color:#efb4b4}
  .course-btn.danger.on{background:#c62828;color:#fff;border-color:#c62828}
  .offline-base-row{gap:4px}
  .offline-base-row>span{display:flex;align-items:center;flex:1;min-width:0}
  .offline-make{display:inline-flex;align-items:center;justify-content:center;flex:none;height:26px;box-sizing:border-box;border:1px solid #4d8a94;border-radius:7px;background:#eef8f8;color:#0f6174;padding:0 7px;font:800 11px/1 sans-serif;white-space:nowrap;cursor:pointer;box-shadow:0 1px 2px rgba(0,0,0,.08)}
  .offline-banner{position:fixed;left:50%;top:max(9px,env(safe-area-inset-top,0px));transform:translateX(-50%);z-index:2100;display:none;align-items:center;gap:7px;max-width:calc(100vw - 180px);box-sizing:border-box;padding:7px 11px;border-radius:18px;background:#0f6174;color:#fff;font:800 12px/1.2 sans-serif;box-shadow:0 2px 9px rgba(0,0,0,.32);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
  .offline-banner.warn{background:#8b4b00}.offline-banner.on{display:flex}
  #offlineModal .pmodal{max-width:500px}
  .offline-status{border:1px solid #d5e2e5;background:#f2f8f8;border-radius:11px;padding:11px 12px;margin:10px 0;color:#345;font:13px/1.5 sans-serif}
  .offline-status b{display:block;color:#0f6174;font-size:14px}.offline-status small{display:block;color:#74858b;margin-top:2px}
  .offline-actions{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:10px 0 14px}
  .offline-actions button{border:0;border-radius:10px;padding:11px 8px;font:800 13px sans-serif;cursor:pointer}.offline-save{background:#0f6174;color:#fff}.offline-use{background:#e3f0f2;color:#0b5666}.offline-delete{grid-column:1/-1;background:#f3eeee;color:#a23b3b}
  .offline-actions button:disabled{opacity:.48;cursor:default}
  .offline-progress{height:6px;border-radius:6px;background:#dfe8ea;overflow:hidden;margin:8px 0;display:none}.offline-progress.on{display:block}.offline-progress i{display:block;width:0;height:100%;background:#00a2b8;transition:width .2s}
  .offline-guide{margin:12px 0 0;padding:12px 12px 12px 29px;border-top:1px solid #e4eaec;color:#344b52;font:13px/1.55 sans-serif}.offline-guide li{margin:5px 0;padding-left:2px}.offline-limit{margin-top:10px;padding:9px 10px;border-radius:9px;background:#fff7e0;color:#6c5100;font:12px/1.5 sans-serif}
  .pm-padmin{display:flex;flex-wrap:wrap;gap:6px}
  .pm-cat a[data-k="candidate"]{border-color:#ffb74d;color:#ef6c00}
  .pm-cat a[data-k="candidate"].on{background:#ff9800;color:#fff;border-color:#ff9800}
  .pm-editform{margin-top:8px}
  .pm-editform input,.pm-editform textarea{width:100%;box-sizing:border-box;padding:8px;border:1px solid #ccd;border-radius:8px;font-size:13.5px;margin-bottom:6px}
  .pe-cancel{cursor:pointer;color:#789;font-size:12.5px;margin-left:8px}
  .pm-adminbox{background:#e8f7f1;border-left:3px solid #00b894;border-radius:6px;padding:8px 10px;margin:8px 0;font-size:13px;white-space:pre-wrap;word-break:break-word}
  .pm-admedit{background:#00b894;color:#fff;border:0;border-radius:6px;padding:5px 10px;font-size:12px;cursor:pointer;margin:4px 0 8px}
  .pm-cmts-h{font-weight:700;font-size:14px;border-top:1px solid #eee;padding-top:12px;margin-top:8px}
  .pm-cmts{margin:8px 0}
  .pm-cmt{padding:7px 0;border-bottom:1px solid #f0f0f0}
  .pm-cmt-h b{font-size:12.5px;color:#1565c0}
  .pm-cmt-t{font-size:10.5px;color:#aab}
  .pm-cmt-b{font-size:13.5px;color:#222;margin-top:2px;white-space:pre-wrap;word-break:break-word}
  .pm-cmt-img{margin-top:5px}
  .pm-cmt-img img{max-width:130px;max-height:130px;border-radius:8px;cursor:pointer;border:1px solid #e3e3e3}
  .pm-cmt-adm{float:right}
  .pm-cmt-adm button{font:inherit;font-size:11px;cursor:pointer;margin-left:8px;border:0;background:none;padding:2px 3px}
  .pm-empty{color:#999;font-size:13px;padding:10px 0}
  .pm-form{display:flex;gap:6px;margin-top:8px;align-items:flex-end}
  .pm-form #pmInput{flex:1;min-width:0;box-sizing:border-box;min-height:64px;padding:9px;border:1px solid #ccc;border-radius:8px;font:14px/1.45 sans-serif;resize:vertical}
  .pm-form button{background:#1565c0;color:#fff;border:0;border-radius:8px;padding:9px 14px;font-weight:700;cursor:pointer}
  .pm-photo{flex:none;cursor:pointer;font-size:18px;padding:6px 8px;border:1px solid #ccc;border-radius:8px;background:#fafafa}
  .pm-photo.on{background:#e3f0fc;border-color:#1565c0}
  .pm-photo input{display:none}
  #pmPhotoPrev,#sgPhotoPrev{margin-top:6px}
  .pm-prev{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:#667}
  .pm-prev img{width:42px;height:42px;object-fit:cover;border-radius:6px}
  .pm-prev a{color:#c62828;cursor:pointer;font-weight:700}
  .sg-photo{display:inline-block;margin-top:10px;cursor:pointer;font-size:13px;color:#1565c0;border:1px dashed #9bc;border-radius:9px;padding:8px 12px}
  .sg-photo.on{background:#e8f1fc;border-style:solid}
  .sg-photo input{display:none}
  #imgLightbox{position:fixed;inset:0;z-index:5000;background:rgba(0,0,0,.85);display:none;align-items:center;justify-content:center;cursor:zoom-out}
  #imgLightbox img{max-width:94vw;max-height:92vh;border-radius:8px}
  #pmMsg{font-size:12px;color:#888;margin-top:6px;min-height:14px}
  #sgBody h3{margin:0 30px 8px 0;font-size:18px;color:#1b3a2b}
  .sg-addr{font-size:13px;color:#445;background:#f3f7f4;border-radius:9px;padding:9px 12px;margin:4px 0 14px;word-break:break-all}
  .review-location-pin{display:grid;place-items:center;width:30px;height:30px;border:3px solid #fff;border-radius:50%;background:#e24631;color:#fff;box-shadow:0 2px 9px #0009;font-size:19px;font-weight:900}
  .review-location-tip{background:#fff;border:2px solid #e24631;border-radius:8px;box-shadow:0 2px 9px #0005;color:#173530;font-size:12px;font-weight:800;white-space:nowrap}
  .sg-label{font-size:12.5px;color:#778;font-weight:700;margin-bottom:6px}
  .seg{display:flex;gap:8px;margin-bottom:14px}
  .seg-b{flex:1;padding:12px;border:1.5px solid #d6dee2;background:#fff;border-radius:11px;font:600 14px sans-serif;cursor:pointer;color:#456}
  .seg-b.on{border-color:#1565c0;background:#e8f1fc;color:#0d47a1}
  .course-character-row{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 12px}
  .course-character-row button{min-height:36px;padding:7px 10px;border:1px solid #cbded7;border-radius:8px;background:#fff;color:#365d50;font:700 12px sans-serif;cursor:pointer}
  .course-character-row button[aria-pressed="true"]{border-color:#087e74;background:#e8f6f0;color:#087e74}
  .course-character-icon{display:inline-grid;place-items:center;width:24px;height:24px;margin-right:6px;border-radius:7px;background:#e9f4f6;color:#216780;font:800 16px/1 sans-serif;vertical-align:middle}
  .course-character-icon[data-water="flowing"]{background:#eaf0ff;color:#4b61a5}
  .course-character-icon[data-water="rapid"]{background:#fff1e8;color:#ae542e}
  .course-character-meta{color:#5c7169;font:600 12px/1.4 sans-serif}
  @media(max-width:600px){#cmBody .seg{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}#cmBody .seg-b{min-width:0}}
  #sgText{width:100%;box-sizing:border-box;padding:11px;border:1px solid #ccd;border-radius:11px;font-size:14px;resize:vertical;font-family:inherit}
  #sgName,#sgType{width:100%;box-sizing:border-box;padding:11px;border:1px solid #ccd;border-radius:11px;font-size:14px;margin-bottom:14px;background:#fff}
  .sg-submit{width:100%;margin-top:13px;background:#1565c0;color:#fff;border:0;border-radius:11px;padding:14px;font:700 15px sans-serif;cursor:pointer}
  .sg-submit:active{transform:translateY(1px)}
  #sgMsg{font-size:13px;color:#1b8a5a;margin-top:9px;min-height:18px;text-align:center}
  #cmBody h3{margin:2px 30px 12px 0;font-size:18px;color:#1b3a2b}
  .cm-stat{font-size:14px;color:#445;background:#eef6f0;border:1px solid #d6e8dc;border-radius:11px;padding:11px 12px;margin:0 0 15px;text-align:center}
  .cm-stat b{font-size:21px;color:#176a3a;margin-right:2px}
  #cmName{width:100%;box-sizing:border-box;padding:12px;border:1px solid #ccd;border-radius:11px;font-size:14px}
  .cm-quick{font-size:12.5px;color:#667;margin-top:9px}
  .cm-quick a{color:#1565c0;cursor:pointer;font-weight:700;text-decoration:underline}
  .cm-note{font-size:11.5px;color:#8a93a0;margin-top:7px}
  .cm-note b{color:#d500f9}
  .wp-list{max-height:min(48vh,420px);overflow-y:auto;margin:14px 0;border:1px solid #d8e5df;border-radius:12px}
  .wp-row{padding:11px 12px;border-bottom:1px solid #e8efeb}
  .wp-row-label,.wp-leg,.wp-actions{display:flex;align-items:center;justify-content:space-between;gap:8px}
  .wp-row-label{font-size:14px;color:#203d33}
  .wp-leg{margin-top:8px;color:#667a73;font-size:12px}
  .wp-row .course-btn,.wp-actions .course-btn{min-height:34px;padding:7px 10px;font-size:12px;white-space:normal;text-align:center}
  .wp-name,.cm-waypoint-row input{box-sizing:border-box;width:100%;min-width:0;min-height:38px;padding:8px 10px;border:1px solid #cbded7;border-radius:8px;background:#fff;color:#203d33;font:600 13px sans-serif}
  .wp-name{margin:7px 0 2px}.cm-waypoint-list{max-height:180px;overflow-y:auto;margin:6px 0 12px}.cm-waypoint-row{display:grid;grid-template-columns:70px minmax(0,1fr);align-items:center;gap:8px;margin-bottom:6px;font:600 12px sans-serif;color:#456}
  .wp-actions .sg-submit{width:auto;min-height:40px;margin:0;padding:9px 18px}
  @media(max-width:600px){.wp-leg{flex-wrap:wrap}.wp-leg .course-btn{width:100%}.wp-list{max-height:42vh}}
  .cm-palette{display:grid;grid-template-columns:repeat(8,32px);gap:8px;margin:6px 0 13px}
  .cm-color{width:32px;height:32px;border:3px solid #fff;border-radius:50%;box-shadow:0 0 0 1px #b9c4ca;cursor:pointer;padding:0;position:relative}
  .cm-color.on{box-shadow:0 0 0 3px #263238}
  .cm-color.on::after{content:'✓';position:absolute;inset:0;color:#fff;font:800 16px/26px sans-serif;text-shadow:0 1px 3px rgba(0,0,0,.7)}
  #cmMsg{font-size:13px;color:#c0392b;margin-top:9px;min-height:18px;text-align:center}
  .noticebtn{position:relative;cursor:pointer;font:600 13px/1.25 sans-serif;background:#fff;color:#222;border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.3);white-space:nowrap;user-select:none}
  .noticebtn,.obsbtn{display:grid;grid-template-columns:22px 64px;column-gap:4px;align-items:center;justify-content:center;width:112px;min-width:112px;min-height:var(--mc-control-height);padding:7px 10px;box-sizing:border-box}
  .map-action-icon{display:block;width:22px;text-align:center;line-height:1}
  .map-action-label{display:block;text-align:left;line-height:1.25}
  .nt-badge{position:absolute;top:-7px;right:-7px;min-width:17px;height:17px;padding:0 4px;border-radius:9px;background:#e53935;color:#fff;font:700 10px/17px sans-serif;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.35)}
  .news-tabs{display:flex;gap:7px;margin:0 34px 15px 0}
  .news-tabs button{flex:1;min-height:40px;border:1px solid #d9e5df;border-radius:9px;background:#fff;color:#526a60;font:700 13px sans-serif;cursor:pointer}
  .news-tabs button[aria-selected="true"]{border-color:#087e74;background:#e6f5ef;color:#087e74}
  #noticeModal [hidden]{display:none!important}
  .recent-section{margin:14px 0 0}
  .recent-section h4{margin:0 0 7px;color:#456256;font:700 13px sans-serif}
  .recent-item{display:flex;align-items:center;gap:10px;width:100%;min-height:56px;padding:10px 9px;border:0;border-top:1px solid #e5eee9;background:#fff;color:#1f3e34;text-align:left;cursor:pointer}
  .recent-item:hover,.recent-item:focus-visible{background:#f0f8f4}
  .recent-item-icon{display:grid;place-items:center;flex:none;width:33px;height:33px;border-radius:9px;background:#eaf4ef;color:#087e74;font-size:16px}
  .recent-item-main{min-width:0;flex:1}
  .recent-item-main b{display:block;font:700 13px/1.35 sans-serif;overflow-wrap:anywhere}
  .recent-item-main small{display:block;margin-top:3px;color:#71847a;font:11px/1.3 sans-serif}
  .recent-empty{padding:12px 4px;color:#75877d;font:12px/1.4 sans-serif}
  #ntBody h3{margin:0 30px 10px 0;font-size:18px;color:#1b3a2b}
  .nt-write{background:#f3f7f4;border-radius:10px;padding:11px;margin-bottom:14px}
  .nt-write input,.nt-write textarea{width:100%;box-sizing:border-box;padding:10px;border:1px solid #ccd;border-radius:9px;font-size:14px;margin-bottom:7px;font-family:inherit}
  .nt-item{border:1px solid #eee;border-radius:12px;padding:13px;margin-bottom:12px}
  .nt-h{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
  .nt-h b{font-size:15.5px;color:#13312a}
  .nt-date{font-size:11.5px;color:#8a98a0;white-space:nowrap}
  .nt-del{color:#c62828;cursor:pointer;margin-left:6px;text-decoration:none}
  .nt-body{font-size:14px;color:#333;margin:7px 0;white-space:pre-wrap;word-break:break-word;line-height:1.55}
  .nt-reply{font-size:13px;color:#445;padding:5px 0 5px 11px;border-left:2px solid #cfe0d8;margin:4px 0;word-break:break-word}
  .nt-reply b{color:#1565c0}
  .nt-reply-del{color:#c62828;cursor:pointer;font-size:12px;margin-left:8px;text-decoration:none}
  .nt-replyform{display:flex;gap:6px;margin-top:8px}
  .nt-replyform input{flex:1;min-width:0;padding:9px;border:1px solid #ccd;border-radius:9px;font-size:13.5px}
  .nt-reply-btn{background:#1565c0;color:#fff;border:0;border-radius:9px;padding:9px 13px;font-weight:700;cursor:pointer;white-space:nowrap}
  .nt-edit{color:#1565c0;cursor:pointer;margin-left:6px;text-decoration:none}
  .nt-wbtns{display:flex;gap:7px}
  .nt-wbtns .sg-submit{flex:1;margin-top:0}
  .nt-cancel{flex:none;background:#eef1f3;color:#456;border:0;border-radius:11px;padding:0 18px;font:700 14px sans-serif;cursor:pointer}
  /* TRIPCSS */
  #tripbar{position:absolute;left:50%;transform:translateX(-50%);bottom:18px;bottom:max(18px,calc(env(safe-area-inset-bottom,0px) + 12px));z-index:1200;display:none;flex-direction:column;align-items:center;gap:8px;width:min(440px,calc(100vw - 24px))}
  html.tour-mode #tripbar{display:flex}
  .tour-entry{display:flex;align-items:center;gap:5px;width:max-content;min-height:var(--mc-control-height);box-sizing:border-box;margin:8px auto 0;padding:9px 12px;border:0;border-radius:18px;background:#0c7d74;color:#fff;font:800 12.5px/1 sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.28);cursor:pointer}
  .tour-entry span{font-size:10px;opacity:.78}.tour-entry:focus-visible{outline:3px solid #fee500;outline-offset:2px}
  html.tour-mode .tour-entry{background:#fff;color:#174c48}
  .trip-gps{display:none;width:100%;box-sizing:border-box;padding:6px 11px;border-radius:9px;background:rgba(10,55,51,.93);color:#fff;font:700 11px/1.35 sans-serif;text-align:center}
  #tripbar.rec .trip-gps{display:block}.trip-gps.warn{background:#a84a1c}.trip-gps.bad{background:#b71c1c}
  .trip-live{display:none;width:100%;box-sizing:border-box;background:rgba(20,32,38,.92);color:#fff;border-radius:14px;padding:10px 12px;grid-template-columns:repeat(4,1fr);gap:6px;box-shadow:0 4px 16px rgba(0,0,0,.32);backdrop-filter:blur(5px)}
  #tripbar.rec .trip-live{display:grid}
  .trip-live>div{text-align:center;min-width:0}.trip-live b{display:block;font:800 15px/1.2 sans-serif;white-space:nowrap}.trip-live small{display:block;margin-top:3px;color:#cfd8dc;font:10.5px/1.2 sans-serif;white-space:nowrap}
  .trip-live .trip-course-title{grid-column:1/-1;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:800 12px/1.25 sans-serif;color:#b3e5fc;padding-bottom:3px;border-bottom:1px solid rgba(255,255,255,.15)}
  .trip-actions{display:flex;align-items:center;justify-content:center;gap:7px}
  .tb-start{background:#ff3d00;color:#fff;border:0;border-radius:24px;padding:13px 20px;font:800 15px sans-serif;box-shadow:0 4px 14px rgba(255,61,0,.45);cursor:pointer;white-space:nowrap}
  #tripbar.rec .tb-start{background:#d32f2f;animation:recpulse 1.4s ease-in-out infinite}
  #tripbar.paused .tb-start{animation:none}
  .tb-pause,.tb-refresh{display:none;background:#fff;color:#263238;border:0;border-radius:24px;padding:12px 14px;font:700 13px sans-serif;box-shadow:0 3px 12px rgba(0,0,0,.25);cursor:pointer;white-space:nowrap}
  #tripbar.rec .tb-pause,#tripbar.rec .tb-refresh{display:inline-block}
  @keyframes recpulse{0%,100%{box-shadow:0 4px 14px rgba(211,47,47,.5)}50%{box-shadow:0 4px 22px rgba(211,47,47,.9)}}
  .tb-log{background:#fff;color:#1b3a2b;border:0;border-radius:24px;padding:13px 16px;font:700 14px sans-serif;box-shadow:0 3px 12px rgba(0,0,0,.25);cursor:pointer}
  .tm-tabs{display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap}
  .tm-tab{background:#eef2f0;border:0;border-radius:14px;padding:6px 11px;font:600 12.5px sans-serif;cursor:pointer}
  .tm-tab.on{background:#1565c0;color:#fff}
  .tm-item{padding:9px 0;border-bottom:1px solid #eee;display:flex;justify-content:space-between;align-items:center;gap:8px}
  .tm-item .ti-main{cursor:pointer;flex:1;min-width:0}
  .tm-item .ti-t{font-weight:700;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .tm-item .ti-s{font-size:12px;color:#777}
  .tm-btn{background:#eef2f0;border:0;border-radius:7px;padding:5px 9px;font-size:12px;cursor:pointer;white-space:nowrap}
  .tm-btn.on{background:#03C75A;color:#fff}
  .tm-btn.del{color:#c62828}
  .tm-stat{display:flex;gap:10px;margin:12px 0}
  .tm-stat>div{background:#f3f7f4;border-radius:10px;padding:11px 8px;text-align:center;flex:1}
  .tm-time-stat{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  .tm-stat b{display:block;font-size:19px;color:#1b3a2b}
  .tm-stat span{font-size:11px;color:#778}
  .tm-row{display:flex;gap:6px;margin-top:10px}
  .tm-row input{flex:1;min-width:0;padding:9px;border:1px solid #ccc;border-radius:8px;font-size:14px}
  .tm-save{background:#1565c0;color:#fff;border:0;border-radius:8px;padding:9px 16px;font-weight:700;cursor:pointer}
  .tm-toggle{display:flex;align-items:center;gap:7px;font-size:13px;margin:10px 0;color:#334}
  .tm-rank{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid #f0f0f0}
  .tm-rank .rk{width:22px;text-align:center;font-weight:800;color:#1565c0}
  .tm-empty{color:#999;font-size:13px;padding:14px 0;text-align:center}
  .tm-start-course{width:100%;box-sizing:border-box;padding:11px;border:1px solid #ccd;border-radius:9px;background:#fff;font-size:14px;margin:8px 0}
  .tm-note{font-size:12.5px;line-height:1.5;color:#60747c;background:#eef6f8;border-radius:9px;padding:9px 10px;margin:8px 0}
  .tm-choice{width:100%;border:0;border-radius:10px;padding:13px 12px;font:800 14px sans-serif;cursor:pointer}.tm-choice.pick{background:#1565c0;color:#fff}.tm-choice.free{margin-top:8px;background:#edf2f4;color:#43545c}
  .tm-choice:disabled{opacity:.45;cursor:not-allowed}
  .tm-course-selected{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:8px 0;padding:9px 10px;border-radius:9px;background:#e9f5f2;color:#174c48;font:700 12.5px/1.4 sans-serif}
  .tm-course-selected span{min-width:0;overflow-wrap:anywhere}.tm-course-selected button{flex:none;border:0;background:transparent;color:#1565c0;font:700 12px sans-serif;cursor:pointer}
  .tm-course-panel{margin:8px 0;padding:9px;border:1px solid #d6e4e1;border-radius:10px;background:#fff}
  .tm-course-panel input{box-sizing:border-box;width:100%;padding:9px;border:1px solid #bdcfcb;border-radius:8px;font:14px sans-serif}
  .tm-course-results{max-height:min(32vh,260px);overflow-y:auto;margin-top:6px}
  .tm-course-result{display:block;width:100%;padding:10px 7px;border:0;border-bottom:1px solid #edf1ef;background:#fff;text-align:left;cursor:pointer}
  .tm-course-result b{display:block;color:#1b3a2b;font:700 13px/1.4 sans-serif}.tm-course-result small{color:#60747c;font:12px/1.4 sans-serif}
  html.tour-mode .leaflet-control-layers.lc-collapsed{margin-bottom:var(--tour-bar-clearance,80px)!important}
  body.legend-open #tripbar{visibility:hidden;pointer-events:none}
  body.legend-open #hint{display:none}
  /* /TRIPCSS */
  .authbox{font:600 13px sans-serif}
  .authbox button{box-sizing:border-box;min-height:var(--mc-control-height);background:#FEE500;color:#191600;border:0;border-radius:8px;padding:8px 12px;cursor:pointer;box-shadow:0 1px 4px rgba(0,0,0,.3)}
  .authbox .who{display:inline-flex;align-items:center;box-sizing:border-box;min-height:var(--mc-control-height);background:#fff;border-radius:8px;padding:7px 10px;box-shadow:0 1px 4px rgba(0,0,0,.3);max-width:46vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .authbox .who a{color:#1565c0;margin-left:8px;text-decoration:none;cursor:pointer}
  .authbox .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#2ecc71;margin-right:6px;vertical-align:middle}
  .map-quick-links{display:flex;align-items:center;justify-content:flex-end;gap:8px;max-width:calc(100vw - 20px)}
  .naver-cafe-btn,.openchat-btn,.paddling-school-btn{display:flex;align-items:center;justify-content:center;gap:5px;min-height:var(--mc-control-height);box-sizing:border-box;border-radius:18px;padding:9px 12px;text-decoration:none!important;font:700 12.5px/1 sans-serif;white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,.28);transition:transform .12s,box-shadow .12s}
  .naver-cafe-btn{background:#e9f8ee;color:#11643b!important;border:1px solid #a8dbc0}
  .naver-cafe-mark{display:grid;place-items:center;flex:none;width:17px;height:17px;border-radius:4px;background:#03a94f;color:#fff;font:900 11px/1 sans-serif}
  .openchat-btn{background:#FEE500;color:#191600!important;border:0}
  .paddling-school-btn{background:#e1f8ef;color:#075d4c!important;border:1px solid #95d9c2}
  .naver-cafe-btn:hover,.naver-cafe-btn:focus,.openchat-btn:hover,.openchat-btn:focus,.paddling-school-btn:hover,.paddling-school-btn:focus{transform:translateY(-1px);box-shadow:0 4px 11px rgba(0,0,0,.32);outline:2px solid #0c7d74;outline-offset:2px}
  #pcTopbar,#pcDock{display:none}
  @media(min-width:1024px){
    html.pc-dock-ready:not(.tour-mode) #map{top:64px;left:296px;width:calc(100% - 296px);height:calc(var(--app-height) - 64px)}
    html.pc-dock-ready.pc-dock-collapsed:not(.tour-mode) #map{left:0;width:100%}
    html.pc-dock-ready:not(.tour-mode) #pcTopbar{position:fixed;z-index:1400;top:0;left:0;right:0;height:64px;box-sizing:border-box;display:flex;align-items:center;gap:12px;padding:0 14px;background:#fff;border-bottom:1px solid #dce8e2;box-shadow:0 2px 8px rgba(12,45,36,.1)}
    html.pc-dock-ready:not(.tour-mode) #pcDock{position:fixed;z-index:1350;top:64px;bottom:0;left:0;width:296px;box-sizing:border-box;display:flex;flex-direction:column;background:#fff;border-right:1px solid #dce8e2;color:#1b3d35;font:13px/1.45 sans-serif}
    html.pc-dock-ready.pc-dock-collapsed:not(.tour-mode) #pcDock{display:none}
    #pcTopbar .pc-brand{display:flex;align-items:center;gap:7px;flex:none;color:#123b32;text-decoration:none;font:800 18px/1 sans-serif;white-space:nowrap}
    #pcTopbar .pc-brand-mark{display:block;width:29px;height:29px;border-radius:8px}
    #pcTopbar .pc-dock-toggle{flex:none;min-height:40px;padding:0 10px;border:1px solid #bfd8ce;border-radius:9px;background:#f7fbf9;color:#176558;font:700 12px sans-serif;cursor:pointer;white-space:nowrap}
    #pcTopbar .pc-dock-toggle:hover,#pcTopbar .pc-dock-toggle:focus-visible,#pcDock .pc-dock-close:hover,#pcDock .pc-dock-close:focus-visible{background:#e0f3ec;outline:2px solid #087e74;outline-offset:1px}
    #pcTopbar .pc-search-slot{flex:0 1 225px;min-width:165px}
    #pcTopbar .search{position:relative;width:100%;box-sizing:border-box;margin:0;padding:0;background:none;box-shadow:none;font:inherit}
    #pcTopbar #srchForm{display:flex;align-items:center;gap:4px}
    #pcTopbar .search input{width:100%;max-width:none;min-width:0;background:#f5f9f7}
    #pcTopbar .search button{flex:none;margin-left:0}
    #pcTopbar #srchRes:not(:empty){position:absolute;top:calc(100% + 8px);left:0;width:min(365px,calc(100vw - 24px));max-height:min(60vh,510px);box-sizing:border-box;overflow:auto;padding:10px 12px;background:#fff;border:1px solid #dce8e2;border-radius:12px;box-shadow:0 8px 25px rgba(0,0,0,.2)}
    #pcTopbar .pc-nav{display:flex;align-items:center;gap:3px;min-width:0;white-space:nowrap}
    #pcTopbar .pc-nav button{box-sizing:border-box;min-height:40px;padding:0 9px;border:0;border-radius:9px;background:transparent;color:#315a50;font:700 12.5px sans-serif;cursor:pointer;white-space:nowrap}
    #pcTopbar .pc-nav button.current{background:#e4f5ef;color:#087c71}
    #pcTopbar #tourEntry{width:auto;min-height:40px;margin:0;padding:0 9px;border-radius:9px;background:transparent;color:#315a50;box-shadow:none;font:700 12.5px sans-serif}
    #pcTopbar #tourEntry span{display:none}
    #pcTopbar .pc-right{display:flex;align-items:center;gap:7px;margin-left:auto;min-width:0}
    #pcTopbar .map-quick-links{gap:5px;max-width:none}
    #pcTopbar .naver-cafe-btn,#pcTopbar .openchat-btn,#pcTopbar .paddling-school-btn{min-height:40px;padding:7px 9px;border-radius:9px;box-shadow:none;font-size:12px}
    #pcTopbar #authbox{margin:0;white-space:nowrap;font-size:12px}
    #pcTopbar #authbox .who{max-width:150px;box-shadow:none;border:1px solid #dce8e2}
    #pcTopbar #authbox button{box-shadow:none}
    #pcDock .pc-dock-head{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:12px 16px;font-size:17px;font-weight:800}
    #pcDock .pc-dock-close{min-height:36px;padding:0 9px;border:1px solid #bfd8ce;border-radius:8px;background:#fff;color:#176558;font:700 12px sans-serif;cursor:pointer}
    #pcDock .pc-filters{display:flex;gap:5px;flex-wrap:wrap;padding:0 16px 13px}
    #pcDock .pc-filters button{min-height:32px;padding:5px 9px;border:0;border-radius:17px;background:#f1f6f3;color:#526d61;font:700 12px sans-serif;cursor:pointer}
    #pcDock .pc-filters button[aria-pressed=true]{background:#e0f3ec;color:#087c71}
    #pcDock .pc-course-list{min-height:0;flex:1;overflow-y:auto;padding:0 10px;overscroll-behavior:contain}
    #pcDock .pc-course-item{display:block;width:100%;min-height:63px;padding:10px 7px;border:0;border-top:1px solid #e5eee8;background:#fff;color:#173d33;text-align:left;cursor:pointer}
    #pcDock .pc-course-item[aria-current=true]{background:#eaf7f2;border-radius:8px}
    #pcDock .pc-course-item b{display:block;font-size:13px;line-height:1.35;overflow-wrap:anywhere}
    #pcDock .pc-course-item small{display:block;margin-top:4px;color:#71857b;font-size:11px}
    #pcDock .pc-course-empty{padding:14px 7px;color:#72867e}
    #pcDock .pc-dock-detail{padding:13px 16px;border-top:1px solid #dce8e2;background:#fbfdfc}
    #pcDock .pc-dock-detail .pc-detail-label{color:#087c71;font-size:11px;font-weight:700}
    #pcDock .pc-dock-detail strong{display:block;margin:5px 0 7px;font-size:15px;line-height:1.35;overflow-wrap:anywhere}
    #pcDock .pc-dock-detail .pc-detail-km{font-size:18px;font-weight:800}
    #pcDock .pc-dock-detail .pc-detail-actions{display:flex;gap:7px;margin-top:10px}
    #pcDock .pc-dock-detail button{flex:1;min-height:36px;padding:6px;border:1px solid #b9d8cc;border-radius:8px;background:#fff;color:#176558;font:700 12px sans-serif;cursor:pointer}
    #pcDock .pc-dock-detail button:first-child{border-color:#087e74;background:#087e74;color:#fff}
    #pcDock .pc-dock-detail button:disabled{opacity:.45;cursor:default}
    #pcDock .pc-measure-slot{padding:10px 16px 14px;border-top:1px solid #dce8e2}
    #pcDock #measBtnBox{width:100%;min-height:42px;box-shadow:none;border:1px solid #087e74;border-radius:9px;background:#087e74;color:#fff}
    #pcDock #measBtnBox .meas-sub{color:#e0f5ee}
    #pcDock #measModeBtn{width:100%;margin-top:7px;box-shadow:none}
  }
  #gate{position:fixed;inset:0;z-index:3000;display:flex;align-items:flex-end;justify-content:flex-end;overflow:hidden;box-sizing:border-box;padding:24px;
    background:linear-gradient(90deg,rgba(5,27,23,.56) 0%,rgba(5,27,23,.12) 48%,rgba(5,27,23,.3) 100%)}
  #gate::before{content:"";position:absolute;inset:0;pointer-events:none;background:linear-gradient(180deg,rgba(5,27,23,.16),transparent 38%,rgba(5,27,23,.22))}
  #gate::after{content:none}
  body.gate-open .leaflet-top>.leaflet-control:not(#openChatCtl),body.gate-open .leaflet-control-layers,body.gate-open #hint{opacity:0;visibility:hidden;pointer-events:none}
  body.gate-open .leaflet-top.leaflet-right{z-index:3101;pointer-events:none}
  body.gate-open #openChatCtl{pointer-events:auto}
  .gate-brand{position:absolute;z-index:2;top:26px;left:28px;display:flex;align-items:center;gap:11px;color:#fff;text-shadow:0 2px 10px rgba(0,0,0,.55)}
  .gate-brand-name{font:800 23px/1 sans-serif;letter-spacing:-.5px}
  .gate-brand .beta-tag{vertical-align:2px}
  .gate-hero-copy{position:absolute;z-index:2;left:30px;bottom:52px;max-width:470px;color:#fff;text-shadow:0 2px 14px rgba(0,0,0,.7)}
  .gate-map-badge{display:inline-flex;align-items:center;gap:6px;margin-bottom:12px;padding:7px 10px;border-radius:9px;background:rgba(7,45,37,.78);font:700 11px sans-serif;backdrop-filter:blur(5px)}
  .gate-hero-copy h1{margin:0;font:800 34px/1.24 sans-serif;letter-spacing:-1.2px}
  .gate-hero-copy p{margin:10px 0 0;font:500 14px/1.45 sans-serif;opacity:.92}
  .gate-card{position:relative;z-index:3;background:rgba(255,255,255,.96);backdrop-filter:blur(9px);border-radius:24px;
    padding:22px 22px 20px;max-width:410px;width:calc(100% - 48px);text-align:center;box-shadow:0 20px 58px rgba(5,31,25,.38);animation:gateIn .5s ease}
  @keyframes gateIn{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
  .gate-logo{width:54px;height:54px;border-radius:17px;display:flex;align-items:center;justify-content:center;
    background:linear-gradient(150deg,#2196f3,#00b894);box-shadow:0 8px 20px rgba(0,150,180,.35);animation:floaty 3s ease-in-out infinite}
  .canoe-ico{width:40px;height:auto;filter:drop-shadow(0 2px 3px rgba(0,0,0,.18))}
  @keyframes floaty{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}
  .gate-feats{list-style:none;margin:0 0 14px;padding:0;text-align:left}
  .gate-feats li{display:flex;align-items:center;gap:11px;margin:0 0 9px;font:700 13px/1.35 sans-serif;color:#263c35}
  .gate-feats li span:first-child{width:35px;height:35px;flex:none;border-radius:11px;background:#eef5f1;display:flex;align-items:center;justify-content:center;font-size:17px}
  .gate-feats small{display:block;margin-top:2px;color:#788b84;font:500 10.5px/1.35 sans-serif}
  .gate-openchat{display:flex;align-items:center;gap:10px;margin:4px 0 12px;padding:11px 12px;border:1px solid #ead474;border-radius:14px;background:#fffbea;color:#26352f;text-align:left;text-decoration:none}
  .gate-openchat>span:first-child{display:flex;align-items:center;justify-content:center;width:36px;height:36px;flex:none;border-radius:12px;background:#fee500;font-size:17px}
  .gate-openchat b{display:block;font:700 12.5px/1.25 sans-serif}.gate-openchat small{display:block;margin-top:3px;color:#74817d;font:10.5px/1.35 sans-serif}.gate-openchat .go-arr{margin-left:auto;color:#66736f;font-size:16px}
  .kakao-btn{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;background:#FEE500;color:#191600;border:0;
    border-radius:12px;padding:14px 18px;font:700 15.5px sans-serif;cursor:pointer;box-shadow:0 6px 16px rgba(254,229,0,.5);transition:transform .08s}
  .kakao-btn:active{transform:translateY(1px)}
  .kakao-ico{width:20px;height:20px;fill:#191600}
  .gate-card>small{display:block;margin-top:11px;color:#8c9a95;font-size:11px}
  .beta-tag{display:inline-block;background:#ff7043;color:#fff;font:700 10px sans-serif;padding:2px 7px;border-radius:8px;vertical-align:middle;margin-left:7px}
  .gate-warn{display:flex;gap:8px;text-align:left;background:#fff8e1;border-radius:10px;padding:8px 10px;margin:0 0 12px;font:11px/1.45 sans-serif;color:#6d4c00}
  .gate-warn span:first-child{flex:none}
  body.member-blocked #map{visibility:hidden}
  #memberBlocked{position:fixed;inset:0;z-index:4100;display:none;align-items:center;justify-content:center;box-sizing:border-box;padding:20px;background:#f1f7f4;color:#193a31}
  body.member-blocked #memberBlocked{display:flex}
  .member-block-card{width:min(420px,100%);box-sizing:border-box;padding:28px 24px;border:1px solid #d8e7df;border-radius:22px;background:#fff;box-shadow:0 14px 40px rgba(24,58,45,.12);text-align:center}
  .member-block-icon{display:flex;align-items:center;justify-content:center;width:58px;height:58px;margin:0 auto 14px;border-radius:18px;background:#e5f6ef;font-size:27px}
  .member-block-card h2{margin:0 0 10px;font:800 21px/1.3 sans-serif;word-break:keep-all}
  .member-block-card p{margin:0;color:#526b60;font:13.5px/1.65 sans-serif;word-break:keep-all}
  .member-block-mail{display:inline-flex;align-items:center;justify-content:center;min-height:44px;box-sizing:border-box;margin-top:20px;padding:10px 16px;border-radius:12px;background:#087561;color:#fff!important;text-decoration:none;font:700 13px sans-serif}
  .member-block-retry{display:block;margin:12px auto 0;padding:8px 10px;border:0;background:transparent;color:#42675a;font:700 12px sans-serif;text-decoration:underline;cursor:pointer}
  .member-block-mail[hidden],.member-block-retry[hidden]{display:none}
  .admin-badge{position:relative;float:right;clear:both;z-index:3100;display:flex;align-items:center;justify-content:center;gap:8px;box-sizing:border-box;max-width:calc(100vw - 20px);margin:6px 10px 0;background:#263238;color:#fff;padding:7px 13px;border-radius:22px;font:700 12.5px/1.2 sans-serif;white-space:nowrap;box-shadow:0 4px 14px rgba(0,0,0,.3)}
  .admin-badge .ab-dot{width:8px;height:8px;border-radius:50%;background:#69f0ae;box-shadow:0 0 6px #69f0ae}
  .admin-badge a{color:#80d8ff;text-decoration:none;cursor:pointer;margin-left:4px}
  @media(max-width:520px){.admin-badge{gap:6px;padding:7px 10px;font-size:11.5px}.admin-badge a{margin-left:2px}}
  #authModal,#nickModal{position:fixed;inset:0;z-index:3600;display:none;align-items:center;justify-content:center}
  #authModal.open,#nickModal.open{display:flex}
  .auth-card{position:relative;background:#fff;border-radius:18px;padding:24px 22px;width:280px;max-width:86vw;text-align:center;box-shadow:0 18px 44px rgba(0,0,0,.34);animation:pmUp .25s ease}
  .auth-lock{width:56px;height:56px;border-radius:50%;background:#263238;color:#fff;display:flex;align-items:center;justify-content:center;font-size:26px;margin:0 auto 12px}
  .auth-card h3{margin:2px 0 4px;font-size:18px;color:#1b2a33}
  .auth-card p{font-size:12.5px;color:#7a8a93;margin:0 0 16px}
  #authKey{width:100%;box-sizing:border-box;padding:12px;border:1px solid #ccd;border-radius:10px;font-size:15px;text-align:center;letter-spacing:2px}
  #nickInput{width:100%;box-sizing:border-box;padding:12px;border:1px solid #ccd;border-radius:10px;font-size:15px;text-align:center}
  #nickModal .auth-card{width:min(560px,calc(100vw - 32px));box-sizing:border-box;max-height:92dvh;overflow:auto;text-align:left}
  #nickModal .auth-lock,#nickModal h3,#nickModal .signup-lead{text-align:center}
  .signup-info{background:#f4f7f8;border:1px solid #dce5e9;border-radius:10px;padding:10px 12px;margin:12px 0;font:11.5px/1.55 sans-serif;color:#50636d}
  .signup-info b{display:block;color:#263238;margin-bottom:3px}
  .signup-privacy{margin:0 0 14px 26px;font:12px/1.65 system-ui;color:#526e76}.signup-privacy summary{cursor:pointer;color:#007f70;font-weight:600;padding:4px 0}.signup-privacy-copy{border:1px solid #dfe8e7;border-radius:8px;background:#f4f8f7;padding:12px;margin-top:6px}.signup-privacy-copy b{display:block;margin-bottom:4px}
  .signup-consent{display:flex;align-items:flex-start;gap:8px;margin:9px 1px;font:12px/1.45 sans-serif;color:#34454d;cursor:pointer}
  .signup-consent input{margin-top:2px;accent-color:#1565c0}
  .auth-row{display:flex;gap:9px;margin-top:14px}
  .auth-row button{flex:1;border:0;border-radius:10px;padding:12px;font:700 14px sans-serif;cursor:pointer}
  .auth-ok{background:#263238;color:#fff}
  .auth-cancel{background:#eef1f3;color:#456}
  #authMsg{font-size:12.5px;color:#e53935;margin-top:9px;min-height:16px}
  #nickMsg{font-size:12.5px;color:#e53935;margin-top:9px;min-height:16px}
  #onboardingTour{position:fixed;inset:0;z-index:3700;display:none;align-items:center;justify-content:center;box-sizing:border-box;padding:16px;background:rgba(5,27,23,.48);backdrop-filter:blur(3px)}
  #onboardingTour.open{display:flex}
  .onboard-card{width:min(390px,100%);max-height:calc(100dvh - 32px);overflow:auto;box-sizing:border-box;background:#fff;color:#263238;border-radius:22px;padding:22px;box-shadow:0 22px 60px rgba(5,31,25,.4);animation:onboardIn .22s ease;font:14px/1.55 sans-serif}
  .onboard-top{display:flex;align-items:center;justify-content:space-between;gap:12px}.onboard-count{color:#718087;font:700 12px sans-serif}.onboard-skip{border:0;background:transparent;color:#64757c;padding:6px 0;font:700 12px sans-serif;cursor:pointer;text-decoration:underline}
  .onboard-icon{display:flex;align-items:center;justify-content:center;width:62px;height:62px;margin:15px auto 12px;border-radius:20px;background:linear-gradient(145deg,#e9f7ff,#e8fbf3);font-size:30px}
  .onboard-card h3{margin:0;text-align:center;color:#123b50;font:800 21px/1.3 sans-serif;letter-spacing:-.4px}.onboard-card p{margin:10px 0 4px;color:#4b5f67;text-align:center;word-break:keep-all}.onboard-dots{display:flex;justify-content:center;gap:6px;margin:18px 0}.onboard-dots i{width:7px;height:7px;border-radius:50%;background:#d7e0e4}.onboard-dots i.on{width:20px;border-radius:5px;background:#087561}
  .onboard-chat{display:flex;align-items:center;justify-content:center;gap:6px;margin:13px auto 0;padding:10px 13px;border:1px solid #e5cd58;border-radius:12px;background:#fff9d6;color:#403900;text-decoration:none;font:800 13px/1.2 sans-serif}.onboard-chat[hidden]{display:none}.onboard-chat:hover,.onboard-chat:focus{background:#fff3a5;outline:2px solid #087561;outline-offset:2px}
  .onboard-actions{display:flex;gap:8px}.onboard-actions button{min-height:44px;border:0;border-radius:12px;padding:11px 14px;font:800 14px sans-serif;cursor:pointer}.onboard-prev{width:78px;background:#edf2f4;color:#52636c}.onboard-next{flex:1;background:#087561;color:#fff}
  @keyframes onboardIn{from{opacity:0;transform:translateY(10px) scale(.98)}to{opacity:1;transform:none}}
  @media(max-width:520px){
    :root{--mc-control-height:44px;--mc-icon-target:44px}
    .measbtn{padding:8px 11px;font-size:12px}
    .search input{max-width:150px;font-size:12px}
    .search button{padding:5px 8px;font-size:12px}
    .leaflet-popup-content{font-size:12px;line-height:1.5}
    .authbox button{padding:7px 11px;font-size:12.5px}
    .authbox .who{font-size:12.5px;padding:6px 9px}
    .map-quick-links{gap:6px}
    .naver-cafe-btn,.openchat-btn,.paddling-school-btn{padding:9px 8px;font-size:11px}
    .cafe-actions{justify-content:flex-end}
    .admin-sheet-card,.admin-members-card,.admin-suggest-card{width:var(--mc-control-height);height:var(--mc-control-height);padding:6px;justify-content:center;gap:0}
    .admin-sheet-card .cf-t,.admin-members-card .cf-t,.admin-suggest-card .cf-t{display:none}
    .admin-sheet-card .sheet-badge,.admin-members-card .sheet-badge,.admin-suggest-card .sheet-badge{width:27px;height:27px;font-size:17px}
    .legend-c{width:138px;font-size:12px}
    .leaflet-control-layers:not(.lc-collapsed){position:fixed;z-index:1200;left:12px;right:12px;bottom:max(12px,calc(env(safe-area-inset-bottom,0px) + 8px));width:auto!important;max-width:none;max-height:min(72dvh,620px,max(80px,calc(var(--app-height) - var(--legend-top-clearance,190px) - 32px)));margin:0!important;padding:10px 12px 14px!important;border-radius:17px!important;box-shadow:0 12px 34px rgba(20,43,55,.32)!important}
    .leaflet-control-layers:not(.lc-collapsed) .lc-title{font-size:15px;padding:11px 2px 8px;border-bottom:1px solid #e5eaec}
    .leaflet-control-layers:not(.lc-collapsed) .lc-title::before{content:"";position:absolute;top:3px;left:50%;width:34px;height:4px;border-radius:3px;background:#ccd7dc;transform:translateX(-50%)}
    .leaflet-control-layers:not(.lc-collapsed) .leaflet-control-layers-list{padding-top:3px}
    .leaflet-control-layers:not(.lc-collapsed) .lc-section-body:not(.lc-water-row):not(.lc-store-row){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:10px}
    .leaflet-control-layers:not(.lc-collapsed) .lc-section-body>label{display:flex;align-items:center;min-width:0;min-height:24px;margin:0}
    .leaflet-control-layers:not(.lc-collapsed) .lc-waterplay-label{grid-column:1/-1}
    .pmodal{padding:16px 14px 20px}
    .cm-palette{grid-template-columns:repeat(6,32px)}
    #tripbar{bottom:12px;bottom:max(12px,calc(env(safe-area-inset-bottom,0px) + 8px))}.trip-live{padding:9px 7px;gap:3px}.trip-live b{font-size:13px}.trip-live small{font-size:9.5px}.tb-start{padding:12px 15px;font-size:14px}.tb-pause,.tb-refresh{padding:11px 10px;font-size:12px}
    #rvModal{height:100vh;height:100dvh;bottom:auto;box-sizing:border-box;padding-top:max(8px,env(safe-area-inset-top,0px))}
    #rvModal .rv-pmodal{width:100%;max-width:none;max-height:100%;box-sizing:border-box;overflow-y:auto;overscroll-behavior:contain;padding-bottom:max(20px,env(safe-area-inset-bottom,0px))}
    #rvModal .rv-head{margin:-16px -14px 8px;padding:16px 14px 8px;border-bottom:1px solid #edf1f2}
    #rvView{height:min(55dvh,520px);max-height:none;min-height:180px}
    #gate{justify-content:center;padding:14px;background:linear-gradient(180deg,rgba(5,27,23,.24) 0%,rgba(5,27,23,.05) 33%,rgba(5,27,23,.5) 100%)}
    .gate-brand{top:20px;left:18px}.gate-brand .gate-logo{width:48px;height:48px}.gate-brand .canoe-ico{width:36px}.gate-brand-name{font-size:20px}
    .gate-hero-copy{left:19px;right:19px;bottom:auto;top:112px;max-width:none}.gate-map-badge{margin-bottom:9px}.gate-hero-copy h1{font-size:27px;line-height:1.23}.gate-hero-copy p{font-size:12px;margin-top:7px}
    .gate-card{width:100%;max-width:420px;padding:19px 17px 16px;border-radius:22px}.gate-feats li{margin-bottom:7px}.gate-feats li span:first-child{width:32px;height:32px}.gate-openchat{margin-bottom:10px}.gate-warn{margin-bottom:10px}
    #onboardingTour{align-items:flex-end;padding:12px 12px max(12px,env(safe-area-inset-bottom))}.onboard-card{width:100%;max-height:min(76dvh,610px);padding:19px 18px;border-radius:20px}.onboard-icon{width:56px;height:56px;margin-top:11px}.onboard-card h3{font-size:19px}
  }
.expedition-date{margin:0 0 8px;color:#52675c;font-size:14px;line-height:1.6}.expedition-detail{margin:18px 0 20px}.expedition-sticker{display:flex;justify-content:center;align-items:center;background:#f1f3f6;border-radius:18px;padding:20px}.expedition-sticker img{display:block;width:100%;max-width:300px;max-height:330px;object-fit:contain}.expedition-detail h3{font-size:17px;margin:22px 0 10px;color:#294b3b}.expedition-nicknames{display:flex;flex-wrap:wrap;gap:10px 16px;line-height:1.8;color:#52675c}.expedition-nicknames .pm-empty{padding:0;text-align:left}.expedition-sticker img[src*="_02."]{max-width:220px}@media(max-width:480px){.expedition-sticker{padding:18px}.expedition-sticker img{max-width:240px;max-height:280px}}
.expedition-sticker{overflow:hidden}.expedition-art-5{clip-path:polygon(6.12245% 9.06433%,92.72959% 9.06433%,49.36224% 95.02924%)}.expedition-art-6{clip-path:polygon(6.99301% 87.28653%,50.17483% 9.01328%,92.65734% 87.28653%)}.expedition-art-7{clip-path:polygon(2.82302% 1.48064%,96.52552% 1.48064%,96.52552% 8.88383%,76.54723% 44.30524%,90.77090% 60.47836%,95.11401% 78.47380%,80.89034% 80.41002%,65.58089% 80.41002%,49.72856% 98.29157%,32.46471% 77.67654%,4.56026% 72.32346%,7.92617% 64.12301%,15.74376% 59.56720%,21.93268% 47.26651%,2.82302% 8.88383%)}.expedition-art-8{clip-path:polygon(1.49740% 96.49123%,50.26042% 1.60183%,98.95833% 96.49123%)}.expedition-art-11{clip-path:inset(11.18421% 13.80952% 11.10197% 11.90476%);transform:scale(1.28)}

  #combinedRoutesModal .pmodal{box-sizing:border-box;width:min(560px,100%);max-width:560px;max-height:calc(90dvh - env(safe-area-inset-top,0px));padding-bottom:calc(20px + env(safe-area-inset-bottom,0px))}
  #combinedRoutesModal h3{margin:0 30px 16px 0}
  #combinedRoutesModal select,#combinedRoutesModal input{box-sizing:border-box;width:100%;min-height:44px;border:1px solid #cbd9dc;border-radius:9px;padding:9px;font:14px sans-serif;background:#fff}
  #combinedRoutesModal .sg-label{display:block;margin:14px 0 7px}
  .combined-row{display:flex;align-items:center;gap:6px;padding:9px 0;border-bottom:1px solid #e2e9eb}
  .combined-row span{flex:1;min-width:0;font:14px/1.4 sans-serif;overflow-wrap:anywhere}
  .combined-row button,.combined-input button{flex:none;min-width:38px;min-height:40px;border:1px solid #cbd9dc;border-radius:8px;background:#f3f7f7;color:#174e47;font:700 15px sans-serif}
  .combined-input{display:flex;gap:7px}.combined-input input{min-width:0;flex:1}.combined-input button{padding:0 12px}
  #combinedMsg{font:13px/1.5 sans-serif;color:#b54732;margin-top:7px}#combinedShow:disabled{opacity:.45}
</style>
<link rel="stylesheet" href="/assets/water-imagery.css?v=20261210b">
<script defer src="/assets/water-imagery.js?v=20261210b"></script>
<link rel="stylesheet" href="/assets/channel-notifications.css?v=20261206">
<script src="/assets/channel-notifications.js?v=20261206"></script>
<link rel="stylesheet" href="/assets/channel-welcome.css?v=20261206">
<script src="/assets/channel-welcome.js?v=20261206"></script>
<link rel="stylesheet" href="/assets/events/winter-2026.css?v=20261224">
<script defer src="/assets/events/winter-2026.js?v=20261224"></script>
</head>
<body>
<script>try{if(localStorage.getItem('mc_user')||localStorage.getItem('mc_withdrawn_v1')==='1')document.body.classList.add('member-blocked');}catch(e){}</script>
<div id="map"></div>
<header id="pcTopbar" aria-label="카누맵 PC 탐색">
  <a class="pc-brand" href="/" aria-label="카누맵 지도 홈"><img class="pc-brand-mark" src="./pwa-icon.svg" alt="">카누맵</a>
  <button type="button" id="pcDockToggle" class="pc-dock-toggle" aria-controls="pcDock" aria-expanded="true" aria-label="코스 패널 접기">◀ 코스</button>
  <div class="pc-search-slot" id="pcSearchSlot"></div>
  <nav class="pc-nav" aria-label="주요 기능"><button type="button" class="current" aria-current="page">지도 탐색</button><button type="button" id="pcCoursePlan">코스 계획</button><span id="pcTourSlot"></span></nav>
  <div class="pc-right"><div id="pcLinksSlot"></div><div id="pcAuthSlot"></div></div>
</header>
<aside id="pcDock" aria-label="코스 탐색과 상세">
  <div class="pc-dock-head"><span>코스 탐색</span><button type="button" id="pcDockClose" class="pc-dock-close" aria-label="코스 패널 접기">접기 ◀</button></div>
  <div class="pc-filters" role="group" aria-label="코스 종류"><button type="button" data-filter="all" aria-pressed="true">전체</button><button type="button" data-filter="expedition" aria-pressed="false">마이카누 엑스페디션</button><button type="button" data-filter="bunbury" aria-pressed="false">번버리Pick</button><button type="button" data-filter="beginner" aria-pressed="false">초심자</button></div>
  <div class="pc-course-list" id="pcCourseList" aria-live="polite"></div>
  <div class="pc-dock-detail" id="pcCourseDetail" aria-live="polite"><div class="pc-detail-label">선택한 코스</div><strong>코스를 선택해 주세요</strong></div>
  <div class="pc-measure-slot" id="pcMeasureSlot"></div>
</aside>
<div id="hint"></div>
<button id="offlineBanner" class="offline-banner" type="button" onclick="openOfflineModal()"></button>
<div id="gate">
  <div class="gate-brand">
    <div class="gate-logo"><svg class="canoe-ico" viewBox="0 0 64 40" aria-hidden="true">
      <path d="M2 20C2 13 16 10 32 10C48 10 62 13 62 20C62 27 48 30 32 30C16 30 2 27 2 20Z" fill="#fff"/>
      <path d="M9.5 20C9.5 15.7 19.5 13.8 32 13.8C44.5 13.8 54.5 15.7 54.5 20C54.5 24.3 44.5 26.2 32 26.2C19.5 26.2 9.5 24.3 9.5 20Z" fill="#dfeefb"/>
      <path d="M23 15.2V24.8M41 15.2V24.8" stroke="#bcd6ea" stroke-width="1.5" stroke-linecap="round"/>
    </svg></div>
    <div class="gate-brand-name">카누맵<span class="beta-tag">BETA</span></div>
  </div>
  <div class="gate-hero-copy">
    <span class="gate-map-badge">🛰️ 실제 카누맵 지도</span>
    <h1>물길 위의 다음 여정을<br>지도에서 시작하세요</h1>
    <p>전국 카누 명소 · 코스 · 수위 · 안전정보</p>
  </div>
  <div class="gate-card">
    <!-- GATEBODY -->
    <ul class="gate-feats">
      <li><span>📍</span><span>어디서 타고 내릴지 확인<small>런칭·랜딩 장소와 이용자 등록 지점</small></span></li>
      <li><span>🛶</span><span>물길을 따라 코스 계획<small>거리측정·추천 코스·수위와 CCTV</small></span></li>
      <li><span>🛟</span><span>출발 전 규제와 위험 확인<small>상수원보호구역·금지구역·지형지물</small></span></li>
    </ul>
    <a id="gateOpenChat" class="gate-openchat" href="https://open.kakao.com/o/gcURegPi" target="_blank" rel="noopener"><span aria-hidden="true">💬</span><span><b>카누맵 이용자 그룹 오픈채팅</b><small>운영자와 이용자가 현장 정보를 함께 나눕니다</small></span><span class="go-arr" aria-hidden="true">↗</span></a>
    <div class="gate-warn"><span>⚠️</span><span>현장 안전과 최신 규정은 출발 전에 다시 확인해 주세요.</span></div>
    <button id="gateLogin" class="kakao-btn"><svg class="kakao-ico" viewBox="0 0 24 24"><path d="M12 3.4C6.7 3.4 2.4 6.9 2.4 11.1c0 2.7 1.8 5.1 4.5 6.5-.2.7-.7 2.5-.8 2.9-.1.5.2.5.4.4.2-.1 2.5-1.7 3.5-2.4.5.1 1 .2 1.5.2 5.3 0 9.6-3.4 9.6-7.6S17.3 3.4 12 3.4z"/></svg>카카오로 시작하기</button>
    <small>로그인 후 장소·코스 저장과 등록 기능을 이용할 수 있어요</small>
    <!-- /GATEBODY -->
  </div>
</div>
<div id="memberBlocked" role="dialog" aria-modal="true" aria-labelledby="memberBlockedTitle">
  <div class="member-block-card">
    <div class="member-block-icon" aria-hidden="true">👤</div>
    <h2 id="memberBlockedTitle">회원 상태를 확인하는 중입니다</h2>
    <p id="memberBlockedText">잠시만 기다려 주세요.</p>
    <a id="memberBlockedMail" class="member-block-mail" href="mailto:crowd@kakao.com?subject=%EC%B9%B4%EB%88%84%EB%A7%B5%20%EC%9E%AC%EA%B0%80%EC%9E%85%20%EB%AC%B8%EC%9D%98" hidden>관리자에게 이메일 보내기</a>
    <button id="memberBlockedRetry" class="member-block-retry" type="button" hidden>카카오로 다시 로그인</button>
  </div>
</div>
<div id="pmodal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closePlaceModal()"></div>
  <div class="pmodal">
    <button class="pmodal-x" onclick="closePlaceModal()">✕</button>
    <h3 id="pmTitle"></h3>
    <div id="pmRate"></div>
    <div id="pmCat"></div>
    <div id="pmLinks"></div>
    <div id="pmAdmin"></div>
    <div class="pm-cmts-h">코멘트 <span id="pmCnt"></span></div>
    <div id="pmCmts" class="pm-cmts"></div>
    <div class="pm-compose">
      <div class="pm-rateline">평가 <span id="pmStars" class="rate-mine"></span></div>
      <div class="pm-form"><textarea id="pmInput" rows="3" maxlength="100" placeholder="코멘트 (최대 100자)" aria-label="코멘트"></textarea><label class="pm-photo" id="pmPhotoBtn" title="사진 첨부">📷<input type="file" id="pmPhoto" accept="image/*"></label><button id="pmSend">등록</button></div>
      <div id="pmPhotoPrev"></div>
    </div>
    <div id="pmMsg"></div>
  </div>
</div>
<div id="sgmodal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeSg()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeSg()">✕</button><div id="sgBody"></div></div>
</div>
<div id="authModal">
  <div class="pmodal-bg" onclick="closeAuthModal()"></div>
  <div class="auth-card">
    <div class="auth-lock">🔒</div>
    <h3>관리자 인증</h3>
    <p>관리자 키를 입력하세요</p>
    <input id="authKey" type="password" autocomplete="off" placeholder="관리자 키">
    <div class="auth-row"><button class="auth-cancel" onclick="closeAuthModal()">취소</button><button class="auth-ok" id="authOk">확인</button></div>
    <div id="authMsg"></div>
  </div>
</div>
<div id="nickModal">
  <div class="pmodal-bg"></div>
  <div class="auth-card">
    <div class="auth-lock">👤</div>
    <h3>카누맵 회원가입</h3>
    <p class="signup-lead">카누맵에서 사용할 사용자명과 필수 동의를 확인해 주세요</p>
    <input id="nickInput" type="text" maxlength="20" autocomplete="nickname" aria-label="카누맵 사용자명" placeholder="사용자명 (2~20자)">
    <div id="signupWeekend"></div>

    <label class="signup-consent"><input id="termsAgree" type="checkbox"><span><b>[필수] 서비스 이용 동의</b><br>지도 정보는 참고용이며 현장 안전과 법규 확인 책임은 이용자에게 있습니다.</span></label>
    <label class="signup-consent"><input id="privacyAgree" type="checkbox"><span><b>[필수] 개인정보 수집·이용 동의</b></span></label>
    <details class="signup-privacy"><summary>내용 보기</summary>    <div class="signup-privacy-copy"><b>수집·보관 정보 · 시행일 2026-12-24</b>카카오 로그인 식별자의 서버 가명값, 앱 닉네임, 가입·최근 접속 시각, 로그인·접속 횟수, 모바일/PC 구분을 서비스 운영과 보안 목적으로 보관합니다. 코스·런칭/랜딩지 상세 조회 항목과 시각은 운영 분석을 위해 회원 가명번호 또는 비로그인 브라우저 가명값으로 연결해 최대 31일 보관하며 관리자만 열람합니다. 비로그인 브라우저 식별자는 30일마다 갱신합니다. 투어 기록을 시작하면 정확한 GPS 이동경로·기록 시각·이동거리도 계정에 연결해 저장합니다. 투어 기록은 기본 비공개이며 직접 공유한 경우에만 다른 이용자에게 보입니다. 내 기록에서 공유 해제·삭제할 수 있습니다. 카누잉 위켄드 맞춤 추천을 위해 사는 시·도와 시·군, 선호 카누잉 스타일, 보유 보트 종류를 필수로 받으며 수상레저 경력과 안내 지역 범위은 선택 입력입니다. 상세주소는 받지 않으며 이 정보는 다른 이용자에게 공개하지 않습니다. 마이페이지에서 수정할 수 있습니다. 카카오톡 수신 신청은 별도입니다. 이메일·전화번호는 회원정보로 수집하지 않습니다. 탈퇴 시 닉네임과 최근 기기정보, 맞춤 추천 정보를 제거하고 가명 집계만 보존합니다. 동의를 거부할 수 있으나 회원 기능은 이용할 수 없습니다.</div></details>
    <div class="auth-row"><button class="auth-ok" id="nickOk">동의하고 가입</button></div>
    <div id="nickMsg"></div>
  </div>
</div>
<div id="memberAdminModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeAdminMembers()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeAdminMembers()">✕</button><div id="memberAdminBody"></div></div>
</div>
<div id="onboardingTour" role="dialog" aria-modal="true" aria-labelledby="onboardTitle">
  <div class="onboard-card">
    <div class="onboard-top"><span id="onboardCount" class="onboard-count"></span><button id="onboardSkip" class="onboard-skip" type="button">건너뛰기</button></div>
    <div id="onboardIcon" class="onboard-icon" aria-hidden="true"></div>
    <h3 id="onboardTitle"></h3><p id="onboardText"></p>
    <a id="onboardChat" class="onboard-chat" href="https://open.kakao.com/o/gcURegPi" target="_blank" rel="noopener" hidden><span aria-hidden="true">💬</span> 이용자 오픈채팅방 열기</a>
    <div id="onboardDots" class="onboard-dots" aria-hidden="true"></div>
    <div class="onboard-actions"><button id="onboardPrev" class="onboard-prev" type="button">이전</button><button id="onboardNext" class="onboard-next" type="button">다음</button></div>
  </div>
</div>
<div id="noticeModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeNotices()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeNotices()">✕</button><div class="news-tabs" role="tablist" aria-label="새소식"><button type="button" id="newsNoticeTab" role="tab" aria-controls="ntBody" aria-selected="true" onclick="openNotices()">공지사항</button><button type="button" id="newsRecentTab" role="tab" aria-controls="recentBody" aria-selected="false" onclick="openRecentAdditions(false)">최근 추가된 곳들</button></div><div id="ntBody" role="tabpanel" aria-labelledby="newsNoticeTab"></div><div id="recentBody" role="tabpanel" aria-labelledby="newsRecentTab" hidden></div></div>
</div>
<div id="offlineModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeOfflineModal()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeOfflineModal()">✕</button>
    <h3>📥 오프라인 지도</h3>
    <div id="offlineStatus" class="offline-status">저장 상태를 확인하는 중…</div>
    <div id="offlineProgress" class="offline-progress"><i></i></div>
    <div class="offline-actions">
      <button id="offlineSave" class="offline-save" type="button" onclick="saveOfflinePack()">현재 화면 저장</button>
      <button id="offlineUse" class="offline-use" type="button" onclick="useOfflineMap()" disabled>오프라인 지도 보기</button>
      <button id="offlineDelete" class="offline-delete" type="button" onclick="deleteOfflinePack()" disabled>저장본 삭제</button>
    </div>
    <b>사용법</b>
    <ol class="offline-guide">
      <li>통신이 되는 곳에서 코스를 연 뒤 <b>오프라인 저장</b>을 누르세요. 코스가 없으면 현재 보이는 지도 영역이 저장됩니다.</li>
      <li>Esri 위성영상까지 저장하므로 저장 완료 메시지가 나올 때까지 화면을 닫지 마세요.</li>
      <li>출발 전에 비행기 모드로 바꿔 이 페이지를 다시 열고, 상단의 <b>오프라인 지도 사용 중</b> 표시와 코스를 확인하세요.</li>
      <li>자주 쓸 경우 브라우저 메뉴에서 <b>홈 화면에 추가</b>해 두는 것을 권장합니다.</li>
    </ol>
    <div class="offline-limit">⚠️ Esri 위성영상은 코스 주변(코스가 없으면 현재 화면)만 기기 브라우저 캐시에 저장됩니다. 일반 지도 타일, CCTV·로드뷰·실시간 수위·장소 상세는 통신이 필요합니다. 공급자 정책·기기 저장공간에 따라 영상 저장이 제한되거나 삭제될 수 있으며, 웹 GPS는 화면이 꺼지거나 브라우저가 백그라운드에 있으면 누락될 수 있습니다.</div>
  </div>
</div>
<div id="courseModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeCourseModal()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeCourseModal()">✕</button><div id="cmBody"></div></div>
</div>
<div id="myModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeMyPage()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeMyPage()">✕</button><div id="myBody"></div></div>
</div>
<div id="obsModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeObsModal()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeObsModal()">✕</button><div id="obBody"></div></div>
</div>
<div id="rvModal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeRvModal()"></div>
  <div class="pmodal rv-pmodal">
    <div class="rv-head"><h3 id="rvTitle">🛣️ 로드뷰</h3><button type="button" class="rv-share" onclick="shareRoadview()">↗ URL 공유</button><button type="button" class="pmodal-x" aria-label="로드뷰 닫기" onclick="closeRvModal()">✕</button></div>
    <div id="rvView"></div>
    <div id="rvDate"></div>
    <div id="rvMsg">근처에 로드뷰가 없습니다.</div>
    <div class="rv-compare">
      <span class="rv-compare-title">같은 위치의 거리·항공 영상 비교</span>
      <div class="rv-compare-links">
        <button type="button" class="rv-provider naver" data-rv-provider="naver" disabled onclick="openRoadviewProvider('naver')"><span>N 네이버 거리뷰·항공뷰</span><small class="rv-provider-status">확인 키 필요</small></button>
        <button type="button" class="rv-provider google" data-rv-provider="google" disabled onclick="openRoadviewProvider('google')"><span>G Google Street View</span><small class="rv-provider-status">확인 키 필요</small></button>
        <button type="button" class="rv-provider google" data-rv-provider="googleAerial" onclick="openRoadviewProvider('googleAerial')"><span>G Google 항공사진 ↗</span><small class="rv-provider-status">기본지도</small></button>
      </div>
      <small class="rv-compare-note">촬영물 존재가 확인된 서비스만 선택할 수 있습니다. 확인 키가 없는 서비스는 추측해 열지 않습니다. Google 항공사진은 360° 로드뷰가 아닌 지도 배경입니다.</small>
    </div>
  </div>
</div>
<!-- TRIPHTML -->
<div id="tripbar">
  <div id="tripGpsStatus" class="trip-gps" role="status" aria-live="polite">GPS 연결 중…</div>
  <div class="trip-live"><div id="tripCourseName" class="trip-course-title">자유 투어</div><div><b id="tripTime">0:00</b><small>활동시간</small></div><div><b id="tripDist">0.00km</b><small>이동거리</small></div><div><b id="tripSpeed">0.0km/h</b><small>평균속도</small></div><div><b id="tripProgress">자유</b><small>코스진행률</small></div></div>
  <div class="trip-actions"><button id="tripStart" class="tb-start">▶ 투어 시작</button><button id="tripPause" class="tb-pause">⏸ 휴식</button><button id="tripRefresh" class="tb-refresh">⌖ 위치 갱신</button><button id="tripLog" class="tb-log">📋 기록</button></div>
</div>
<div id="tmodal" class="pmodal-wrap">
  <div class="pmodal-bg" onclick="closeTModal()"></div>
  <div class="pmodal"><button class="pmodal-x" onclick="closeTModal()">✕</button><div id="tmBody"></div></div>
</div>
<!-- /TRIPHTML -->
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://dapi.kakao.com/v2/maps/sdk.js?appkey=__KAKAO_JS_KEY__&autoload=false"></script>
<script>
// 런칭·랜딩 좌표는 정적 HTML에 넣지 않는다. 로그인 후 현재 화면 범위만 보호 API에서 조회한다.
const POINTS = {type:'FeatureCollection',features:[]};
// 상수원보호·수상레저금지 면은 임베드하지 않고 줌인(≥11) 시 외부 .geojson 을 fetch(아래 줌게이트).
const DATAVER = {protect:"__PROTECT_VER__", wlz:"__WLZ_VER__", rivers:"__RIVERS_VER__", owol:"__OWOL_VER__", soyang:"__SOYANG_VER__", chungju:"__CHUNGJU_VER__", roads:"__ROADS_VER__", waterplay:"__WATERPLAY_VER__", daiso:"__DAISO_VER__", hanaro:"__HANARO_VER__", hjd:"__HJD_VER__"};   // 콘텐츠 해시 캐시버스팅
let protectLayer = null, wlzLayer = null, waterplayLayer = null;          // 첫 줌인 때 생성
let _protectLoading = null, _wlzLoading = null, _waterplayLoading = null; // in-flight fetch(중복 방지)
let _protectWanted = true, _wlzWanted = true, _waterplayWanted = false;
const WLSTN = __WLSTN__;   // 수위관측소(HRFCO, 카누 장소 근처 선별)
const CCTVS = __CCTVS__;   // 수위관측 CCTV 지점(홍수정보시스템, 영상은 공식 팝업)
const WEIRS = __WEIRS__;   // 전국 보 위치(해수부 어도 현황 기반, 근처 선별)
const DAMS = [{"lake":"소양호","cd":"1012110","nm":"소양강댐","lat":37.946111,"lng":127.812222,"pfh":"198","fld":"190.3"},{"lake":"파로호","cd":"1010310","nm":"화천댐","lat":38.117778,"lng":127.778889,"pfh":"183","fld":"175"},{"lake":"춘천호","cd":"1010320","nm":"춘천댐","lat":37.966667,"lng":127.670833,"pfh":"104.9","fld":"102"},{"lake":"의암호","cd":"1013310","nm":"의암댐","lat":37.836667,"lng":127.675833,"pfh":"73.36","fld":"70.5"},{"lake":"청평호","cd":"1015310","nm":"청평댐","lat":37.725278,"lng":127.421111,"pfh":"52","fld":"50"},{"lake":"팔당호","cd":"1017310","nm":"팔당댐","lat":37.525,"lng":127.284722,"pfh":"27","fld":""},{"lake":"충주호","cd":"1003110","nm":"충주댐","lat":37.003611,"lng":127.995556,"pfh":"145","fld":"138"},{"lake":"괴산호","cd":"1004310","nm":"괴산댐","lat":36.7625,"lng":127.845,"pfh":"136.93","fld":"134"},{"lake":"횡성호","cd":"1006110","nm":"횡성댐","lat":37.545,"lng":128.0325,"pfh":"180","fld":"178.2"},{"lake":"군남홍수조절지","cd":"1021701","nm":"군남댐","lat":38.105,"lng":127.015833,"pfh":"40","fld":""},{"lake":"한탄강댐 저수지","cd":"1022701","nm":"한탄강댐","lat":38.063889,"lng":127.133333,"pfh":"114.4","fld":""},{"lake":"안동호","cd":"2001110","nm":"안동댐","lat":36.585,"lng":128.773889,"pfh":"161.7","fld":"160"},{"lake":"임하호","cd":"2002110","nm":"임하댐","lat":36.537778,"lng":128.883333,"pfh":"164.7","fld":"161.7"},{"lake":"합천호","cd":"2015110","nm":"합천댐","lat":35.533889,"lng":128.031667,"pfh":"179","fld":"176"},{"lake":"진양호","cd":"2018110","nm":"남강댐","lat":35.164722,"lng":128.036944,"pfh":"46","fld":"41"},{"lake":"밀양호","cd":"2021110","nm":"밀양댐","lat":35.482778,"lng":128.931944,"pfh":"210.2","fld":"207.2"},{"lake":"용담호","cd":"3001110","nm":"용담댐","lat":35.941667,"lng":127.528889,"pfh":"265.5","fld":"261.5"},{"lake":"대청호","cd":"3008110","nm":"대청댐","lat":36.478611,"lng":127.480556,"pfh":"80","fld":"76.5"},{"lake":"보령호","cd":"3203310","nm":"보령댐","lat":36.249722,"lng":126.648611,"pfh":"75.5","fld":"74"},{"lake":"옥정호","cd":"4001110","nm":"섬진강댐","lat":35.539444,"lng":127.113611,"pfh":"197.7","fld":"194"},{"lake":"주암호","cd":"4007110","nm":"주암댐","lat":35.059167,"lng":127.239167,"pfh":"110.5","fld":"108.5"},{"lake":"장흥호","cd":"5101110","nm":"장흥댐","lat":34.750556,"lng":126.885278,"pfh":"82.8","fld":"79"}];   // 주요 호수의 댐 저수위 관측 지점
const LAKE_AREAS = {"소양호":"강원특별자치도 춘천시·인제군·양구군","파로호":"강원특별자치도 화천군·양구군","춘천호":"강원특별자치도 춘천시·화천군","의암호":"강원특별자치도 춘천시","청평호":"경기도 가평군·남양주시","팔당호":"경기도 남양주시·광주시·양평군·하남시","충주호":"충청북도 충주시·제천시·단양군","괴산호":"충청북도 괴산군","횡성호":"강원특별자치도 횡성군","군남홍수조절지":"경기도 연천군","한탄강댐 저수지":"강원특별자치도 철원군·경기도 연천군","안동호":"경상북도 안동시","임하호":"경상북도 안동시·청송군","합천호":"경상남도 합천군·거창군","진양호":"경상남도 진주시·사천시","밀양호":"경상남도 밀양시·양산시","용담호":"전북특별자치도 진안군","대청호":"대전광역시·충청북도 청주시·옥천군·보은군","보령호":"충청남도 보령시","옥정호":"전북특별자치도 임실군·정읍시·순창군","주암호":"전라남도 순천시·화순군·보성군","장흥호":"전라남도 장흥군"};
const LAKE_BOUNDS = {"소양호":[[37.91,127.76],[38.31,128.25]],"파로호":[[38.08,127.74],[38.30,127.99]],"충주호":[[36.84,127.94],[37.24,128.36]]};
const LAKES = DAMS.map(function(d){ return {name:d.lake,aliases:[d.nm],lat:d.lat,lng:d.lng,area:LAKE_AREAS[d.lake]||d.nm+' 인근',bounds:LAKE_BOUNDS[d.lake]||null}; }).concat([
  {name:'청풍호',aliases:['제천호'],lat:37.055,lng:128.185,area:'충청북도 제천시 · 충주호 제천권역',bounds:[[36.94,128.08],[37.20,128.34]]},
  {name:'담양호',aliases:['담양댐'],lat:35.399,lng:127.019,area:'전라남도 담양군',bounds:[[35.35,126.98],[35.45,127.07]]}
]);   // 통합검색용 주요 호수·저수지 이름과 관용 별칭
const HRFCO_KEY = "__HRFCO_KEY__";   // 수위 API(도메인잠금 없음 — 남용 시 재발급)
const COURSES = __COURSES__;
const WALKING_TRAILS = __WALKING_TRAILS__;
const EXPEDITION_PARTICIPANTS = __PARTICIPANTS__;
const MILITARY_DEMARCATION_LINE = __MILITARY_DEMARCATION_LINE__; // 남·북 DMZ OSM 관계가 공통으로 쓰는 군사분계선
const VKEY = "__VKEY__";   // V-World 키(도메인잠금). 브라우저가 직접 호출. 비면 Nominatim
const WORKER_URL = "__WORKER__";  // 카카오 로그인 OAuth Worker
const GA_ID = "__GA_ID__";        // GA4 측정 ID(비면 추적 off)
const TOUR_MODE = __TOUR_MODE__;
if(TOUR_MODE)document.documentElement.classList.add('tour-mode');
function syncAppViewport(){
  const vv=window.visualViewport,h=Math.round(vv&&vv.height?vv.height:window.innerHeight);
  if(!h)return;document.documentElement.style.setProperty('--app-height',h+'px');
  if(window.map&&window.map.invalidateSize)setTimeout(function(){window.map.invalidateSize({pan:false});},0);
}
syncAppViewport();
window.addEventListener('resize',syncAppViewport);window.addEventListener('pageshow',syncAppViewport);
if(window.visualViewport)window.visualViewport.addEventListener('resize',syncAppViewport);
// 관리자 백도어(키 인증). 키는 공개 코드에 없음 — 서버(Cloudflare Secret)가 검증
let _adminOk=false;
function adminKey(){ try{ return localStorage.getItem('mc_admin')||''; }catch(e){ return ''; } }
function isAdmin(){ return _adminOk; }
async function _adminVerify(k){ try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/admincheck',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:k})}); const d=await r.json(); return !!(d&&d.ok); }catch(e){ return false; } }
function _adminBadge(on){ let el=document.getElementById('adminBadge');
  if(on){ if(!el){ el=document.createElement('div'); el.id='adminBadge'; el.className='admin-badge leaflet-control';
    el.innerHTML='<span class="ab-dot"></span>🔧관리자 <a id="adminExport">내보내기</a> <a id="adminOff">해제</a>'; document.querySelector('#map .leaflet-top.leaflet-right').appendChild(el); L.DomEvent.disableClickPropagation(el); L.DomEvent.disableScrollPropagation(el);
    document.getElementById('adminExport').onclick=exportComments;
    document.getElementById('adminOff').onclick=function(){ try{localStorage.removeItem('mc_admin');}catch(e){} _setAdmin(false); }; } }
  else if(el){ el.remove(); } }
async function _updateAdminSheetLink(on){
  const a=document.getElementById('adminSheetLink'); if(!a) return;
  if(!on){ a.style.display='none'; a.removeAttribute('href'); return; }
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/admin-sheet-link',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:adminKey()})});
    const d=await r.json(); if(r.ok&&d&&/^https:\/\/docs\.google\.com\/spreadsheets\//.test(d.url||'')){ a.href=d.url; a.style.display='flex'; }
  }catch(e){}
}
function _updateAdminMemberButton(on){ ['adminMembersBtn','adminSuggestionsBtn'].forEach(function(id){const b=document.getElementById(id);if(b)b.style.display=on?'flex':'none';}); }
function _updateAdminActions(on){ const d=document.getElementById('adminActions'); if(d)d.style.display=on?'flex':'none'; }
function closeAdminMembers(){ const m=document.getElementById('memberAdminModal'); if(m)m.classList.remove('open'); }
async function openAdminMembers(){
  if(!isAdmin())return; const m=document.getElementById('memberAdminModal'),body=document.getElementById('memberAdminBody');
  if(!m||!body)return; m.classList.add('open'); body.innerHTML='<div class="pm-empty">회원 현황을 불러오는 중…</div>';
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/admin-members',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:adminKey()})}); const d=await r.json(); if(!r.ok||!d.ok)throw 0;
    const list=d.active||[],total=list.reduce(function(s,x){return s+(+x.loginCount||0)+(+x.visitCount||0);},0);
    body.innerHTML='<h3>회원 현황</h3><p style="color:#718087;font-size:12px">회원가입 전환 이후 통계 · 원본 카카오 ID 미표시</p>'
      +'<div class="my-stats compact"><div class="my-stat"><b>'+list.length+'</b><span>활성 회원</span></div><div class="my-stat"><b>'+total+'</b><span>총 접속</span></div><div class="my-stat"><b>'+((d.withdrawnCount||0))+'</b><span>탈퇴</span></div></div>'
      +(list.length?list.map(function(x){const t=(+x.loginCount||0)+(+x.visitCount||0),dt=x.lastAt?new Date(x.lastAt).toLocaleDateString('ko-KR'):'-';return '<div class="my-list-row"><span class="my-kind">👤</span><div class="my-list-main"><b>'+pmEsc(x.nick||'회원')+'</b><small>#'+pmEsc(String(x.memberId||'').slice(0,8))+' · 최근 '+dt+'</small></div><div style="text-align:right;font-size:12px"><b>'+t+'회</b><br><small>로그인 '+(+x.loginCount||0)+' · 방문 '+(+x.visitCount||0)+'</small></div></div>';}).join(''):'<div class="my-empty"><b>전환 후 가입 회원이 없습니다</b></div>');
  }catch(e){ body.innerHTML='<h3>회원 현황</h3><div class="my-empty"><b>불러오지 못했습니다</b>관리자 인증을 다시 확인해 주세요.</div>'; }
}
function _setAdmin(on){ _adminOk=on; _adminBadge(on); _updateAdminActions(on); _updateAdminSheetLink(on); _updateAdminMemberButton(on); const ob=document.getElementById('obsBtnBox'); if(ob) ob.style.display=on?'grid':'none'; try{ _refreshObsPopups(); reloadObstaclesForViewer(); }catch(e){} applyPlaceOver(); _applyCourseFocus(); _maybeSyncAdminCourseFavs(); try{_syncAdminRiverLayer(on);_syncAdminRoadLayer(on);reloadSecurePlaces();}catch(e){} try{reloadCoursesForViewer();}catch(e){} if(on)try{focusPlaceFromUrl();}catch(e){} }
async function exportComments(){
  if(!isAdmin()) return;
  if(!confirm('기존 코멘트를 전부 시트(comments 탭)로 내보낼까요?')) return;
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/comments',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({action:'export',id:'admin',adminKey:adminKey()})});
    let d=null; try{ d=await r.json(); }catch(e){}
    if(r.ok&&d){ alert('완료: 기존 코멘트 '+(d.exported||0)+'개를 시트로 내보냈어요'); }
    else alert('실패 ('+(r.status===403?'관리자 권한 확인':'서버 확인')+')'); }
  catch(e){ alert('오류'); }
}
function closeAuthModal(){ const m=document.getElementById('authModal'); if(m) m.classList.remove('open'); }
function openAdminAuth(){
  const m=document.getElementById('authModal'); if(!m) return;
  const inp=document.getElementById('authKey'), msg=document.getElementById('authMsg'), ok=document.getElementById('authOk');
  inp.value=''; msg.textContent=''; m.classList.add('open'); setTimeout(function(){ try{inp.focus();}catch(e){} }, 60);
  function submit(){ const k=inp.value||''; if(!k) return; msg.textContent='확인 중…';
    _adminVerify(k).then(function(good){ if(good){ try{localStorage.setItem('mc_admin',k);}catch(e){} _setAdmin(true); closeAuthModal(); }
      else msg.textContent='관리자 키가 올바르지 않습니다'; }); }
  ok.onclick=submit; inp.onkeydown=function(e){ if(e.key==='Enter') submit(); };
}
function _maybeAdmin(){ if(/admin/.test(location.hash||'')){ try{history.replaceState(null,'',location.pathname+location.search);}catch(e){} openAdminAuth(); } }
window.addEventListener('hashchange', _maybeAdmin);   // 새로고침 없이 #admin 붙여도 동작
(function(){
  if(/admin/.test(location.hash||'')){ try{history.replaceState(null,'',location.pathname+location.search);}catch(e){} setTimeout(openAdminAuth, 600); }
  const k=adminKey(); if(k) _adminVerify(k).then(function(ok){ _setAdmin(ok); if(!ok){ try{localStorage.removeItem('mc_admin');}catch(e){} } });
})();

// ---- 사용량 추적 + 카카오 로그인 세션 ----
function gaEvent(name, params){ try{ if(window.gtag) gtag('event', name, params||{}); }catch(e){} }
function getUser(){ try{ return JSON.parse(localStorage.getItem('mc_user')||'null'); }catch(e){ return null; } }
function setUser(u){ try{ u?localStorage.setItem('mc_user',JSON.stringify(u)):localStorage.removeItem('mc_user'); }catch(e){} }
const MEMBER_BLOCK_KEY='mc_withdrawn_v1';
function rememberWithdrawal(){try{localStorage.setItem(MEMBER_BLOCK_KEY,'1');}catch(e){}}
function clearWithdrawal(){try{localStorage.removeItem(MEMBER_BLOCK_KEY);}catch(e){}}
function hadWithdrawal(){try{return localStorage.getItem(MEMBER_BLOCK_KEY)==='1';}catch(e){return false;}}
function devType(){ return (('ontouchstart' in window)||navigator.maxTouchPoints>0)?'모바일':'PC'; }
function loginReturnPath(){
  const cleanHash=location.hash.replace(/#login=[^&]+(&nick=[^&]*)?(&tok=[^&]*)?/, '');
  const path=location.pathname + location.search + cleanHash;
  if(location.hostname==='localhost' || location.hostname==='127.0.0.1') return location.origin + path;
  return path;
}
function loginWorkerUrl(){
  return WORKER_URL + '?back=' + encodeURIComponent(loginReturnPath());
}
function logVisit(){   // 접속(자동로그인 재접속)마다 기록 → Worker → 시트
  try{ if(adminKey()) return;   // 관리자 기기(mc_admin 보유)는 접속기록 시트에서 제외
    const u=getUser(); if(!u||!u.uid) return;
    fetch(WORKER_URL.replace(/\/+$/,'')+'/log',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({id:u.uid, tok:u.tok||'', nick:u.nick||'', type:'visit', dev:devType()})}).catch(function(){});
  }catch(e){}
}
// Detail views only; no hover, map movement, or device GPS is collected here.
const _detailViewSeen=new Map();
let _detailVisitorId='';
function logDetailView(type,targetId,name,point){
  try{
    if(adminKey())return;
    const u=getUser(),identity=u&&u.uid?'m:'+u.uid:'anonymous';
    const dedup=identity+'|'+type+'|'+targetId,now=Date.now();
    if(now-(_detailViewSeen.get(dedup)||0)<600000)return;
    if(!_detailVisitorId){
      let saved=null;try{saved=JSON.parse(localStorage.getItem('mc_view_visitor')||'null');}catch(e){}
      if(saved&&/^[a-zA-Z0-9-]{16,80}$/.test(saved.id)&&now-saved.at<30*86400000)_detailVisitorId=saved.id;
      else{_detailVisitorId=crypto.randomUUID();try{localStorage.setItem('mc_view_visitor',JSON.stringify({id:_detailVisitorId,at:now}));}catch(e){}}
    }
    const body={type:type,targetId:String(targetId),name:name||'',visitorId:_detailVisitorId,device:devType()==='모바일'?'mobile':'pc'};
    if(u&&u.uid){body.id=u.uid;body.tok=u.tok||'';}
    if(point){body.lat=point.lat;body.lng=point.lng;}
    _detailViewSeen.set(dedup,now);
    fetch(WORKER_URL.replace(/\/+$/,'')+'/view-event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),keepalive:true})
      .then(function(r){if(!r.ok)_detailViewSeen.delete(dedup);}).catch(function(){_detailViewSeen.delete(dedup);});
  }catch(e){}
}
let _profilePromise=null;
let _appProfile=null;
function ensureAppProfile(){
  if(_profilePromise) return _profilePromise;
  _profilePromise=(async function(){
    const u=getUser(); if(!u||!u.uid) return false;
    try{
      const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/profile?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''),{cache:'no-store'});
      if(r.status===401){ setUser(null); setTimeout(_resetCourseViewerState,0); if(hadWithdrawal())showMemberBlock('error');else{hideMemberBlock();showGate();} return false; }
      const d=await r.json();
      if(r.status===403&&d.error==='withdrawn-member'){rememberWithdrawal();setUser(null);setTimeout(_resetCourseViewerState,0);_appProfile=null;showMemberBlock('withdrawn');return false;}
      if(!r.ok){showMemberBlock('error');return false;}
      if(d.profile&&d.profile.nick){
        if(d.profile.weekendProfileComplete===false){
          const weekend=await import('/assets/weekend/v2/form.mjs');
          d.profile=await weekend.openCompletion({profile:d.profile,privacyHtml:document.querySelector('#nickModal .signup-privacy-copy').innerHTML,save:function(value){return saveWeekendProfile(value,u);}});
        }
        clearWithdrawal();hideMemberBlock();_appProfile=d.profile; u.nick=d.profile.nick; setUser(u); _receiveServerLegendPrefs(d.profile.legendPrefs); _receiveServerCourseHidden(d.profile.courseHiddenIds); if(window.gtag&&d.profile.memberId)gtag('set',{user_id:d.profile.memberId}); renderAuth(); logVisit(); showNewMemberTutorial(d.profile); CanoemapChannelWelcome.schedule(u,d.profile,WORKER_URL); scheduleRecentAdditions(); return true; }
      hideMemberBlock();return await openNicknameModal(u,d.suggestedNick||'');
    }catch(e){ _profilePromise=null; showMemberBlock('error'); return false; }
  })();
  return _profilePromise;
}
async function saveWeekendProfile(value,u){
  const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'weekend-profile',id:u.uid,tok:u.tok||'',weekendProfile:value,weekendPrivacyAgreed:true})});
  const d=await r.json();if(!r.ok)throw new Error(d.message||(r.status===401?'다시 로그인해 주세요.':'저장하지 못했습니다. 다시 시도해 주세요.'));
  if(!d.profile||d.profile.weekendProfileComplete!==true)throw new Error('정보 저장을 확인하지 못했습니다. 다시 시도해 주세요.');
  _appProfile=d.profile;return d.profile;
}
function openNicknameModal(u,suggestedNick){ return import('/assets/weekend/v2/form.mjs').then(function(weekend){return new Promise(function(resolve){
  const weekendForm=weekend.mountForm(document.getElementById('signupWeekend'));
  const m=document.getElementById('nickModal'), inp=document.getElementById('nickInput'), msg=document.getElementById('nickMsg'), ok=document.getElementById('nickOk'),terms=document.getElementById('termsAgree'),privacy=document.getElementById('privacyAgree');
  inp.value=(suggestedNick||u.kakaoNick||u.nick||'').slice(0,20); terms.checked=false; privacy.checked=false; msg.textContent=''; m.classList.add('open');
  async function submit(){ const nick=(inp.value||'').trim(); if(nick.length<2){ msg.textContent='닉네임을 2자 이상 입력하세요'; return; }
    if(!terms.checked||!privacy.checked){msg.textContent='필수 동의 두 항목을 확인해 주세요';return;}
    let weekendProfile;try{weekendProfile=weekendForm.read();}catch(e){msg.textContent=e.message;weekendForm.focus(e);return;}
    ok.disabled=true; msg.style.color='#778'; msg.textContent='확인 중…';
    try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:u.uid,tok:u.tok||'',nick:nick,termsAgreed:true,privacyAgreed:true,weekendProfile:weekendProfile,dev:devType()})});
      const d=await r.json().catch(function(){return {};});
      if(r.ok&&d.profile){ clearWithdrawal();hideMemberBlock();_appProfile=d.profile; u.nick=d.profile.nick; setUser(u); _receiveServerLegendPrefs(d.profile.legendPrefs); _receiveServerCourseHidden(d.profile.courseHiddenIds); if(window.gtag&&d.profile.memberId)gtag('set',{user_id:d.profile.memberId}); m.classList.remove('open'); renderAuth(); logVisit(); showNewMemberTutorial(d.profile); CanoemapChannelWelcome.schedule(u,d.profile,WORKER_URL); scheduleRecentAdditions(); resolve(true); }
      else if(r.status===403&&d.error==='withdrawn-member'){m.classList.remove('open');rememberWithdrawal();setUser(null);showMemberBlock('withdrawn');resolve(false);}
      else { msg.style.color='#e53935'; msg.textContent=r.status===409?'이미 사용 중인 닉네임입니다':(r.status===401?'다시 로그인해 주세요':(d.message||'한글·영문·숫자와 공백, . _ - 만 사용할 수 있습니다')); }
    }catch(e){ msg.style.color='#e53935'; msg.textContent='저장하지 못했습니다. 다시 시도하세요'; }
    finally{ ok.disabled=false; }
  }
  ok.onclick=submit; inp.onkeydown=function(e){if(e.key==='Enter') submit();}; setTimeout(function(){inp.focus();inp.select();},80);
});}); }
const ONBOARDING_VERSION=1;
let _onboardStep=0;
function _onboardingStorageKey(profile){return 'mc_onboarding_v_'+String((profile&&profile.memberId)||'member').slice(0,20);}
function _onboardingSteps(){
  const mobile=devType()==='모바일';
  return [
    {icon:'🔎',title:'장소부터 찾아보세요',text:'강·호수·런칭지를 검색하거나 지도 아이콘을 '+(mobile?'탭':'클릭')+'하면 상세 정보와 이용자 코멘트를 확인할 수 있어요.'},
    {icon:'📍',title:'지도에서 위치를 확인하세요',text:mobile?'지도를 더블탭하면 선택한 장소의 기본정보와 토지소유 정보를 확인할 수 있어요.':'지도를 우클릭하면 선택한 장소의 기본정보와 토지소유 정보를 확인할 수 있어요.'},
    {icon:'📏',title:'코스와 안전정보를 함께',text:'코스만들기로 물길 거리를 계산하고, 레이어·범례에서 수위·CCTV·규제구역을 켜고 끌 수 있어요.'},
    {icon:'💬',title:'질문과 건의는 오픈채팅에서',text:'카누맵 이용자 오픈채팅방에서 사용법을 질문하고, 오류 제보나 새로운 기능을 건의할 수 있어요.',chat:true}
  ];
}
function _renderOnboarding(){
  const steps=_onboardingSteps(),s=steps[_onboardStep],last=_onboardStep===steps.length-1;
  document.getElementById('onboardCount').textContent=(_onboardStep+1)+' / '+steps.length;
  document.getElementById('onboardIcon').textContent=s.icon;document.getElementById('onboardTitle').textContent=s.title;document.getElementById('onboardText').textContent=s.text;
  const chat=document.getElementById('onboardChat');chat.hidden=!s.chat;
  document.getElementById('onboardDots').innerHTML=steps.map(function(_,i){return '<i'+(i===_onboardStep?' class="on"':'')+'></i>';}).join('');
  const prev=document.getElementById('onboardPrev');prev.style.display=_onboardStep?'block':'none';document.getElementById('onboardNext').textContent=last?'카누맵 시작하기':'다음';
  setTimeout(function(){try{document.getElementById('onboardNext').focus();}catch(e){}},0);
}
function _dismissOnboarding(outcome){
  const el=document.getElementById('onboardingTour');if(el)el.classList.remove('open');
  try{const url=new URL(location.href);if(url.searchParams.has('tutorial')){url.searchParams.delete('tutorial');history.replaceState(null,'',url.pathname+(url.search||'')+url.hash);}}catch(e){}
  const u=getUser(),profile=_appProfile||{};try{localStorage.setItem(_onboardingStorageKey(profile),String(ONBOARDING_VERSION));}catch(e){}
  gaEvent(outcome==='completed'?'onboarding_complete':'onboarding_skip',{version:ONBOARDING_VERSION,step:_onboardStep+1});
  if(u&&u.uid)fetch(WORKER_URL.replace(/\/+$/,'')+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'onboarding-dismiss',outcome:outcome,id:u.uid,tok:u.tok||''})}).then(function(r){return r.json();}).then(function(d){if(d.profile)_appProfile=d.profile;}).catch(function(){});
  scheduleRecentAdditions();
}
function openOnboardingTutorial(source){
  const el=document.getElementById('onboardingTour');if(!el)return;_onboardStep=0;el.classList.add('open');_renderOnboarding();gaEvent('onboarding_start',{version:ONBOARDING_VERSION});
  document.getElementById('onboardSkip').onclick=function(){_dismissOnboarding('skipped');};
  document.getElementById('onboardPrev').onclick=function(){if(_onboardStep>0){_onboardStep--;_renderOnboarding();}};
  document.getElementById('onboardNext').onclick=function(){const last=_onboardStep>=_onboardingSteps().length-1;if(last)_dismissOnboarding('completed');else{_onboardStep++;_renderOnboarding();}};
  document.getElementById('onboardChat').onclick=function(){gaEvent('openchat_click',{placement:'tutorial'});};
  if(source==='mypage')gaEvent('onboarding_replay',{version:ONBOARDING_VERSION});
}
function showNewMemberTutorial(profile){
  const forced=new URLSearchParams(location.search).get('tutorial')==='1';
  const profileVersion=profile&&profile.onboardingVersion==null?ONBOARDING_VERSION:Number(profile&&profile.onboardingVersion);
  if(TOUR_MODE||!profile||(!forced&&(profileVersion>=ONBOARDING_VERSION||_mapUrlOwnsView())))return;
  try{if(!forced&&Number(localStorage.getItem(_onboardingStorageKey(profile))||0)>=ONBOARDING_VERSION)return;}catch(e){}
  openOnboardingTutorial(forced?'link':'new');
}
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&document.getElementById('onboardingTour').classList.contains('open'))_dismissOnboarding('skipped');});
(function(){   // 로그인 콜백(#login=ID&nick=NICK) 처리 + 세션 복원
  const h=location.hash||'', m=h.match(/login=([^&]+)/), nk=h.match(/nick=([^&]*)/), tk=h.match(/tok=([^&]*)/);
  if(m){
    const uid=decodeURIComponent(m[1]), nick=nk?decodeURIComponent(nk[1]):'';
    setUser({uid:uid, nick:nick, kakaoNick:nick, tok:tk?decodeURIComponent(tk[1]):'', t:Date.now()});
    history.replaceState(null,'',location.pathname+location.search);
    gaEvent('login',{method:'kakao'});
  }
})();
// 로그인 관문: 미로그인 시 지도 차단(로그인 화면 표시)
function showGate(){ if(hadWithdrawal()){showMemberBlock('withdrawn');return;} hideMemberBlock();const g=document.getElementById('gate'); document.body.classList.add('gate-open'); if(g) g.style.display='flex'; }
function hideGate(){ const g=document.getElementById('gate'); document.body.classList.remove('gate-open'); if(g) g.style.display='none'; }
function showMemberBlock(kind){
  hideGate();document.body.classList.add('member-blocked');
  const title=document.getElementById('memberBlockedTitle'),desc=document.getElementById('memberBlockedText'),mail=document.getElementById('memberBlockedMail'),retry=document.getElementById('memberBlockedRetry');
  const messages={
    checking:['회원 상태를 확인하는 중입니다','잠시만 기다려 주세요.'],
    complete:['회원 탈퇴가 완료되었습니다','이 계정으로는 카누맵 지도를 이용하거나 바로 재가입할 수 없습니다. 재가입을 원하시면 관리자에게 이메일을 보내 주세요.'],
    withdrawn:['탈퇴한 계정입니다','이 계정으로는 카누맵 지도를 이용하거나 바로 재가입할 수 없습니다. 재가입을 원하시면 관리자에게 이메일을 보내 주세요.'],
    error:['회원 상태를 확인할 수 없습니다','지도를 표시하지 않았습니다. 네트워크를 확인한 뒤 카카오로 다시 로그인해 주세요.']
  };
  const m=messages[kind]||messages.withdrawn;title.textContent=m[0];desc.textContent=m[1];mail.hidden=kind==='checking'||kind==='error';retry.hidden=kind==='checking'||kind==='complete';
}
function hideMemberBlock(){document.body.classList.remove('member-blocked');}
let _notices=[];   // 공지 목록(로드 시 채움)
(function(){
  const gb=document.getElementById('gateLogin');
  if(gb) gb.onclick=function(){ gaEvent('login_start'); location.href=loginWorkerUrl(); };
  const gc=document.getElementById('gateOpenChat');
  if(gc) gc.onclick=function(){ gaEvent('openchat_click',{placement:'landing'}); };
  const retry=document.getElementById('memberBlockedRetry');if(retry)retry.onclick=function(){gaEvent('login_start',{placement:'member_blocked'});location.href=loginWorkerUrl();};
  const u=getUser(); if(u&&u.uid){ hideGate();showMemberBlock('checking');ensureAppProfile().then(function(ok){ if(ok) fetchNotices().then(updateNoticeBadge); }); } else showGate();
})();
function renderAuth(){
  const d=document.getElementById('authbox'); if(!d) return;
  const u=getUser(), myTitle='마이페이지';
  if(u&&u.uid){
    d.innerHTML='<span class="who"><span class="dot"></span><a id="mypageA" title="'+myTitle+'">'+pmEsc(u.nick||'회원')+'</a> <a id="logoutA">로그아웃</a></span>';
    const my=document.getElementById('mypageA'); if(my) L.DomEvent.on(my,'click',function(e){ L.DomEvent.stop(e); openMyPage(); });
    const lo=document.getElementById('logoutA'); if(lo) L.DomEvent.on(lo,'click',function(e){ L.DomEvent.stop(e); setUser(null); _resetCourseViewerState(); _profilePromise=null; _appProfile=null; hideMemberBlock(); const tour=document.getElementById('onboardingTour'); if(tour) tour.classList.remove('open'); gaEvent('logout'); renderAuth(); showGate(); });
  } else {
    d.innerHTML='<button id="loginA">카카오 로그인</button>';
    const lb=document.getElementById('loginA'); if(lb) L.DomEvent.on(lb,'click',function(e){ L.DomEvent.stop(e); gaEvent('login_start'); location.href=loginWorkerUrl(); });
  }
}
const AuthCtl=L.Control.extend({ options:{position:'topright'},
  onAdd:function(){ const d=L.DomUtil.create('div','authbox'); d.id='authbox'; L.DomEvent.disableClickPropagation(d); setTimeout(renderAuth,0); return d; } });
const OpenChatCtl=L.Control.extend({ options:{position:'topright'},
  onAdd:function(){
    const row=L.DomUtil.create('div','map-quick-links'); row.id='openChatCtl';
    const cafe=L.DomUtil.create('a','naver-cafe-btn',row); cafe.id='naverCafeLink'; cafe.href='https://cafe.naver.com/afloat'; cafe.target='_blank'; cafe.rel='noopener noreferrer'; cafe.setAttribute('aria-label','네이버카페 새 창에서 열기'); cafe.innerHTML='<span class="naver-cafe-mark" aria-hidden="true">N</span><span>네이버카페</span>';
    const chat=L.DomUtil.create('a','openchat-btn',row); chat.id='openChatLink'; chat.href='https://open.kakao.com/o/gcURegPi'; chat.target='_blank'; chat.rel='noopener'; chat.setAttribute('aria-label','카누맵 이용자 오픈채팅방 열기'); chat.innerHTML='<span aria-hidden="true">💬</span><span>오픈채팅</span>';
    const school=L.DomUtil.create('a','paddling-school-btn',row); school.id='paddlingSchoolCtl'; school.href='/paddling/'; school.setAttribute('aria-label','패들링 스쿨 열기'); school.innerHTML='<span aria-hidden="true">🛶</span><span>패들링 스쿨</span>';
    L.DomEvent.disableClickPropagation(row);
    L.DomEvent.on(cafe,'click',function(){gaEvent('naver_cafe_click',{placement:'topright'});});
    L.DomEvent.on(chat,'click',function(){gaEvent('openchat_click',{placement:'topright'});});
    L.DomEvent.on(school,'click',function(){gaEvent('paddling_school_click',{placement:'topright'});});
    return row;
  } });
const TourCtl=L.Control.extend({ options:{position:'topright'},
  onAdd:function(){const b=L.DomUtil.create('button','tour-entry');b.type='button';b.id='tourEntry';b.innerHTML=TOUR_MODE?'↩️ 투어모드 종료':'🛶 투어 모드 <span>BETA</span>';b.setAttribute('aria-label',TOUR_MODE?'투어모드 종료':'카누 투어 기록 모드 열기');L.DomEvent.disableClickPropagation(b);L.DomEvent.on(b,'click',function(){if(TOUR_MODE&&((typeof _trk!=='undefined'&&_trk)||(typeof _tourStopping!=='undefined'&&_tourStopping))){toastMsg('진행 중인 투어를 먼저 종료해 주세요');return;}const next=new URL(location.href);if(TOUR_MODE)next.searchParams.delete('tour');else next.searchParams.set('tour','1');location.assign(next.toString());});return b;} });

const ua = navigator.userAgent;
const isiOS = /iphone|ipad|ipod/i.test(ua);
const isAndroid = /android/i.test(ua);

function _reviewPinFromUrl(){const raw=new URLSearchParams(location.search).get('pin');if(!raw)return null;const parts=raw.split(',');if(parts.length!==2)return null;const lat=Number(parts[0]),lng=Number(parts[1]);return Number.isFinite(lat)&&lat>=32&&lat<=40&&Number.isFinite(lng)&&lng>=123&&lng<=132?{lat,lng}:null;}
const _reviewPin=_reviewPinFromUrl();
function _mapUrlOwnsView(){ const q=new URLSearchParams(location.search); return !!_reviewPin||q.has('course')||q.has('measure')||q.has('place')||q.has('trail')||q.has('routes')||q.has('river')||q.get('view')==='roadview'; }
function _savedMapView(){
  if(_mapUrlOwnsView())return null;
  try{const v=JSON.parse(localStorage.getItem('mc_map_view_v1')||'null'),lat=Number(v&&v.lat),lng=Number(v&&v.lng),zoom=Number(v&&v.zoom);
    if(isFinite(lat)&&lat>=-85&&lat<=85&&isFinite(lng)&&lng>=-180&&lng<=180&&isFinite(zoom)&&zoom>=2&&zoom<=19)return {lat:lat,lng:lng,zoom:zoom};
  }catch(e){} return null;
}
const _initialMapView=_savedMapView();
// 한국이 포함된 동아시아를 한 세계의 중앙에 두고, 아메리카는 날짜변경선을 넘어 오른쪽에 배치한다.
const ASIA_WORLD_CENTER=150,WORLD_WEST=ASIA_WORLD_CENTER-180,WORLD_EAST=ASIA_WORLD_CENTER+180;
const WORLD_BOUNDS=L.latLngBounds([[-85.05112878,WORLD_WEST],[85.05112878,WORLD_EAST]]);
const map = L.map('map', {preferCanvas:true,zoomControl:false,zoomSnap:0,wheelPxPerZoomLevel:30,maxBounds:WORLD_BOUNDS,maxBoundsViscosity:1}).setView(_reviewPin?[_reviewPin.lat,_reviewPin.lng]:_initialMapView?[_initialMapView.lat,_initialMapView.lng]:[36.3,127.8],_reviewPin?17:_initialMapView?_initialMapView.zoom:7);
window.map = map;
if(_reviewPin){const pinIcon=L.divIcon({className:'review-location-pin',html:'<span aria-hidden="true">✚</span>',iconSize:[30,30],iconAnchor:[15,15]});L.marker([_reviewPin.lat,_reviewPin.lng],{icon:pinIcon,interactive:true,zIndexOffset:1000}).addTo(map).bindTooltip('제안자가 찍은 지점 · '+_reviewPin.lat.toFixed(6)+', '+_reviewPin.lng.toFixed(6),{permanent:true,direction:'top',offset:[0,-13],className:'review-location-tip'});}
map.createPane('courseTooltipPane');map.getPane('courseTooltipPane').style.zIndex='720';
// 긴 코스명은 내용 폭을 유지하고, 커서가 화면 가장자리에 있어도 말풍선만 안쪽으로 이동한다.
let _courseTipFrame=0;
function _clampCourseHoverTooltip(tooltip){
  const tips=document.querySelectorAll('.leaflet-tooltip.course-hover-tooltip'),el=tooltip&&tooltip.getElement?tooltip.getElement():tips[tips.length-1];
  if(!el||!el.classList.contains('course-hover-tooltip'))return;
  el.style.translate='0px 0';
  const r=el.getBoundingClientRect(),m=map.getContainer().getBoundingClientRect(),left=m.left+12,right=m.right-12;
  const dx=r.left<left?left-r.left:(r.right>right?right-r.right:0);
  el.style.translate=dx+'px 0';
}
function _scheduleCourseTipClamp(e){if(_courseTipFrame)cancelAnimationFrame(_courseTipFrame);const tip=e&&e.tooltip;_courseTipFrame=requestAnimationFrame(function(){_courseTipFrame=0;_clampCourseHoverTooltip(tip);});}
map.on('tooltipopen mousemove zoomend moveend',_scheduleCourseTipClamp);
function _syncSingleWorldMinZoom(){const w=Math.max(1,map.getSize().x),z=Math.max(0,Math.log(w/256)/Math.LN2);map.setMinZoom(z);if(map.getZoom()<z)map.setZoom(z);}
map.whenReady(_syncSingleWorldMinZoom);map.on('resize',_syncSingleWorldMinZoom);
map.on('moveend',function(){if(_mapUrlOwnsView())return;try{const c=map.getCenter();localStorage.setItem('mc_map_view_v1',JSON.stringify({lat:+c.lat.toFixed(6),lng:+c.lng.toFixed(6),zoom:map.getZoom()}));}catch(e){}});
map.attributionControl.setPrefix(false);   // 🇺🇦 깃발 + "Leaflet" 접두사 제거(© OpenStreetMap 만 유지)
let measureMode = false;   // 물길 거리측정 모드
const isTouch = navigator.maxTouchPoints > 0 || (window.matchMedia&&window.matchMedia('(pointer: coarse)').matches);   // 모바일/터치 여부
L.control.zoom({position:'bottomleft'}).addTo(map);
map.addControl(new AuthCtl());   // 카카오 로그인 박스(우상단)
map.addControl(new OpenChatCtl());   // 오픈채팅·패들링 스쿨 한 줄 바로가기
map.addControl(new TourCtl());
const AdminCtl=L.Control.extend({ options:{position:'topright'},
  onAdd:function(){ const d=L.DomUtil.create('div','admin-actions'); d.id='adminActions';
    const sheet=L.DomUtil.create('a','admin-sheet-card',d); sheet.id='adminSheetLink'; sheet.target='_blank'; sheet.rel='noopener'; sheet.title='로그인 및 접속기록 스프레드시트';
    sheet.innerHTML='<span class="sheet-badge">▦</span><span class="cf-t">접속기록</span>';
    const members=L.DomUtil.create('button','admin-members-card',d); members.id='adminMembersBtn'; members.type='button'; members.title='회원 현황';
    members.innerHTML='<span class="sheet-badge">👥</span><span class="cf-t">회원관리</span>';
    const suggestions=L.DomUtil.create('button','admin-suggest-card',d); suggestions.id='adminSuggestionsBtn'; suggestions.type='button'; suggestions.title='장소 제안 검토';
    suggestions.innerHTML='<span class="sheet-badge">📥</span><span class="cf-t">제안 검토</span>';
    L.DomEvent.disableClickPropagation(d);
    L.DomEvent.on(sheet,'click',function(){ gaEvent('admin_sheet_click'); });
    L.DomEvent.on(members,'click',function(){ openAdminMembers(); });
    L.DomEvent.on(suggestions,'click',function(){ location.href=location.origin+'/admin/'; });
    setTimeout(function(){ _updateAdminActions(isAdmin()); _updateAdminSheetLink(isAdmin()); _updateAdminMemberButton(isAdmin()); },0);
    return d; } });

const OSM_ATTR='<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>';
const baseOSM = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
  {maxZoom:19,attribution:OSM_ATTR});   // 이동 범위를 한 세계로 제한하고, 오른쪽 아메리카 구간만 타일 래핑
// 위성지도(단일 베이스) = Esri 또는 VWorld 정사영상. 서브토글(안 B)로 출처 교체.
const SAT_NATIVEZOOM_E=18; // 국내 다수 지역의 마지막 실영상 타일
const SAT_MAXZOOM_E=20;   // z19–20은 z18 영상을 확대 표시
const SAT_MAXZOOM_V=19;   // VWorld 정사영상은 한 단계 더 확대
map.createPane('satLabelsPane'); map.getPane('satLabelsPane').style.zIndex='350'; map.getPane('satLabelsPane').style.pointerEvents='none';
// Esri World Imagery + OSM 반투명 라벨(리 단위 한글 지명, 키 불필요)
const satImgEsri = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  {maxNativeZoom:SAT_NATIVEZOOM_E,maxZoom:SAT_MAXZOOM_E,attribution:'Tiles © Esri'});
// VWorld 공개 XYZ 타일은 인증키를 쓰지 않는다. 주소·검색 API의 키 만료와 지도 표시는 분리한다.
// satLabelsPane은 투명 Hybrid 라벨 전용이며 지도 객체 선택을 가리지 않는다.
const satLabels = L.tileLayer('https://xdworld.vworld.kr/2d/Hybrid/service/{z}/{x}/{y}.png',
  {maxNativeZoom:SAT_MAXZOOM_V,maxZoom:SAT_MAXZOOM_E,pane:'satLabelsPane',attribution:'© VWorld(국토지리정보원)'});
const satImgV = L.tileLayer('https://xdworld.vworld.kr/2d/Satellite/service/{z}/{x}/{y}.jpeg',
  {maxNativeZoom:SAT_MAXZOOM_V,maxZoom:SAT_MAXZOOM_V,attribution:'© VWorld(국토지리정보원)'});
const baseSat = L.layerGroup();   // 내용은 setSatSource 가 Esri/VWorld 로 교체
const JAPAN_LAKES=__JAPAN_LAKES__;   // 일본 국토지리원 조사 호수 77곳
const japanLakeLabels=L.layerGroup();
function _renderJapanLakeLabels(){
  japanLakeLabels.clearLayers(); if(!map.hasLayer(baseSat))return;
  const z=map.getZoom(),bounds=map.getBounds().pad(.08),placed=[];
  (JAPAN_LAKES||[]).slice().sort(function(a,b){return (+a.minZoom||9)-(+b.minZoom||9);}).forEach(function(d){
    if(z<(+d.minZoom||9)||!bounds.contains([d.lat,d.lng]))return;
    const p=map.latLngToContainerPoint([d.lat,d.lng]),gap=z>=10?30:z>=8?42:58;
    if(placed.some(function(q){return Math.abs(q.x-p.x)<gap&&Math.abs(q.y-p.y)<22;}))return;
    placed.push(p); const label=d.ko||d.name,tip=d.ko?(d.ko+' · '+d.name):d.name;
    L.marker([d.lat,d.lng],{interactive:false,keyboard:false,icon:L.divIcon({className:'jp-lake-label',html:'<span title="'+pmEsc(tip)+'">'+pmEsc(label)+'</span>',iconSize:[1,1],iconAnchor:[0,0]})}).addTo(japanLakeLabels);
  });
}
map.on('moveend zoomend',_renderJapanLakeLabels);
map.createPane('offlineBasePane');map.getPane('offlineBasePane').style.zIndex='210';map.getPane('offlineBasePane').style.pointerEvents='none';
const offlineBase=L.layerGroup();
const OFFLINE_ESRI_TEMPLATE='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
const OFFLINE_SAT_MIN_ZOOM=10,OFFLINE_SAT_TARGET_ZOOM=16,OFFLINE_SAT_MAX_TILES=800,OFFLINE_SAT_BUFFER_KM=2;
let _offlinePack=null,_offlineCandidate=null,_offlineBusy=false,_offlineReady=false;
let _offlineDetected=!navigator.onLine;
function _offToast(m){const h=document.getElementById('hint');if(!h)return;h.textContent=m;h.style.opacity='1';clearTimeout(window._offHid);window._offHid=setTimeout(function(){h.style.opacity='0';},3800);}
let _satSrc='esri'; try{ _satSrc=localStorage.getItem('mc_satsrc')||'esri'; }catch(e){}
function setSatSource(src){
  _satSrc=src; try{ localStorage.setItem('mc_satsrc',src); }catch(e){}
  baseSat.clearLayers();
  baseSat.addLayer(src==='vworld' ? satImgV : satImgEsri);
  baseSat.addLayer(satLabels);
  baseSat.addLayer(japanLakeLabels);
  if(map.hasLayer(baseSat)){ const mz=(src==='vworld')?SAT_MAXZOOM_V:SAT_MAXZOOM_E; map.setMaxZoom(mz); if(map.getZoom()>mz) map.setZoom(mz); }
  const now=document.querySelector('#waybackCompare .wayback-now'); if(now) now.textContent='현재 · '+(src==='vworld'?'VWorld':'Esri');
  _syncSatToggle(); _renderJapanLakeLabels();
}
setSatSource(_satSrc);   // baseSat 초기 채움(토글 UI는 아직 없으니 _syncSatToggle 은 no-op)

// ESRI World Imagery Wayback: 선택한 배포본은 지도 이동 중에도 전 영역에 유지한다.
const WAYBACK_CAP='https://wayback.maptiles.arcgis.com/arcgis/rest/services/world_imagery/wmts?request=GetCapabilities&service=WMTS&version=1.0.0';
const WB_HIGH_DIFF_RATIO=.005, WB_MEDIUM_DIFF_RATIO=.10;
let _wbVersions=null, _wbLayer=null, _wbTarget=null, _wbLoadSeq=0, _wbMode='full';
const _wbLocalCache={};
const _wbTileBytesCache=new Map(), _wbPixelCache=new Map();
function _wbLoadVersions(){
  if(_wbVersions) return Promise.resolve(_wbVersions);
  return fetch(WAYBACK_CAP).then(function(r){ if(!r.ok) throw new Error('Wayback '+r.status); return r.text(); }).then(function(txt){
    const xml=(new DOMParser()).parseFromString(txt,'application/xml');
    const rows=Array.from(xml.getElementsByTagNameNS('*','Layer')).map(function(x){
      const tt=x.getElementsByTagNameNS('*','Title')[0], rr=x.getElementsByTagNameNS('*','ResourceURL')[0];
      const title=tt?tt.textContent:'', tpl=rr?rr.getAttribute('template'):'';
      const dm=title.match(/Wayback\s+(\d{4}-\d{2}-\d{2})/), im=tpl.match(/MapServer\/tile\/(\d+)\//);
      return (dm&&im)?{date:dm[1],id:im[1]}:null;
    }).filter(Boolean);
    if(!rows.length) throw new Error('Wayback versions empty');
    _wbVersions=rows; return rows;
  });
}
function _wbTileAt(d,z){
  const n=Math.pow(2,z), lat=Math.max(-85.0511,Math.min(85.0511,+d.lat||0)), lng=+d.lng||0;
  return {x:Math.floor((lng+180)/360*n),y:Math.floor((1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)/2*n)};
}
function _wbTileUrl(id,d,z){
  const p=_wbTileAt(d,z);
  if(id==='current') return 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/'+z+'/'+p.y+'/'+p.x;
  return 'https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/'+id+'/'+z+'/'+p.y+'/'+p.x;
}
function _wbFetchBytes(url){
  if(_wbTileBytesCache.has(url)) return _wbTileBytesCache.get(url);
  const task=fetch(url,{redirect:'follow'}).then(function(r){
    if(!r.ok) throw new Error('Wayback tile '+r.status);
    return r.arrayBuffer();
  }).catch(function(err){ _wbTileBytesCache.delete(url); throw err; });
  _wbTileBytesCache.set(url,task);
  return task;
}
async function _wbDecodePixels(url){
  if(_wbPixelCache.has(url)) return _wbPixelCache.get(url);
  const task=_wbFetchBytes(url).then(async function(bytes){
    const blob=new Blob([bytes]), canvas=document.createElement('canvas');
    canvas.width=64; canvas.height=64;
    let image;
    if(typeof createImageBitmap==='function') image=await createImageBitmap(blob);
    else image=await new Promise(function(resolve,reject){
      const src=URL.createObjectURL(blob), img=new Image();
      img.onload=function(){URL.revokeObjectURL(src);resolve(img);};
      img.onerror=function(){URL.revokeObjectURL(src);reject(new Error('Wayback image decode failed'));};
      img.src=src;
    });
    const ctx=canvas.getContext('2d',{willReadFrequently:true});
    ctx.drawImage(image,0,0,64,64);
    if(image.close) image.close();
    return ctx.getImageData(0,0,64,64).data;
  }).catch(function(err){ _wbPixelCache.delete(url); throw err; });
  _wbPixelCache.set(url,task);
  return task;
}
function _wbSamplePoints(d){
  return [d,{lat:d.lat+.06,lng:d.lng},{lat:d.lat-.06,lng:d.lng},{lat:d.lat,lng:d.lng+.08},{lat:d.lat,lng:d.lng-.08}];
}
function _wbPixelDiffCounts(a,b){
  if(!a||!b||a.length!==b.length) return null;
  let medium=0, high=0, total=0;
  for(let i=0;i<a.length;i+=4){
    const diff=Math.max(Math.abs(a[i]-b[i]),Math.abs(a[i+1]-b[i+1]),Math.abs(a[i+2]-b[i+2]));
    if(diff>=10) medium++;
    if(diff>=20) high++;
    total++;
  }
  return {medium:medium,high:high,total:total};
}
function _wbPixelsMeaningful(a,b){
  const diff=_wbPixelDiffCounts(a,b);
  return !diff||!!diff.total&&(diff.high/diff.total>=WB_HIGH_DIFF_RATIO||diff.medium/diff.total>=WB_MEDIUM_DIFF_RATIO);
}
async function _wbSnapshot(id,points,z){
  return Promise.all(points.map(function(point){return _wbDecodePixels(_wbTileUrl(id,point,z)).catch(function(){return null;});}));
}
function _wbSnapshotMeaningful(a,b){
  let medium=0, high=0, total=0;
  for(let i=0;i<Math.min(a.length,b.length);i++){
    const diff=_wbPixelDiffCounts(a[i],b[i]);
    if(!diff) continue;
    medium+=diff.medium; high+=diff.high; total+=diff.total;
  }
  if(!total) return true;   // 비교 실패 때는 과거 영상을 숨기지 않는 안전한 폴백
  return high/total>=WB_HIGH_DIFF_RATIO||medium/total>=WB_MEDIUM_DIFF_RATIO;
}
async function _wbMapLimit(items,limit,fn){
  const out=new Array(items.length); let next=0;
  async function worker(){while(next<items.length){const i=next++;out[i]=await fn(items[i],i);}}
  await Promise.all(Array.from({length:Math.min(limit,items.length)},worker));
  return out;
}
async function _wbLocalVersions(rows,d,onProgress){
  const key=String(d.cd||'')+'|'+Number(d.lat).toFixed(4)+'|'+Number(d.lng).toFixed(4);
  if(_wbLocalCache[key]) return _wbLocalCache[key];
  const z=14, sigs=new Array(rows.length);
  let next=0, done=0;
  async function worker(){
    while(next<rows.length){
      const i=next++, v=rows[i];
      try{
        const b=await _wbFetchBytes(_wbTileUrl(v.id,d,z));
        const h=await crypto.subtle.digest('SHA-256',b);
        sigs[i]=Array.from(new Uint8Array(h)).map(function(x){return x.toString(16).padStart(2,'0');}).join('');
      }catch(e){ sigs[i]=v.id; }
      done++; if(onProgress) onProgress(done,rows.length,'배포본 정리');
    }
  }
  await Promise.all(Array.from({length:8},worker));
  const candidates=[];
  for(let i=0;i<rows.length;){
    let j=i; while(j+1<rows.length&&sigs[j+1]===sigs[i]) j++;
    candidates.push(rows[j]);   // 같은 영상이 이어진 배포본 중 실제로 처음 등장한 날짜
    i=j+1;
  }
  const points=_wbSamplePoints(d), current=await _wbSnapshot('current',points,z);
  done=0;
  const snapshots=await _wbMapLimit(candidates,2,async function(v){
    const result=await _wbSnapshot(v.id,points,z);
    done++; if(onProgress) onProgress(done,candidates.length,'화면 5지점 비교');
    return result;
  });
  const changed=[]; let baseline=current;
  candidates.forEach(function(v,i){
    if(_wbSnapshotMeaningful(baseline,snapshots[i])){changed.push(v);baseline=snapshots[i];}
  });
  const result={rows:changed,excluded:rows.length-changed.length,total:rows.length};
  _wbLocalCache[key]=result;
  return result;
}
function _wbDraw(){
  if(!_wbTarget) return;
  const sel=document.getElementById('waybackDate');
  if(!sel||!sel.value) return;
  if(_wbLayer) map.removeLayer(_wbLayer);
  const url='https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/'+sel.value+'/{z}/{y}/{x}';
  _wbLayer=L.tileLayer(url,{maxNativeZoom:SAT_NATIVEZOOM_E,maxZoom:SAT_MAXZOOM_E,opacity:1,attribution:'Historical imagery © Esri Wayback'}).addTo(map);
  _wbLayer.bringToFront(); if(map.hasLayer(satLabels)) satLabels.bringToFront();
  _wbLayer.on('load tileload',_wbClip);
  requestAnimationFrame(_wbClip);
  const old=document.querySelector('#waybackCompare .wayback-old');
  if(old) old.textContent='과거 · '+(sel.options[sel.selectedIndex]?(sel.options[sel.selectedIndex].dataset.date||sel.options[sel.selectedIndex].text):'선택 시점');
  const ui=document.getElementById('waybackCompare'); if(ui) ui.classList.add('on');
  try{ localStorage.setItem('mc_wayback_id',sel.value); }catch(e){}
}
function _wbClip(){
  if(!_wbLayer) return;
  const c=_wbLayer.getContainer(); if(!c) return;
  if(_wbMode!=='split'){ c.style.clip=''; return; }
  const sz=map.getSize(), nw=map.containerPointToLayerPoint([0,0]), se=map.containerPointToLayerPoint([sz.x,sz.y]);
  const mid=map.containerPointToLayerPoint([Math.round(sz.x/2),0]).x;
  c.style.clip='rect('+nw.y+'px '+se.x+'px '+se.y+'px '+mid+'px)';
}
function _wbSetMode(mode){
  _wbMode=mode==='split'?'split':'full';
  document.querySelectorAll('#waybackMode [data-mode]').forEach(function(b){b.classList.toggle('on',b.dataset.mode===_wbMode);});
  const ui=document.getElementById('waybackCompare'); if(ui) ui.classList.toggle('split',_wbMode==='split');
  _wbClip();
}
function _closeWayback(){
  _wbLoadSeq++;
  if(_wbLayer){ map.removeLayer(_wbLayer); _wbLayer=null; }
  _wbTarget=null;
  const p=document.getElementById('waybackCtl'); if(p) p.classList.remove('on');
  const ui=document.getElementById('waybackCompare'); if(ui) ui.classList.remove('on');
  const c=_layerControl&&_layerControl.getContainer(); if(c) c.style.width='';
}
map.on('move zoom resize',_wbClip);
function _openWaybackAtMapCenter(){
  const center=map.getCenter();
  const d={cd:'map-center:'+Number(center.lat).toFixed(4)+','+Number(center.lng).toFixed(4),lat:center.lat,lng:center.lng,lake:'현재 지도 중심'};
  const loadSeq=++_wbLoadSeq;
  _wbTarget=d;
  if(map.hasLayer(baseOSM)) map.removeLayer(baseOSM);
  if(map.hasLayer(offlineBase)) map.removeLayer(offlineBase);
  if(!map.hasLayer(baseSat)) baseSat.addTo(map);
  if(_layerControl&&_layerControl._update) _layerControl._update();
  _mountWaybackOpen();
  try{ localStorage.setItem('mc_basemap','위성지도'); }catch(e){}
  map.attributionControl.removeAttribution('간이 지도 &copy; OpenStreetMap 기여자');
  map.setMaxZoom(SAT_MAXZOOM_E); if(map.getZoom()<11) map.setView([d.lat,d.lng],11); else map.panTo([d.lat,d.lng]);
  const p=document.getElementById('waybackCtl'), sel=document.getElementById('waybackDate'), nm=document.getElementById('waybackName'), note=document.getElementById('waybackNote');
  if(!p||!sel) return;
  p.classList.add('on'); if(nm) nm.textContent=d.lake+' 주변';
  let ui=document.getElementById('waybackCompare');
  if(!ui){ ui=L.DomUtil.create('div','wayback-compare',map.getContainer()); ui.id='waybackCompare';
    ui.innerHTML='<div class="wayback-side wayback-now">현재 · '+(_satSrc==='vworld'?'VWorld':'Esri')+'</div><div class="wayback-divider"></div><div class="wayback-side wayback-old">과거 위성영상</div>'; }
  _wbSetMode('full');
  const c=_layerControl&&_layerControl.getContainer(); if(c) c.style.width='232px';
  sel.disabled=true; sel.innerHTML='<option>과거 영상 목록 불러오는 중…</option>';
  _wbLoadVersions().then(function(rows){
    if(loadSeq!==_wbLoadSeq) return null;
    sel.innerHTML='<option>배포본 분석 중…</option>';
    return _wbLocalVersions(rows,d,function(done,total,stage){ if(loadSeq===_wbLoadSeq) sel.innerHTML='<option>'+stage+'… '+done+'/'+total+'</option>'; });
  }).then(function(result){
    if(loadSeq!==_wbLoadSeq||!result) return;
    if(!result.rows.length){
      if(_wbLayer){map.removeLayer(_wbLayer);_wbLayer=null;}
      sel.innerHTML='<option>현재와 뚜렷하게 다른 영상 없음</option>'; sel.disabled=true;
      if(note) note.textContent='현재 화면 5개 지점을 픽셀 비교했지만 현재와 뚜렷하게 다른 과거 영상을 찾지 못했습니다. 날짜는 촬영일이 아닌 ESRI 배포일입니다.';
      return;
    }
    let saved=''; try{ saved=localStorage.getItem('mc_wayback_id')||''; }catch(e){}
    const hasSaved=result.rows.some(function(v){return v.id===saved;});
    sel.innerHTML=result.rows.map(function(v){return '<option value="'+v.id+'" data-date="'+v.date+'"'+(hasSaved&&v.id===saved?' selected':'')+'>'+v.date+' 배포 · 변화 확인</option>';}).join('');
    if(note) note.textContent='현재 화면 5개 지점을 픽셀 비교해 동일·미세 차이 배포본 '+result.excluded+'개를 제외했습니다. 날짜는 촬영일이 아닌 ESRI 배포일입니다.';
    sel.disabled=false; _wbDraw();
  }).catch(function(){ if(loadSeq===_wbLoadSeq) sel.innerHTML='<option>영상 목록을 불러오지 못했습니다</option>'; });
  _syncSatToggle(); gaEvent('wayback_open');
}

// ---- 외부 지도 딥링크 (안드로이드 intent / iOS scheme / 데스크톱 웹) ----
function extLinks(lat,lng,label,hasRv,placeId){   // hasRv===false 면 로드뷰 링크 숨김(없는 곳)
  const nm=(label||'위치').replace(/,/g,' ').trim().slice(0,30)||'위치';
  const enc=encodeURIComponent(nm);
  let k,n,r,tgt='';
  const rvWeb='https://map.kakao.com/link/roadview/'+lat+','+lng;   // 카카오 웹 로드뷰
  if(isAndroid){
    k='intent://look?p='+lat+','+lng+'#Intent;scheme=kakaomap;package=net.daum.android.map;S.browser_fallback_url='+encodeURIComponent('https://map.kakao.com/link/map/'+enc+','+lat+','+lng)+';end';
    n='intent://place?lat='+lat+'&lng='+lng+'&name='+enc+'&appname=canoe.crowdbase.kr#Intent;scheme=nmap;package=com.nhn.android.nmap;S.browser_fallback_url='+encodeURIComponent('https://map.naver.com/p/search/'+lat+','+lng)+';end';
    r='intent://look?p='+lat+','+lng+'#Intent;scheme=kakaomap;package=net.daum.android.map;S.browser_fallback_url='+encodeURIComponent(rvWeb)+';end';
  }else if(isiOS){
    k='kakaomap://look?p='+lat+','+lng;
    n='nmap://place?lat='+lat+'&lng='+lng+'&name='+enc+'&appname=canoe.crowdbase.kr';
    r='kakaomap://look?p='+lat+','+lng;
  }else{
    k='https://map.kakao.com/link/map/'+enc+','+lat+','+lng;
    n='https://map.naver.com/p/search/'+lat+','+lng;
    r=rvWeb;
    tgt=' target="_blank" rel="noopener"';
  }
  const sn=nm.replace(/['"\\]/g,'');
  const sid=placeId==null?'null':('\''+String(placeId).replace(/['"\\]/g,'')+'\'');
  const rvLink=(hasRv===false)?'':' &middot; <a onclick="openRoadview('+lat+','+lng+',\''+sn+'\','+sid+')" style="color:#1565c0;cursor:pointer">🛣️로드뷰</a>';
  return '<br><a href="'+k+'"'+tgt+'>카카오맵</a> &middot; <a href="'+n+'"'+tgt+'>네이버맵</a>'+rvLink;
}
// ---- 카카오 로드뷰 인앱 임베드 ----
let _kakaoReady=false,_rvClient=null,_rv=null,_rvSeq=0,_rvShareState=null,_rvUrlOpened=false,_rvOpenedFromUrl=false,_rvPendingView=null;
(function(){ try{ if(window.kakao&&kakao.maps){ kakao.maps.load(function(){ _kakaoReady=true; _rvClient=new kakao.maps.RoadviewClient(); }); } }catch(e){} })();
function _applyPendingRvView(){
  const p=_rvPendingView;if(!p||p.seq!==_rvSeq||!_rv)return;
  [0,120,320].forEach(function(delay){setTimeout(function(){if(_rvPendingView!==p||p.seq!==_rvSeq)return;try{_rv.setViewpoint({pan:p.pan,tilt:p.tilt,zoom:p.zoom});}catch(e){}},delay);});
  setTimeout(function(){if(_rvPendingView===p)_rvPendingView=null;},450);
}
function _ensureRv(){
  if(!_rv&&_kakaoReady){try{_rv=new kakao.maps.Roadview(document.getElementById('rvView'));kakao.maps.event.addListener(_rv,'init',_applyPendingRvView);kakao.maps.event.addListener(_rv,'panoid_changed',_applyPendingRvView);}catch(e){}}
  return _rv;
}
function _clearRoadviewUrl(){
  if(!_rvOpenedFromUrl)return;_rvOpenedFromUrl=false;
  const u=new URL(location.href);['view','rvAt','rvPano','rvView','rvName'].forEach(function(k){u.searchParams.delete(k);});
  history.replaceState(null,'',u.pathname+(u.searchParams.toString()?'?'+u.searchParams.toString():'')+u.hash);
}
function closeRvModal(){ document.getElementById('rvModal').classList.remove('open');_clearRoadviewUrl(); }
document.addEventListener('keydown',function(e){
  if(e.key!=='Escape'||!document.getElementById('rvModal').classList.contains('open'))return;
  e.preventDefault();e.stopImmediatePropagation();closeRvModal();
},true);
function _validRvCoord(lat,lng){return isFinite(lat)&&isFinite(lng)&&lat>=32&&lat<=40&&lng>=123&&lng<=132;}
function _rvCurrentState(){
  const s=Object.assign({},_rvShareState||{});
  try{const p=_rv&&_rv.getPosition&&_rv.getPosition();if(p){s.lat=+p.getLat();s.lng=+p.getLng();}}catch(e){}
  try{const v=_rv&&_rv.getViewpointWithPanoId&&_rv.getViewpointWithPanoId();if(v){s.panoId=+v.panoId;s.pan=+v.pan;s.tilt=+v.tilt;s.zoom=+v.zoom;}}catch(e){}
  return s;
}
function roadviewShareUrl(){
  const s=_rvCurrentState();if(!_validRvCoord(s.lat,s.lng))return '';
  const u=new URL(location.origin+location.pathname);
  if(s.placeId!=null&&String(s.placeId))u.searchParams.set('place',String(s.placeId));
  u.searchParams.set('view','roadview');u.searchParams.set('rvAt',(+s.lat).toFixed(6)+','+(+s.lng).toFixed(6));
  if(isFinite(s.panoId)&&s.panoId>0)u.searchParams.set('rvPano',String(Math.round(s.panoId)));
  if(isFinite(s.pan)&&isFinite(s.tilt)&&isFinite(s.zoom))u.searchParams.set('rvView',(+s.pan).toFixed(1)+','+(+s.tilt).toFixed(1)+','+(+s.zoom).toFixed(1));
  if(s.name)u.searchParams.set('rvName',String(s.name).slice(0,60));
  return u.toString();
}
function shareRoadview(){
  const u=roadviewShareUrl();if(!u)return;
  gaEvent('roadview_share',{name:(_rvShareState&&_rvShareState.name)||''});
  if(navigator.share){navigator.share({url:u}).catch(function(){});}
  else if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(u).then(function(){alert('로드뷰 URL이 복사됐어요!\n'+u);}).catch(function(){prompt('아래 URL 복사',u);});}
  else prompt('아래 URL 복사',u);
}
function _setRvProviderState(kind,state,label,title){
  const b=document.querySelector('.rv-provider[data-rv-provider="'+kind+'"]');if(!b)return;
  b.dataset.state=state;b.disabled=state!=='available';b.setAttribute('aria-disabled',b.disabled?'true':'false');
  const s=b.querySelector('.rv-provider-status');if(s)s.textContent=label||'';
  if(title)b.title=title;else b.removeAttribute('title');
}
function _resetRoadviewAvailability(){
  _setRvProviderState('naver','unverified','확인 키 필요','네이버 파노라마 존재 확인에는 Naver Maps API 키와 등록 도메인이 필요합니다.');
  _setRvProviderState('google','unverified','확인 키 필요','Google Street View 존재 확인에는 인증된 Street View metadata API가 필요합니다.');
  _setRvProviderState('googleAerial','available','기본지도','Google 위성·항공 기본지도를 같은 좌표에서 엽니다. 360도 파노라마가 아닙니다.');
}
function _rvProviderUrl(kind){
  const s=_rvCurrentState();if(!_validRvCoord(s.lat,s.lng))return '';
  const lat=(+s.lat).toFixed(6),lng=(+s.lng).toFixed(6);
  if(kind==='naver')return 'https://map.naver.com/p/search/'+encodeURIComponent(lat+','+lng);
  if(kind==='google'){
    let u='https://www.google.com/maps/@?api=1&map_action=pano&viewpoint='+encodeURIComponent(lat+','+lng);
    if(isFinite(s.pan))u+='&heading='+encodeURIComponent((+s.pan).toFixed(1));
    if(isFinite(s.tilt))u+='&pitch='+encodeURIComponent((+s.tilt).toFixed(1));
    if(isFinite(s.zoom))u+='&fov='+Math.round(Math.max(20,Math.min(100,90-(+s.zoom)*15)));
    return u;
  }
  if(kind==='googleAerial')return 'https://www.google.com/maps/@?api=1&map_action=map&center='+encodeURIComponent(lat+','+lng)+'&zoom=18&basemap=satellite';
  return '';
}
function openRoadviewProvider(kind){const b=document.querySelector('.rv-provider[data-rv-provider="'+kind+'"]');if(!b||b.disabled)return;const u=_rvProviderUrl(kind);if(u){gaEvent('roadview_compare',{provider:kind});window.open(u,'_blank','noopener');}}
function _rvShotDate(lat,lng){   // 촬영시기(카카오 로드뷰 검색 API — SDK가 쓰는 것과 동일)
  const el=document.getElementById('rvDate'); if(el) el.textContent='';
  fetch('https://rv.map.kakao.com/roadview-search/v2/nodes?PX='+lng+'&PY='+lat+'&RAD=150&INPUT=wgs&PAGE_SIZE=1&SERVICE=mapjsapiv3')
    .then(function(r){return r.json();})
    .then(function(j){ const s=(((j||{}).street_view||{}).streetList||[])[0];
      if(s&&s.shot_date&&el){ const d=s.shot_date.slice(0,10).split('-'); el.textContent='📷 '+d[0]+'.'+(+d[1])+'.'+(+d[2])+' 촬영'; } })
    .catch(function(){});
}
function _applyRvViewpoint(seq,state){
  if(!state||!isFinite(state.pan)||!isFinite(state.tilt)||!isFinite(state.zoom))return;
  _rvPendingView={seq:seq,pan:+state.pan,tilt:+state.tilt,zoom:+state.zoom};_applyPendingRvView();
}
function openRoadview(lat,lng,name,placeId,state){
  lat=+lat;lng=+lng;if(!_validRvCoord(lat,lng))return;
  if(!window.kakao||!kakao.maps||!_rvClient){ window.open('https://map.kakao.com/link/roadview/'+lat+','+lng,'_blank'); return; }  // SDK 미동작 시 외부 폴백
  const seq=++_rvSeq,view=document.getElementById('rvView'),date=document.getElementById('rvDate'),msg=document.getElementById('rvMsg');
  _rvShareState={lat:lat,lng:lng,name:String(name||'로드뷰').slice(0,60),placeId:placeId==null?null:String(placeId)};
  if(typeof gaEvent==='function') gaEvent('roadview_open');
  document.getElementById('rvTitle').textContent='🛣️ '+(name||'로드뷰');
  view.style.display='none'; date.style.display='none'; date.textContent='';
  msg.textContent='로드뷰 확인 중…'; msg.style.display='block';
  document.getElementById('rvModal').classList.add('open');
  _resetRoadviewAvailability(lat,lng,seq);
  const pos=new kakao.maps.LatLng(lat,lng), rv=_ensureRv();
  if(!rv){ msg.textContent='근처에 로드뷰가 없습니다.'; return; }
  setTimeout(function(){
    _rvClient.getNearestPanoId(pos,120,function(panoId){
      if(seq!==_rvSeq)return;
      if(panoId!=null){ view.style.display='block'; date.style.display='block'; msg.style.display='none';rv.relayout();_applyRvViewpoint(seq,state);rv.setPanoId(state&&isFinite(state.panoId)&&state.panoId>0?Math.round(state.panoId):panoId,pos);_rvShotDate(lat,lng);setTimeout(function(){if(seq===_rvSeq)rv.relayout();},250); }
      else { view.style.display='none';date.style.display='none';date.textContent='';msg.textContent='근처에 로드뷰가 없습니다.';msg.style.display='block'; }
    });
  }, 90);
}
function _roadviewStateFromUrl(){
  const u=new URL(location.href);if(u.searchParams.get('view')!=='roadview')return null;
  const at=(u.searchParams.get('rvAt')||'').split(',').map(Number),v=(u.searchParams.get('rvView')||'').split(',').map(Number),p=Number(u.searchParams.get('rvPano'));
  return {lat:at[0],lng:at[1],name:(u.searchParams.get('rvName')||'로드뷰').slice(0,60),placeId:u.searchParams.get('place'),panoId:p,
    pan:isFinite(v[0])?((v[0]%360)+360)%360:NaN,tilt:isFinite(v[1])?Math.max(-90,Math.min(90,v[1])):NaN,zoom:isFinite(v[2])?Math.max(-3,Math.min(3,v[2])):NaN};
}
function restoreRoadviewFromUrl(){
  const s=_roadviewStateFromUrl();if(!s||!_validRvCoord(s.lat,s.lng)||_rvUrlOpened)return false;_rvUrlOpened=true;_rvOpenedFromUrl=true;
  let tries=0;(function waitSdk(){if(_kakaoReady&&_rvClient){map.setView([s.lat,s.lng],16);openRoadview(s.lat,s.lng,s.name,s.placeId,s);return;}if(tries++<50)setTimeout(waitSdk,120);else{const seq=++_rvSeq;_rvShareState=s;document.getElementById('rvTitle').textContent='🛣️ '+s.name;document.getElementById('rvView').style.display='none';document.getElementById('rvMsg').textContent='카카오 로드뷰를 불러오지 못했습니다. 확인 가능한 다른 서비스를 점검합니다.';document.getElementById('rvMsg').style.display='block';document.getElementById('rvModal').classList.add('open');_resetRoadviewAvailability(s.lat,s.lng,seq);}})();return true;
}
setTimeout(restoreRoadviewFromUrl,0);

// ---- 역지오코딩: V-World 직접 호출(JSONP, 지번) → 실패시 Nominatim ----
let _jpId=0;
function vworldReverse(lat,lng){
  return new Promise(function(resolve){
    if(!VKEY){ resolve(null); return; }
    const name='__vw'+(_jpId++); let done=false;
    const s=document.createElement('script');
    function cleanup(){ try{ delete window[name]; }catch(e){} if(s.parentNode) s.parentNode.removeChild(s); }
    const timer=setTimeout(function(){ if(!done){ done=true; cleanup(); resolve(null);} }, 6000);
    window[name]=function(d){ if(done) return; done=true; clearTimeout(timer);
      try{ const r=d.response;
        if(r&&r.status==='OK'&&r.result&&r.result.length){
          const par=r.result.find(function(x){return x.type==='parcel';});
          const road=r.result.find(function(x){return x.type==='road';});
          resolve({parcel:par?par.text:'', road:road?road.text:''});
        } else resolve(null);
      }catch(e){ resolve(null); } cleanup();
    };
    s.onerror=function(){ if(!done){ done=true; clearTimeout(timer); cleanup(); resolve(null);} };
    s.src='https://api.vworld.kr/req/address?service=address&request=getAddress&version=2.0&crs=EPSG:4326'+
          '&type=both&format=json&point='+lng+','+lat+'&key='+VKEY+'&callback='+name;
    document.body.appendChild(s);
  });
}
function vworldJsonp(path,params,timeoutMs){
  return new Promise(function(resolve,reject){
    if(!VKEY){reject(new Error('not-configured'));return;}
    const name='__vwj'+(_jpId++),s=document.createElement('script');let done=false;
    function cleanup(){try{delete window[name];}catch(e){}if(s.parentNode)s.parentNode.removeChild(s);}
    const timer=setTimeout(function(){if(!done){done=true;cleanup();reject(new Error('upstream'));}},timeoutMs||10000);
    window[name]=function(d){
      if(done)return;done=true;clearTimeout(timer);cleanup();
      const response=d&&d.response,error=response&&response.error||d&&d.error;
      if(error||(response&&response.status==='ERROR')){
        const code=String(error&&error.code||'').toUpperCase();
        reject(new Error(code==='EXPIRE_KEY'?'expired-key':(/KEY|DOMAIN|AUTH/.test(code)?'auth-error':(/LIMIT|QUOTA/.test(code)?'rate-limit':'upstream'))));return;
      }
      resolve(d);
    };
    s.onerror=function(){if(!done){done=true;clearTimeout(timer);cleanup();reject(new Error('upstream'));}};
    const q=Object.keys(params||{}).map(function(k){return encodeURIComponent(k)+'='+encodeURIComponent(params[k]);}).join('&');
    s.src='https://api.vworld.kr'+path+'?'+q+'&key='+encodeURIComponent(VKEY)+'&domain='+encodeURIComponent(location.origin)+'&callback='+name;
    document.body.appendChild(s);
  });
}
// ---- 전방 검색: V-World 검색 API(JSONP) — 도로명/지번 주소·장소 ----
function vworldSearch(q, type, category, size){
  return new Promise(function(resolve){
    if(!VKEY){ resolve([]); return; }
    const name='__vws'+(_jpId++); let done=false;
    const s=document.createElement('script');
    function cleanup(){ try{ delete window[name]; }catch(e){} if(s.parentNode) s.parentNode.removeChild(s); }
    const timer=setTimeout(function(){ if(!done){ done=true; cleanup(); resolve([]);} }, 6000);
    window[name]=function(d){ if(done) return; done=true; clearTimeout(timer);
      try{ const r=d.response;
        if(r&&r.status==='OK'&&r.result&&r.result.items){
          resolve(r.result.items.map(function(it){
            const a=it.address||{};
            const title=_cleanSearchText(it.title||'');
            const addr=(category==='road'?a.road:category==='parcel'?a.parcel:'')||a.road||a.parcel||'';
            const disp=addr||title||'';
            return {lat:+(it.point&&it.point.y), lng:+(it.point&&it.point.x), title:title||disp, addr:addr, road:a.road||'', parcel:a.parcel||'', region:_regionText(addr), disp:disp};
          }).filter(function(x){ return isFinite(x.lat)&&isFinite(x.lng); }));
        } else resolve([]);
      }catch(e){ resolve([]); } cleanup();
    };
    s.onerror=function(){ if(!done){ done=true; clearTimeout(timer); cleanup(); resolve([]);} };
    s.src='https://api.vworld.kr/req/search?service=search&request=search&version=2.0&crs=EPSG:4326'
      +'&size='+(size||8)+'&page=1&type='+type+(category?'&category='+category:'')+'&format=json'
      +'&query='+encodeURIComponent(q)+'&key='+VKEY+'&callback='+name;
    document.body.appendChild(s);
  });
}
function _adminLeaf(title){const p=_cleanSearchText(title).split(/\s+/).filter(Boolean);return p[p.length-1]||'';}
function _adminLevelLabel(level,leaf){return level==='L1'?'시·도':(level==='L2'?'시·군·구':(level==='L3'?(/동$/.test(leaf)?'법정동':'법정 읍·면'):'법정 리'));}
async function vworldDistrictSearch(q){
  if(!VKEY)return [];
  const nq=_cleanSearchText(q).replace(/\s/g,'').toLowerCase(),levels=['L1','L2','L3','L4'];
  const rows=await Promise.all(levels.map(async function(level){
    try{
      const d=await vworldJsonp('/req/search',{service:'search',request:'search',version:'2.0',size:'30',page:'1',query:q,type:'district',category:level,format:'json',crs:'EPSG:4326'},9000);
      const r=d&&d.response,it=r&&r.status==='OK'&&r.result&&r.result.items;
      const mapped=(it||[]).map(function(x){const title=_cleanSearchText(x.title||''),leaf=_adminLeaf(title),p=x.point||{};return {kind:'admin',adminLevel:level,adminId:String(x.id||''),label:'🗺️ '+leaf,sub:title+' · '+_adminLevelLabel(level,leaf),disp:title,lat:+p.y,lng:+p.x};}).filter(function(x){const leaf=_adminLeaf(x.disp);return isFinite(x.lat)&&isFinite(x.lng)&&leaf&&(level!=='L4'||/리$/.test(leaf));});
      // 수원시·청주시처럼 일반구로 분할된 시는 여러 구 경계를 하나의 시 결과로 묶는다.
      if(level==='L2'){
        const cityGroups={};mapped.forEach(function(x){const parts=x.disp.split(/\s+/),leaf=parts[parts.length-1],city=parts.slice(0,-1).reverse().find(function(p){return /시$/.test(p);});if(!/구$/.test(leaf)||!city)return;const cityN=city.replace(/\s/g,'').toLowerCase();if(cityN.indexOf(nq)<0)return;const i=parts.indexOf(city),full=parts.slice(0,i+1).join(' ');(cityGroups[full]||(cityGroups[full]=[])).push(x);});
        const grouped=Object.keys(cityGroups).filter(function(full){return cityGroups[full].length>1;}).map(function(full){const g=cityGroups[full],city=_adminLeaf(full);return {kind:'admin',adminLevel:'L2GROUP',adminId:'CITY:'+full,label:'🗺️ '+city,sub:full+' · 시',disp:full,lat:g[0].lat,lng:g[0].lng,adminPoints:g.map(function(x){return [x.lng,x.lat];})};});
        if(grouped.length)return grouped;
      }
      return mapped.filter(function(x){const leaf=_adminLeaf(x.disp).replace(/\s/g,'').toLowerCase();return leaf.indexOf(nq)>=0||nq.indexOf(leaf)>=0;});
    }catch(e){return [];}
  }));
  const seen={};return [].concat.apply([],rows).filter(function(x){const k=x.adminLevel+':'+x.adminId;if(seen[k])return false;seen[k]=true;return true;}).slice(0,20);
}
let _hjdIndex=null,_hjdIndexLoading=null;const _hjdChunks={},_hjdChunkLoading={};
function _loadHjdIndex(){
  if(_hjdIndex)return Promise.resolve(_hjdIndex);
  if(_hjdIndexLoading)return _hjdIndexLoading;
  _hjdIndexLoading=fetch('./admin_dong_index.json?v='+DATAVER.hjd).then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json();}).then(function(d){
    _hjdIndex=d;
    return d;
  }).finally(function(){_hjdIndexLoading=null;});
  return _hjdIndexLoading;
}
async function _hjdSearch(q){
  try{
    const d=await _loadHjdIndex(),nq=_cleanSearchText(q).replace(/\s/g,'').toLowerCase();
    if(!nq)return [];
    return (d.items||[]).filter(function(x){return String(x.name||'').replace(/\s/g,'').toLowerCase().indexOf(nq)>=0;})
      .sort(function(a,b){const aa=_adminLeaf(a.name).replace(/\s/g,'').toLowerCase(),bb=_adminLeaf(b.name).replace(/\s/g,'').toLowerCase();return Number(bb===nq)-Number(aa===nq)||Number(bb.indexOf(nq)===0)-Number(aa.indexOf(nq)===0)||a.name.localeCompare(b.name,'ko');})
      .slice(0,20).map(function(x){return {kind:'admin',adminLevel:'HJD',adminId:x.id,sidoCode:x.sido,label:'🗺️ '+_adminLeaf(x.name),sub:x.name+' · 행정동 ('+(d.metadata&&d.metadata.asOf||'기준일 미상')+' 기준)',disp:x.name,lat:x.lat,lng:x.lng};});
  }catch(e){return [];}
}
function _loadHjdFeature(x){
  const sido=String(x.sidoCode||'');if(!/^\d{2}$/.test(sido))return Promise.reject(new Error('invalid-sido'));
  if(!_hjdChunkLoading[sido]&&!_hjdChunks[sido])_hjdChunkLoading[sido]=fetch('./admin_dong/'+sido+'.geojson?v='+DATAVER.hjd)
    .then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json();})
    .then(function(fc){_hjdChunks[sido]=fc;return fc;}).finally(function(){delete _hjdChunkLoading[sido];});
  return (_hjdChunks[sido]?Promise.resolve(_hjdChunks[sido]):_hjdChunkLoading[sido]).then(function(fc){
    const f=(fc.features||[]).find(function(v){return String(v.properties&&v.properties.adm_cd)===String(x.adminId);});
    if(!f)throw new Error('not-found');return f;
  });
}
function _riCandidates(q,rows){
  const nq=_cleanSearchText(q).replace(/\s/g,'').toLowerCase(),seen={},out=[];
  (rows||[]).forEach(function(x){
    const parcel=_cleanSearchText(x.parcel||x.addr||''),parts=parcel.split(/\s+/).filter(Boolean),i=parts.findIndex(function(p){return /리$/.test(p);});
    if(i<0)return;const leaf=parts[i],full=parts.slice(0,i+1).join(' '),compact=full.replace(/\s/g,'').toLowerCase();
    if(leaf.replace(/\s/g,'').toLowerCase().indexOf(nq)<0&&compact.indexOf(nq)<0&&nq.indexOf(leaf.replace(/\s/g,'').toLowerCase())<0)return;
    if(seen[full])return;seen[full]=true;out.push({kind:'admin',adminLevel:'RI',adminId:full,label:'🗺️ '+leaf,sub:full+' · 리',disp:full,lat:x.lat,lng:x.lng});
  });
  return out.slice(0,20);
}
function _adminRingArea(ring){
  if(!Array.isArray(ring)||ring.length<4)return 0;let sum=0;
  for(let i=0,j=ring.length-1;i<ring.length;j=i++)sum+=(Number(ring[j][0])||0)*(Number(ring[i][1])||0)-(Number(ring[i][0])||0)*(Number(ring[j][1])||0);
  return Math.abs(sum/2);
}
function _mdlNearest(point,line){
  let best=null,bestD=Infinity;
  for(let i=1;i<line.length;i++){
    const a=line[i-1],b=line[i],dx=b[0]-a[0],dy=b[1]-a[1],den=dx*dx+dy*dy;
    let t=den?((point[0]-a[0])*dx+(point[1]-a[1])*dy)/den:0;t=Math.max(0,Math.min(1,t));
    const q=[a[0]+dx*t,a[1]+dy*t],dd=(point[0]-q[0])*(point[0]-q[0])+(point[1]-q[1])*(point[1]-q[1]);
    if(dd<bestD){bestD=dd;best={point:q,index:i-1,t:t,signed:point[1]-q[1]};}
  }
  return best;
}
function _mdlCross(a,b,line){
  let lo=a.slice(),hi=b.slice(),la=_mdlNearest(lo,line),lb=_mdlNearest(hi,line);
  if(!la||!lb)return null;if(la.signed>0){const p=lo;lo=hi;hi=p;const n=la;la=lb;lb=n;}
  for(let i=0;i<28;i++){const mid=[(lo[0]+hi[0])/2,(lo[1]+hi[1])/2],m=_mdlNearest(mid,line);if(m.signed<=0){lo=mid;la=m;}else{hi=mid;lb=m;}}
  const hit=_mdlNearest([(lo[0]+hi[0])/2,(lo[1]+hi[1])/2],line);return hit&&{point:hit.point,index:hit.index,t:hit.t};
}
function _mdlPath(a,b,line){
  if(!a||!b)return [];let out=[a.point],forward=a.index+a.t<=b.index+b.t;
  if(forward){for(let i=a.index+1;i<=b.index;i++)out.push(line[i]);}
  else{for(let i=a.index;i>b.index;i--)out.push(line[i]);}
  out.push(b.point);return out;
}
function _clipAdminRingToMdl(ring,line){
  if(!Array.isArray(ring)||ring.length<4||!Array.isArray(line)||line.length<2)return ring;
  const raw=ring.slice(0,-1),minX=Math.min.apply(null,raw.map(function(p){return p[0];}))-.03,maxX=Math.max.apply(null,raw.map(function(p){return p[0];}))+.03;
  const hits=[];for(let i=1;i<line.length;i++)if(Math.max(line[i-1][0],line[i][0])>=minX&&Math.min(line[i-1][0],line[i][0])<=maxX){hits.push(i-1,i);}if(!hits.length)return ring;
  const first=Math.max(0,hits[0]-2),last=Math.min(line.length-1,hits[hits.length-1]+2);
  const local=line.slice(first,last+1);if(local.length<2)return ring;
  const state=raw.map(function(p){return _mdlNearest(p,local);}),inside=state.map(function(x){return !!x&&x.signed<=0;});if(inside.every(Boolean))return ring;
  const start=inside.findIndex(Boolean);if(start<0)return ring;const out=[raw[start]],n=raw.length;let exitHit=null;
  for(let step=1;step<=n;step++){
    const pi=(start+step-1)%n,ci=(start+step)%n,prev=raw[pi],curr=raw[ci],prevIn=inside[pi],currIn=inside[ci];
    if(prevIn&&currIn){out.push(curr);continue;}
    if(prevIn&&!currIn){exitHit=_mdlCross(prev,curr,local);if(exitHit)out.push(exitHit.point);continue;}
    if(!prevIn&&currIn){const enterHit=_mdlCross(curr,prev,local);if(exitHit&&enterHit){const path=_mdlPath(exitHit,enterHit,local);out.push.apply(out,path.slice(1));}else if(enterHit)out.push(enterHit.point);out.push(curr);exitHit=null;}
  }
  if(out.length<4)return ring;const a=out[0],z=out[out.length-1];if(a[0]!==z[0]||a[1]!==z[1])out.push(a.slice());return out;
}
function _adminDisplayGeometry(geometry){
  if(!geometry||!Array.isArray(geometry.coordinates))return geometry;
  if(geometry.type==='Polygon'){
    const outer=geometry.coordinates[0];return outer?{type:'Polygon',coordinates:[outer]}:geometry;
  }
  if(geometry.type!=='MultiPolygon')return geometry;
  const polygons=geometry.coordinates.filter(function(p){return Array.isArray(p)&&Array.isArray(p[0])&&p[0].length>=4;});
  if(!polygons.length)return geometry;
  const areas=polygons.map(function(p){return _adminRingArea(p[0]);}),total=areas.reduce(function(a,b){return a+b;},0),largest=Math.max.apply(null,areas),largestIndex=areas.indexOf(largest);
  // 본체가 압도적인 내륙형 경계는 VWorld의 작은 분리 조각을 숨긴다. 섬 지역처럼 면적이 분산된 경우에는 모든 외곽면을 유지한다.
  const kept=total>0&&largest/total>=.97?[polygons[largestIndex]]:polygons;
  return {type:'MultiPolygon',coordinates:kept.map(function(p){return [p[0]];})};
}
function _adminDisplayFeature(feature,name){
  let geometry=_adminDisplayGeometry(feature&&feature.geometry);const border=/(?:파주시|연천군|철원군|화천군|양구군|인제군|고성군)/.test(String(name||''));
  if(border&&MILITARY_DEMARCATION_LINE.length>1&&geometry){
    if(geometry.type==='Polygon'&&geometry.coordinates[0])geometry={type:'Polygon',coordinates:[_clipAdminRingToMdl(geometry.coordinates[0],MILITARY_DEMARCATION_LINE)]};
    else if(geometry.type==='MultiPolygon')geometry={type:'MultiPolygon',coordinates:geometry.coordinates.map(function(p){return [_clipAdminRingToMdl(p[0],MILITARY_DEMARCATION_LINE)];})};
  }
  return {type:'Feature',id:feature&&feature.id,properties:feature&&feature.properties||{},geometry:geometry};
}
function _cleanSearchText(s){ return (s||'').replace(/<[^>]*>/g,'').replace(/&nbsp;/g,' ').replace(/\s+/g,' ').trim(); }
function _regionText(s){
  s=_cleanSearchText(s);
  if(!s) return '';
  const parts=s.split(/\s+/).filter(Boolean);
  if(parts.length<=3) return s;
  return parts.slice(0,4).join(' ');
}
const _geoRegionCache={};
async function _enrichGeoRegions(rows){
  await Promise.all((rows||[]).map(async function(x){
    if(_cleanSearchText(x.region||x.addr||''))return;
    const key=(+x.lat).toFixed(5)+','+(+x.lng).toFixed(5);let addr=_geoRegionCache[key];
    if(addr===undefined){
      let r=null;try{r=await vworldReverse(x.lat,x.lng);}catch(e){}
      addr=_cleanSearchText(r&&((r.parcel||r.road))||'');
      if(!addr)try{addr=_cleanSearchText(await nominatimReverse(x.lat,x.lng));}catch(e){}
      _geoRegionCache[key]=addr||'';
    }
    x.addr=addr||x.addr||'';x.region=_regionText(addr)||_coordText(x.lat,x.lng);
  }));
  return rows;
}
function _coordText(lat,lng){ return '지도 위치 '+(+lat).toFixed(4)+', '+(+lng).toFixed(4); }
function _srHtml(x,i){
  const title=_cleanSearchText(x.label||x.title||x.disp||'검색 결과');
  let sub=_cleanSearchText(x.sub||x.region||x.addr||'');
  if(!sub && isFinite(x.lat)&&isFinite(x.lng) && x.kind!=='geo') sub=_coordText(x.lat,x.lng);
  if(sub && sub===title.replace(/^[^가-힣A-Za-z0-9]+/,'').trim()) sub='';
  return '<div class="sr-item"><a href="#" data-i="'+i+'"><span class="sr-title">'+pmEsc(title)+'</span>'
    +(sub?'<span class="sr-sub">'+pmEsc(sub)+'</span>':'')+'</a></div>';
}
async function nominatimReverse(lat,lng){
  try{
    const r=await fetch('https://nominatim.openstreetmap.org/reverse?format=json&accept-language=ko&zoom=18&lat='+lat+'&lon='+lng);
    const d=await r.json();
    if(d&&d.address){
      const a=d.address;
      const o=[a.province||a.state, a.city||a.county, a.town||a.village||a.suburb, a.neighbourhood, a.road].filter(Boolean);
      if(o.length) return o.join(' ');
    }
    return d&&d.display_name ? d.display_name.split(',').reverse().map(s=>s.trim()).join(' ') : '';
  }catch(e){ return ''; }
}
let _lastAddr=0;
let _landOwnershipLayer=null;
function clearLandOwnership(){
  if(_landOwnershipLayer){try{map.removeLayer(_landOwnershipLayer);}catch(e){}_landOwnershipLayer=null;}
}
function _landOwnerColor(category){return category==='private'?'#ef6c00':(category==='national'?'#1565c0':(category==='public'?'#00897b':'#757575'));}
async function checkLandOwnership(){
  const a=window._curAddr,btn=document.getElementById('landOwnBtn'),box=document.getElementById('landOwnResult');
  if(!a||!btn||!box)return;
  btn.disabled=true;btn.textContent='확인 중…';box.innerHTML='<small>선택 지점의 필지를 찾고 있습니다.</small>';clearLandOwnership();
  try{
    const parcel=await vworldJsonp('/req/data',{service:'data',version:'2.0',request:'getfeature',format:'json',size:'1',page:'1',geometry:'true',attribute:'true',crs:'EPSG:4326',data:'LP_PA_CBND_BUBUN',geomfilter:'POINT('+Number(a.lng)+' '+Number(a.lat)+')'},12000);
    const fc=parcel&&parcel.response&&parcel.response.result&&parcel.response.result.featureCollection;
    const feature=fc&&Array.isArray(fc.features)&&fc.features[0],pnu=String(feature&&feature.properties&&feature.properties.pnu||'');
    if(!feature||!/^\d{19}$/.test(pnu))throw new Error('not-found');
    const ledger=await vworldJsonp('/ned/data/ladfrlList',{format:'json',numOfRows:'10',pageNo:'1',pnu:pnu},12000);
    const lb=ledger&&ledger.ladfrlVOList,rows=lb&&lb.ladfrlVOList,row=Array.isArray(rows)?rows[0]:rows;
    if(!row)throw new Error('not-found');
    const code=String(row.posesnSeCode||'').padStart(2,'0'),ownerType=String(row.posesnSeCodeNm||'미분류');
    let category='unknown',label='확인 불가';
    if(code==='02'||ownerType==='국유지'){category='national';label='국유지';}
    else if(code==='04'||code==='05'||/시[,. ]*도유지|군유지|공유지/.test(ownerType)){category='public';label='지자체 소유';}
    else if(['00','01','03','06','07','08','09'].indexOf(code)>=0||/^(개인|법인|종중|종교단체|기타단체|외국인)/.test(ownerType)){category='private';label='사유지';}
    const rawArea=Number(row.lndpclAr||row.ndpclAr),d={ok:true,category:category,label:label,ownerType:ownerType.slice(0,40),landCategory:String(row.lndcgrCodeNm||'').slice(0,40),area:isFinite(rawArea)&&rawArea>=0?rawArea:null,updatedAt:String(row.lastUpdtDt||'').slice(0,20),geometry:feature.geometry,pnu:pnu};
    const cat=['private','national','public'].indexOf(d.category)>=0?d.category:'unknown';
    const area=d.area==null?'—':Number(d.area).toLocaleString('ko-KR')+'㎡';
    box.innerHTML='<div class="land-own-card"><div class="land-own-head"><b>토지 정보</b><span class="land-own-badge '+cat+'">'+pmEsc(d.label||'확인 불가')+'</span></div>'
      +'<div class="land-own-grid"><span>소유구분</span><b>'+pmEsc(d.ownerType||'미분류')+'</b><span>지목</span><b>'+pmEsc(d.landCategory||'—')+'</b><span>면적</span><b>'+area+'</b><span>기준일</span><b>'+pmEsc(d.updatedAt||'—')+'</b></div>'
      +'<a class="land-own-link" target="_blank" rel="noopener" href="https://www.eum.go.kr/web/ar/lu/luLandDet.jsp?isNoScr=script&mode=search&pnu='+encodeURIComponent(pnu)+'">토지이음 상세보기&nbsp;↗</a></div>';
    if(d.geometry){_landOwnershipLayer=L.geoJSON({type:'Feature',geometry:d.geometry,properties:{}},{interactive:false,style:{color:_landOwnerColor(cat),weight:3,fillColor:_landOwnerColor(cat),fillOpacity:.2,dashArray:cat==='private'?'7 5':null}}).addTo(map);}
    gaEvent('land_ownership_check',{result:cat});
  }catch(e){
    const code=String(e&&e.message||'');
    const msg=code==='expired-key'?'토지정보 제공기관의 인증키가 만료되어 조회할 수 없습니다.':(code==='auth-error'?'토지정보 제공기관 인증 오류로 조회할 수 없습니다.':(code==='not-configured'?'소유정보 연동 준비 중입니다.':(code==='not-found'?'이 위치의 필지 정보를 찾지 못했습니다.':(code==='rate-limit'?'잠시 후 다시 확인해 주세요.':'소유정보를 불러오지 못했습니다.'))));
    box.innerHTML='<div class="land-own-card"><span class="land-own-badge unknown">확인 불가</span><br><small>'+msg+'</small></div>';
  }finally{btn.disabled=false;btn.textContent='🏷 다시 조회';}
}
function copyAddress(){
  const a=window._curAddr; if(!a) return;
  const txt=[a.name||'', (a.lat&&a.lng)?(a.lat.toFixed(5)+', '+a.lng.toFixed(5)):''].filter(Boolean).join('\\n');
  if(navigator.clipboard&&navigator.clipboard.writeText){
    navigator.clipboard.writeText(txt).then(function(){ alert('주소를 복사했어요'); }).catch(function(){ prompt('주소 복사', txt); });
  } else prompt('주소 복사', txt);
}
function enableAddressPopupDrag(pop){
  const root=pop&&pop.getElement&&pop.getElement(),handle=root&&root.querySelector('.addr-drag-handle');if(!root||!handle)return;
  if(pop._addrDragAbort)pop._addrDragAbort.abort();const aborter=new AbortController(),signal=aborter.signal;pop._addrDragAbort=aborter;
  root.classList.add('addr-popup');
  let drag=null;
  function start(x,y,id){
    const rect=root.getBoundingClientRect(),style=getComputedStyle(root);
    drag={id:id,x:x,y:y,ml:parseFloat(style.marginLeft)||0,mb:parseFloat(style.marginBottom)||0,rect:rect};
  }
  function move(x,y){
    if(!drag)return;const pad=10,dx=Math.max(pad-drag.rect.left,Math.min(innerWidth-pad-drag.rect.right,x-drag.x));
    const dy=Math.max(pad-drag.rect.top,Math.min(innerHeight-pad-drag.rect.bottom,y-drag.y));
    root.style.marginLeft=(drag.ml+dx)+'px';root.style.marginBottom=(drag.mb-dy)+'px';
  }
  handle.addEventListener('mousedown',function(e){if(e.button!==0)return;e.preventDefault();e.stopPropagation();start(e.clientX,e.clientY,'mouse');},{signal:signal});
  document.addEventListener('mousemove',function(e){if(!drag||drag.id!=='mouse')return;e.preventDefault();move(e.clientX,e.clientY);},{signal:signal});
  document.addEventListener('mouseup',function(){if(drag&&drag.id==='mouse')drag=null;},{signal:signal});
  handle.addEventListener('touchstart',function(e){const t=e.changedTouches&&e.changedTouches[0];if(!t)return;e.preventDefault();e.stopPropagation();start(t.clientX,t.clientY,t.identifier);},{passive:false,signal:signal});
  document.addEventListener('touchmove',function(e){if(!drag||drag.id==='mouse')return;const ts=Array.from(e.changedTouches||[]),t=ts.find(function(x){return x.identifier===drag.id;});if(!t)return;e.preventDefault();move(t.clientX,t.clientY);},{passive:false,signal:signal});
  document.addEventListener('touchend',function(e){if(!drag||drag.id==='mouse')return;const ts=Array.from(e.changedTouches||[]);if(ts.some(function(x){return x.identifier===drag.id;}))drag=null;},{signal:signal});
  document.addEventListener('touchcancel',function(){if(drag&&drag.id!=='mouse')drag=null;},{signal:signal});
}
async function showAddress(lat,lng){
  const now=Date.now(); if(now-_lastAddr<800) return; _lastAddr=now;   // 중복 호출 방지
  const grip='<div class="addr-drag-handle" role="button" aria-label="주소 카드 이동"><span class="addr-drag-grip" aria-hidden="true"></span></div>';
  const pop=L.popup({offset:L.point(0,-52),keepInView:false,autoPanPadding:[18,18]}).setLatLng([lat,lng]).setContent(grip+'주소 조회 중…').openOn(map);enableAddressPopupDrag(pop);
  let r=await vworldReverse(lat,lng);
  let main='', sub='';
  if(r&&(r.parcel||r.road)){ main=r.parcel||r.road; if(r.road&&r.parcel) sub='도로명: '+r.road; }
  else { main=await nominatimReverse(lat,lng); }
  let h=grip+'<b>'+(main||'주소를 찾지 못함')+'</b>';
  if(sub) h+='<br><small>'+sub+'</small>';
  h+='<br><small>'+lat.toFixed(5)+', '+lng.toFixed(5)+'</small>'+extLinks(lat,lng,main||'위치');
  window._curAddr={lat:lat, lng:lng, name:main||''};
  h+='<div class="addr-actions"><button class="addplace-btn" onclick="copyAddress()">주소복사</button>';
  h+='<button id="landOwnBtn" class="addplace-btn landcheck" onclick="checkLandOwnership()">🏷 토지소유</button></div><div id="landOwnResult" class="land-own-result"></div>';
  h+='<div><button class="addplace-btn water-imagery-trigger" onclick="openWaterImagery()">수위·위성사진 비교</button></div>';
  if(isAdmin()) h+='<br><button class="addplace-btn" onclick="addPlace()">📌 장소 등록</button>';
  else if(getUser()&&getUser().uid) h+='<br><button class="addplace-btn sugg" onclick="suggestPlace()">💡 장소 제안</button>';
  pop.setContent(h);enableAddressPopupDrag(pop);
}
map.on('popupclose',function(e){clearLandOwnership();if(e.popup&&e.popup._addrDragAbort){e.popup._addrDragAbort.abort();e.popup._addrDragAbort=null;}});
let _waterImagerySelection=null;
function openWaterImagery(){
  const a=window._curAddr;if(!a||!window.CanoeWaterImagery)return;
  map.closePopup();
  window.CanoeWaterImagery.open(Object.assign({},a),{
    worker:WORKER_URL.replace(/\/+$/,''),
    current:function(lake){return _damGet(DAMS.find(function(d){return d.cd===lake.cd;})||{cd:lake.cd,nm:lake.dam});},
    day:async function(date,lake){if(!HRFCO_KEY||!/^\d{7}$/.test(lake.cd))return null;const ctl=new AbortController(),timer=setTimeout(function(){ctl.abort();},14000);try{const r=await fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/1D/'+lake.cd+'/'+date+'/'+date+'.json',{signal:ctl.signal});if(!r.ok)return null;const j=await r.json(),row=(j.content||[]).find(function(x){return x.ymdhm===date;});const raw=row&&row.swl;if(raw==null||String(raw).trim()==='')return null;const v=Number(raw);return isFinite(v)&&v>0?v:null;}finally{clearTimeout(timer);}},
    source:function(){return _satSrc;},zoom:function(){return map.getZoom();},
    setSource:function(src){if(_wbLayer)_closeWayback();if(typeof _selectSatelliteShortcut==='function')_selectSatelliteShortcut(src);else{setSatSource(src);if(map.hasLayer(baseOSM))map.removeLayer(baseOSM);if(!map.hasLayer(baseSat))map.addLayer(baseSat);if(_layerControl&&_layerControl._update)_layerControl._update();}if(src==='vworld'&&map.getZoom()<16)map.setView([a.lat,a.lng],16);},
    select:function(point){if(_waterImagerySelection)map.removeLayer(_waterImagerySelection);_waterImagerySelection=L.circleMarker([point.lat,point.lng],{radius:9,color:'#fff',weight:3,fillColor:'#087e72',fillOpacity:1,interactive:false}).addTo(map);},
    clearSelection:function(){if(_waterImagerySelection){map.removeLayer(_waterImagerySelection);_waterImagerySelection=null;}},
    back:function(point){_lastAddr=0;showAddress(point.lat,point.lng);}
  });
}
// ---- 어드민: 장소 등록 ----
// 일반 사용자: 장소 제안(런칭지/랜딩지/기타 + 코멘트) → 시트
function closeSg(){ document.getElementById('sgmodal').classList.remove('open'); }
function suggestPlace(){
  const a=window._curAddr; if(!a) return; const u=getUser(); if(!u||!u.uid) return;
  map.closePopup();
  let _sgPhoto=null;
  document.getElementById('sgBody').innerHTML=
    '<h3>새 장소 제안</h3>'
    +'<div class="sg-addr">📍 '+pmEsc(a.name||'선택한 위치')+'<br>찍은 지점: '+Number(a.lat).toFixed(6)+', '+Number(a.lng).toFixed(6)+'<br><small>관리자가 이 좌표를 기준으로 검토합니다.</small></div>'
    +'<div class="sg-label">장소 이름</div><input id="sgName" maxlength="80" placeholder="예: 강변 선착장" value="'+String(a.name||'').replace(/[&"<>]/g,function(c){return {'&':'&amp;','"':'&quot;','<':'&lt;','>':'&gt;'}[c];})+'">'
    +'<div class="sg-label">유형 선택</div>'
    +'<div class="seg" id="sgSeg"><button type="button" class="seg-b on" data-v="launch">🛶 런칭지</button><button type="button" class="seg-b" data-v="landing">🛶 랜딩지</button><button type="button" class="seg-b" data-v="landmark">🗺️ 지형지물</button></div>'
    +'<div id="sgTypeRow" hidden><div class="sg-label">지형지물 종류</div><select id="sgType"><option>보</option><option>징검다리</option><option>잠수교</option><option>용치</option><option>낮은바닥</option><option>여울</option><option>유명지</option><option>탐조지</option><option>강풍지대</option><option>식당/카페</option><option>주차장</option><option>화장실</option><option>캠핑사이트</option></select></div>'
    +'<textarea id="sgText" rows="3" maxlength="200" placeholder="현장 정보 (예: 진입로·주차 / 보·징검다리 주의사항)"></textarea>'
    +'<label class="sg-photo" id="sgPhotoBtn">📷 사진 첨부<input type="file" id="sgPhoto" accept="image/*"></label><div id="sgPhotoPrev"></div>'
    +'<button class="sg-submit" id="sgSave">검토 요청 보내기</button><div id="sgMsg"></div>';
  document.getElementById('sgmodal').classList.add('open');
  const seg=document.getElementById('sgSeg');
  seg.onclick=function(e){ const t=e.target.closest('.seg-b'); if(!t) return;
    Array.prototype.forEach.call(seg.children,function(c){c.classList.remove('on');}); t.classList.add('on'); document.getElementById('sgTypeRow').hidden=t.dataset.v!=='landmark'; };
  document.getElementById('sgPhoto').addEventListener('change',function(){ const f=this.files&&this.files[0];
    _sgPhoto=(f&&f.type.indexOf('image')===0)?f:null;
    const pv=document.getElementById('sgPhotoPrev'), bt=document.getElementById('sgPhotoBtn');
    if(_sgPhoto){ pv.innerHTML='<span class="pm-prev"><img src="'+URL.createObjectURL(_sgPhoto)+'"> 사진 1장</span>'; bt.classList.add('on'); }
    else { pv.innerHTML=''; bt.classList.remove('on'); } });
  document.getElementById('sgSave').onclick=async function(){
    const on=seg.querySelector('.seg-b.on'); const kind=on?on.getAttribute('data-v'):'launch';
    const name=(document.getElementById('sgName').value||'').trim();
    if(!name){document.getElementById('sgMsg').textContent='장소 이름을 입력해 주세요';return;}
    const type=kind==='landmark'?document.getElementById('sgType').value:'';
    const text=(document.getElementById('sgText').value||'').trim().slice(0,200);
    const msg=document.getElementById('sgMsg'); msg.textContent=_sgPhoto?'사진 올리는 중…':'보내는 중…';
    try{
      let imgU='';
      if(_sgPhoto){ const k=await uploadImg(_sgPhoto); imgU=imgUrl(k); }
      msg.textContent='보내는 중…';
      const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/suggest',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({id:u.uid,tok:u.tok||'',kind:kind,type:type,name:name,text:text,addr:a.name||'',lat:a.lat,lng:a.lng,img:imgU})});
      if(r.ok){ msg.textContent='✅ 검토 요청이 접수됐어요. 관리자 확인 전에는 지도에 표시되지 않습니다.'; gaEvent('place_suggest',{cat:kind,photo:imgU?1:0}); setTimeout(closeSg,1900); }
      else if(r.status===401){ msg.textContent='재로그인이 필요해요'; }
      else msg.textContent='전송 실패'; }
    catch(e){ msg.textContent=(typeof e==='string'?e:'오류'); } };
}
// 등록장소(레거시 KV /places)는 카테고리 레이어에 합쳐 표시 — 통합 오버라이드(placeover) 적용
let _kvPlaces=[];   // 등록·신규 장소(검색용)
function addPlaceMarker(pl){
  const id=pl.id||('L'+placeSlug(pl.lat,pl.lng)); const o=_placeOver[id]||{};
  if(o.del) return;
  const legacyCat=(pl.cat==='런칭랜딩')?'런칭/랜딩':(pl.cat||'런칭/랜딩');
  const nm=(o.name!=null?o.name:(pl.name||'')); const catv=o.cat?(o.cat==='spot'?'명소':(o.cat==='candidate'?'런칭/랜딩 후보지':'런칭/랜딩')):legacyCat;
  if(!_visiblePlaceCat(catv)) return;
  const k=(catv==='명소')?'spot':(catv==='런칭/랜딩 후보지'?'candidate':'canoe');
  const lat=(o.lat!=null?o.lat:pl.lat), lng=(o.lng!=null?o.lng:pl.lng);
  const rec={id:id,name:nm,memo:(o.memo!=null?o.memo:(pl.memo||'')),lat:lat,lng:lng,cat:catv};
  const m=makeMarker([lat,lng],k);
  _bindPlaceClick(m,function(){return rec;},function(){return rec.name||'장소';});
  m.addTo(k==='spot'?famousLayer:canoeLayer);
  _placeMarkerById[id]={m:m,cat:k,name:nm,rec:rec}; _kvPlaces.push(rec); }
function loadPlaces(){ reloadSecurePlaces(); }
function addPlace(){
  if(!isAdmin()) return; const a=window._curAddr; if(!a) return;
  const html='<div class="addform"><b>장소 등록</b>'
    +'<input id="apName" placeholder="장소 이름" value="'+(a.name||'').replace(/["<>]/g,'')+'">'
    +'<div class="sg-label">분류 선택</div><div class="seg" id="apSeg">'
    +'<button type="button" class="seg-b" data-v="명소">📍 <span>카누명소</span></button>'
    +'<button type="button" class="seg-b on" data-v="런칭랜딩">🛶 <span>런칭<br>랜딩</span></button>'
    +'<button type="button" class="seg-b" data-v="candidate">🟠 <span>런칭<br>랜딩 후보지</span></button></div>'
    +'<div class="sg-label">내용(메모)</div>'
    +'<textarea id="apMemo" rows="2" maxlength="500" placeholder="예: 진입로 좁음 / 주차 가능 / 현장 확인 필요"></textarea>'
    +'<button id="apSave">저장</button> <span id="apMsg"></span></div>';
  L.popup({minWidth:240}).setLatLng([a.lat,a.lng]).setContent(html).openOn(map);
  setTimeout(function(){ const sv=document.getElementById('apSave'); if(!sv) return;
    const seg=document.getElementById('apSeg'); if(seg) seg.onclick=function(e){ const t=e.target.closest('.seg-b'); if(!t) return; seg.querySelectorAll('.seg-b').forEach(function(x){x.classList.remove('on');}); t.classList.add('on'); };
    sv.onclick=async function(){
      const nm=(document.getElementById('apName').value||'').trim(); if(!nm){ document.getElementById('apMsg').textContent='이름 입력'; return; }
      const cc=seg?seg.querySelector('.seg-b.on'):null; const cat=cc?cc.getAttribute('data-v'):'런칭랜딩';
      const mo=(document.getElementById('apMemo').value||'').trim().slice(0,500);
      const msg=document.getElementById('apMsg'); msg.textContent='저장 중…';
      const pid='u'+Date.now(); const catv=(cat==='명소')?'spot':(cat==='candidate'?'candidate':'canoe');
      try{ const r=await fetch(fapi('/placeover'),{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({adminKey:adminKey(),id:pid,new:1,name:nm,memo:mo,cat:catv,lat:a.lat,lng:a.lng})});
        if(r.ok){ msg.textContent='완료!'; _placeOver[pid]={new:1,name:nm,cat:catv,lat:a.lat,lng:a.lng,memo:mo}; renderNewPlace(pid,_placeOver[pid]); gaEvent('place_add',{cat:cat}); setTimeout(function(){map.closePopup();},700); }
        else { msg.textContent=(r.status===403?'권한 없음':'실패'); }
      }catch(e){ msg.textContent='오류'; }
    };
  },0);
}
map.on('contextmenu', e=>showAddress(e.latlng.lat, e.latlng.lng));   // 데스크톱 우클릭

// ---- 모바일: 더블탭 → 우클릭과 동일하게 주소 표시 (롱프레스는 기본기능과 충돌) ----
if(isTouch){
  map.doubleClickZoom.disable();   // 더블탭 줌 끄고 주소 보기로 사용(줌은 좌하단 버튼)
  const el=map.getContainer(); let lastTap=0, lx=0, ly=0;
  el.addEventListener('touchend', function(e){
    if(e.target.closest&&e.target.closest('.leaflet-marker-icon,.leaflet-popup,.leaflet-control')){lastTap=0;return;}
    if(measureMode) return;
    if(e.changedTouches.length!==1) return;
    const t=e.changedTouches[0], now=Date.now();
    if(now-lastTap<320 && Math.abs(t.clientX-lx)<24 && Math.abs(t.clientY-ly)<24){
      const r=el.getBoundingClientRect();
      const ll=map.containerPointToLatLng(L.point(t.clientX-r.left, t.clientY-r.top));
      showAddress(ll.lat, ll.lng);
      lastTap=0;
    } else { lastTap=now; lx=t.clientX; ly=t.clientY; }
  }, {passive:true});
}

// 안내 토스트 (잠깐 표시 후 사라짐)
(function(){
  const h=document.getElementById('hint');
  h.textContent = isTouch ? '지도를 더블탭하면 장소 기본정보를 볼 수 있어요' : '지도를 우클릭하면 장소 기본정보를 볼 수 있어요';
  setTimeout(function(){ h.style.opacity='0'; }, 4500);
})();

// ---- 상수원보호구역 면 (외부 .geojson, 줌인 시 지연 로드) ----
// 같은 Canvas 안에서 배경 경로를 아래로 내려 빈 영역의 클릭도 함께 판정한다.
function _restoreBackgroundPathOrder(){
  [wlzLayer,protectLayer,_roadData,_riverStream,_riverMain].forEach(function(layer){
    if(layer&&map.hasLayer(layer))layer.bringToBack();
  });
}
function _lazyLoadProtect(){
  if(protectLayer) return Promise.resolve(protectLayer);
  if(_protectLoading) return _protectLoading;
  _protectLoading = fetch('./protect_polygons.geojson?v='+DATAVER.protect)
    .then(function(r){ if(!r.ok) throw new Error('http '+r.status); return r.json(); })
    .then(function(fc){
      const overrides=fc.displayOverrides||[];
      const replacedRegions=new Set(overrides.map(function(f){return f.properties.s;}));
      const display={type:'FeatureCollection',features:(fc.features||[]).filter(function(f){
        return !replacedRegions.has((f.properties||{}).s);
      }).concat(overrides)};
      protectLayer = L.geoJSON(display, {
        style:function(f){return {color:'#c62828', weight:1, fillColor:'#e53935', fillOpacity:0.25,
          fillRule:(f.properties||{}).displayMerged?'evenodd':'nonzero'};},
        onEachFeature:function(f,l){ if(f.properties&&f.properties.s) l.bindPopup('<b>상수원보호구역</b><br>'+f.properties.s); }
      });
      protectLayer.on('add',_restoreBackgroundPathOrder);
      return protectLayer;
    })
    .catch(function(e){ _protectLoading=null; throw e; });
  return _protectLoading;
}

// ---- 수상레저 금지구역(해수면+내수면, 외부 .geojson, 줌인 시 지연 로드) ----
// 금지대상에 따라: 카누(무동력) 포함 금지 = 주황 / 동력만 = 회청 / 대상 미기재 = 황갈 점선
function wlzCanoeStatus(t){
  t=(t||'').trim();
  if(!t || t.indexOf('미기재')>=0 || t.indexOf('확인 필요')>=0) return 0;
  if(t.indexOf('모든 수상')>=0 || t.indexOf('모든 기구')>=0 || t.indexOf('무동력')>=0) return 1;
  if(t.indexOf('동력')>=0) return -1;
  return 0;
}
function wlzCraftStatus(p){
  if(p.craft) return p.craft.unpowered==='prohibited'?1:p.craft.unpowered==='not-targeted'?-1:0;
  return wlzCanoeStatus(p.target);
}
function wlzPeriodStatus(p,day){
  const s=p.schedule;
  if(!s) return '';
  day=day||new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul'}).format(new Date());
  if(s.kind==='all-year') return '연중';
  if(s.kind==='dated') return day<s.start?'지정기간 전':day>s.end?'기재 기간 종료 · 변경 고시 확인 필요':'현재 지정기간';
  if(s.kind==='annual'){
    const md=day.slice(5), inside=s.start<=s.end?(md>=s.start&&md<=s.end):(md>=s.start||md<=s.end);
    return inside?'현재 금지기간':'계절 금지기간 외';
  }
  return '기간 확인 필요';
}
function wlzBansCanoe(t){ return wlzCanoeStatus(t)===1; }
function _lazyLoadWlz(){
  if(wlzLayer) return Promise.resolve(wlzLayer);
  if(_wlzLoading) return _wlzLoading;
  _wlzLoading = fetch('./wlz.geojson?v='+DATAVER.wlz)
    .then(function(r){ if(!r.ok) throw new Error('http '+r.status); return r.json(); })
    .then(function(fc){
      wlzLayer = L.geoJSON(fc, {
        style:function(f){ const status=wlzCraftStatus(f.properties||{});
          return status===1? {color:'#e65100', weight:1.2, fillColor:'#ff9800', fillOpacity:0.35}
               : status===-1? {color:'#546e7a', weight:1.2, dashArray:'4 3', fillColor:'#90a4ae', fillOpacity:0.22}
                            : {color:'#8d6e00', weight:1.2, dashArray:'6 3', fillColor:'#ffd54f', fillOpacity:0.28}; },
        onEachFeature:function(f,l){ const p=f.properties||{};
          const status=wlzCraftStatus(p);
          const canoe=status===1?' <span style="color:#e65100;font-weight:700">(카누 포함)</span>'
            :(status===-1?' <span style="color:#546e7a">(이 지정은 동력 대상)</span>'
                         :' <span style="color:#8d6e00;font-weight:700">(카누 적용 여부 확인 필요)</span>');
          l.bindPopup('<b>⛔ 수상레저 금지구역</b><br><b>'+pmEsc(p.name||'')+'</b>'
            +'<br>금지대상: '+pmEsc(p.target||'공식 현황표 미기재')+canoe
            +(p.craft?'<br>동력: '+(p.craft.powered==='prohibited'?'금지':'확인 필요')+' · 무동력: '+(p.craft.unpowered==='prohibited'?'금지':p.craft.unpowered==='not-targeted'?'이 지정의 대상 아님':'확인 필요'):'')
            +(p.period?'<br>기간: '+pmEsc(p.period):'')
            +(p.schedule?' · '+pmEsc(wlzPeriodStatus(p)):'')
            +(p.legalExtent?'<br>고시 범위: '+pmEsc(p.legalExtent):'')
            +(p.sourceConflict?'<br><small>'+pmEsc(p.sourceConflict)+'</small>':'')
            +(p.noticeUrl?'<br><a href="'+pmEsc(p.noticeUrl)+'" target="_blank" rel="noopener">'+pmEsc(p.noticeNumber||'고시 원문')+'</a>':'')
            +(p.note?'<br><small>'+pmEsc(p.note)+'</small>':'')
            +(p.office?'<br><small>'+pmEsc(p.office)+'</small>':'')); }
      });
      wlzLayer.on('add',_restoreBackgroundPathOrder);
      return wlzLayer;
    })
    .catch(function(e){ _wlzLoading=null; throw e; });
  return _wlzLoading;
}

// ---- 물놀이 관리지역(행안부 생활안전지도 + 지자체 안전요원 배치 보강) ----
function _wpStaffHtml(s,p){
  if(!s){
    const noted=String((p&&p.safetyAction)||'').indexOf('안전관리요원')>=0;
    return '<div style="margin-top:7px;padding-top:6px;border-top:1px solid #e5e9ec"><b>안전관리요원</b><br>'
      +(noted?'<span style="font-weight:700;color:#e65100">배치 대상 기록 있음</span><br><span style="color:#778">'+pmEsc(String((p&&p.sourceYear)||2025))+'년 행안부 자료 · 현재 배치 기간·시간 미확인</span>'
              :'<span style="color:#778">배치 여부·기간 미확인</span>')+'</div>';
  }
  const now=new Date(), start=s.startDate?new Date(s.startDate+'T00:00:00'):null, end=s.endDate?new Date(s.endDate+'T23:59:59'):null;
  const dated=!!(start||end), active=dated&&(!start||now>=start)&&(!end||now<=end), regional=s.confidence==='jurisdiction-program';
  const status=regional?(dated?(active?'시군 운영기간 중':'시군 운영기간 외'):'시군 운영 확인'):(dated?(active?'현재 배치기간':'배치기간 외'):'현장 배치 확인');
  return '<div style="margin-top:7px;padding-top:6px;border-top:1px solid #e5e9ec"><b>안전관리요원</b> '
    +'<span style="font-weight:700;color:'+(active?'#e65100':'#607d8b')+'">'+status+'</span>'
    +(s.startDate&&s.endDate?'<br>기간: '+pmEsc(s.startDate)+'~'+pmEsc(s.endDate):'')
    +(s.hours?'<br>시간: '+pmEsc(s.hours):'')+(s.deploymentType?'<br>방식: '+pmEsc(s.deploymentType):'')
    +(s.staffCount?'<br>인원: '+pmEsc(String(s.staffCount))+'명':'')
    +(s.observedAt?'<br>현장 확인: '+pmEsc(s.observedAt):'')
    +(regional?'<br><span style="color:#8d5200;font-weight:700">이 지점의 실제 배치 여부는 현장에서 확인 필요</span>':'')
    +'<br><small style="color:#778">'+pmEsc(s.confidenceLabel||'공식 장소별 배치표 확인')
    +(s.sourceUrl?' · <a href="'+pmEsc(s.sourceUrl)+'" target="_blank" rel="noopener">출처</a>':'')+'</small></div>';
}
function _wpPopup(p){
  const risk=p.management==='위험지역', eq=p.equipment||{};
  let h='<b>'+(risk?'⚠️':'🛟')+' '+pmEsc(p.name||p.detail||'물놀이 관리지역')+'</b>'
    +'<br><b style="color:'+(risk?'#c62828':'#1565c0')+'">'+pmEsc(p.management||'관리유형 미확인')+'</b>'
    +(p.placeType?' · '+pmEsc(p.placeType):'')+(p.address?'<br>'+pmEsc(p.address):'')
    +(p.depthAvg?'<br>평균 수심 '+pmEsc(p.depthAvg)+'m':'')+(p.depthMax?' · 깊은 곳 '+pmEsc(p.depthMax)+'m':'')
    +(p.sectionM?'<br>관리구간 '+pmEsc(p.sectionM)+'m':'')+(p.riskSectionM?' · 위험구간 '+pmEsc(p.riskSectionM)+'m':'')
    +(p.safetyAction?'<br><b>안전조치:</b> '+pmEsc(p.safetyAction):'')
    +_wpStaffHtml(p.staff,p)
    +'<div style="margin-top:7px;color:#778;font-size:11px">행정안전부 생활안전지도 · '+pmEsc(String(p.sourceYear||2025))+'년 자료<br>배치기간 외라도 위험·행위제한이 해제되는 것은 아닙니다.</div>';
  return h;
}
function _lazyLoadWaterplay(){
  if(waterplayLayer) return Promise.resolve(waterplayLayer);
  if(_waterplayLoading) return _waterplayLoading;
  _waterplayLoading=fetch('./waterplay.geojson?v='+DATAVER.waterplay).then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json();}).then(function(fc){
    waterplayLayer=L.geoJSON(fc,{pointToLayer:function(f,ll){const risk=(f.properties||{}).management==='위험지역',size=risk?20:18;return L.marker(ll,{icon:L.divIcon({className:'wp-div',html:'<span class="wp-ring'+(risk?' risk':'')+'"></span>',iconSize:[size,size],iconAnchor:[size/2,size/2]}),pane:'markerPane'});},onEachFeature:function(f,l){l.bindPopup(_wpPopup(f.properties||{}),{minWidth:230,maxWidth:310});}});
    return waterplayLayer;
  }).catch(function(e){_waterplayLoading=null;throw e;});
  return _waterplayLoading;
}

// ---- 카누잉코스 (물길 따라, 에메랄드 단일색 + 외곽선) ----
// 방향 꺾쇠는 모든 코스선·수계 오버레이보다 위, 장소 마커보다 아래에 고정한다.
const _courseDirectionPane=map.createPane('courseDirectionPane');
_courseDirectionPane.style.zIndex='520';
_courseDirectionPane.style.pointerEvents='none';
// 운영 시리즈별 기본 선 색상
const COURSE_COLORS={'엑스페디션':'#7c4dff','번버리Pick':'#e65100','초심자코스':'#d500f9','기타':'#00897b'};
const COURSE_PALETTE=[
  ['#b71c1c','진빨강'],['#d32f2f','빨강'],['#e64a19','다홍'],['#e65100','번버리Pick 주황'],['#ef6c00','주황'],
  ['#ff8f00','황금'],['#f9a825','노랑'],['#827717','올리브'],['#558b2f','연두'],
  ['#2e7d32','초록'],['#00695c','진청록'],['#00897b','청록'],['#00838f','청록파랑'],
  ['#0277bd','파랑'],['#1565c0','코발트'],['#3949ab','남색'],['#283593','인디고'],
  ['#512da8','진보라'],['#7c4dff','보라'],['#8e24aa','자주'],['#d500f9','분홍'],
  ['#c2185b','진분홍'],['#6d4c41','갈색'],['#546e7a','회색'],['#263238','검정']
];
const KNOWN_CATS=['엑스페디션','번버리Pick','초심자코스'];
const SOYANG_TRAVERSE_DISPLAY_NAME='소양호 종주 - 춘천 소양강댐 선착장 ~ 인제 관대리';
function subcatColor(sc){ return COURSE_COLORS[sc]||COURSE_COLORS['기타']; }
function validCourseColor(v){ return /^#[0-9a-f]{6}$/i.test(String(v||''))?String(v).toLowerCase():''; }
function canonicalCourseName(name){return String(name||'').replace(/^(?:마이카누\s+)?엑스페디션(?=\s*#|\s|$)/,'마이카누 엑스페디션').replace(/^마이카누 엑스페디션\s*#\s*12(?=\D|$)/,'마이카누 엑스페디션 #12').replace(/^번버리(?: 픽|Pick)(?=\s|$)/,'번버리Pick');}
function courseSubcat(name){ name=canonicalCourseName(name).replace(/^마이카누\s+(?=엑스페디션)/,''); if(name===SOYANG_TRAVERSE_DISPLAY_NAME||/^번버리Pick(?:\s|$)/.test(name))return '번버리Pick'; for(var i=0;i<KNOWN_CATS.length;i++){ if(KNOWN_CATS[i]!=='번버리Pick'&&name.indexOf(KNOWN_CATS[i])===0) return KNOWN_CATS[i]; } return '기타'; }
const COURSE_WATER={flat:{icon:'≋',label:'평수'},flowing:{icon:'〰',label:'유수'},rapid:{icon:'≈',label:'급류'}};
const COURSE_TRAVEL={roundtrip:{icon:'↔',label:'왕복'},downriver:{icon:'↘',label:'다운리버'},traverse:{icon:'↗',label:'종주·횡단'}};
function courseWaterInfo(course){const key=String(course&&course.waterType||'');return Object.prototype.hasOwnProperty.call(COURSE_WATER,key)?COURSE_WATER[key]:null;}
function courseTravelInfo(course){const key=String(course&&course.travelMode||'');return Object.prototype.hasOwnProperty.call(COURSE_TRAVEL,key)?COURSE_TRAVEL[key]:null;}
function courseWaterIcon(course){const water=courseWaterInfo(course);return water?'<span class="course-character-icon" data-water="'+course.waterType+'" aria-label="'+water.label+'">'+water.icon+'</span>':'';}
function courseCharacterText(course){const water=courseWaterInfo(course),travel=courseTravelInfo(course);return [water&&water.label,travel&&travel.icon+' '+travel.label].filter(Boolean).join(' · ');}
function courseHoverHtml(course){const character=courseCharacterText(course);return courseWaterIcon(course)+'<b>'+pmEsc(course.name||'코스')+'</b>'+(course.km?' '+pmEsc(String(course.km))+'km':'')+(character?'<span class="course-hover-meta">'+pmEsc(character)+'</span>':'');}
function _hashStr(s){ s=String(s||''); let h=2166136261; for(let i=0;i<s.length;i++){ h^=s.charCodeAt(i); h=Math.imul(h,16777619); } return (h>>>0); }
function courseLineColor(sc, seed){
  const base = sc==='엑스페디션'?265 : sc==='번버리Pick'?25 : sc==='초심자코스'?300 : 170;
  const h = (base + ((_hashStr(seed)%7)-3)*9 + 360) % 360;
  const s = 72 + (_hashStr(seed+'s') % 9);
  const l = 42 + (_hashStr(seed+'l') % 10);
  return 'hsl('+h+' '+s+'% '+l+'%)';
}
function _courseBearing(a,b){
  const d=Math.PI/180, p1=a[0]*d, p2=b[0]*d, dl=(b[1]-a[1])*d;
  return (Math.atan2(Math.sin(dl)*Math.cos(p2),Math.cos(p1)*Math.sin(p2)-Math.sin(p1)*Math.cos(p2)*Math.cos(dl))/d+360)%360;
}
const COURSE_DIRECTION_SPACING_M=3000;
const COURSE_DIRECTION_END_GAP_M=150;
function courseDirectionLayer(coords){
  const out=L.layerGroup();
  if(!coords||coords.length<2)return out;
  const seg=[], dist=[];let total=0;
  for(let i=1;i<coords.length;i++){const d=map.distance(coords[i-1],coords[i]);if(!isFinite(d)||d<=0)continue;seg.push([coords[i-1],coords[i],d]);total+=d;dist.push(total);}
  if(!seg.length||total<=0)return out;
  // 출발점부터 3·6·9 km…에 표시한다. 도착 마커 바로 아래에는 놓지 않는다.
  let i=0;
  for(let target=COURSE_DIRECTION_SPACING_M;target<total-COURSE_DIRECTION_END_GAP_M;target+=COURSE_DIRECTION_SPACING_M){
    while(i<dist.length-1&&dist[i]<target)i++;
    const prev=i?dist[i-1]:0, s=seg[i], f=Math.max(0,Math.min(1,(target-prev)/s[2]));
    const ll=[s[0][0]+(s[1][0]-s[0][0])*f,s[0][1]+(s[1][1]-s[0][1])*f], angle=_courseBearing(s[0],s[1]);
    const svg='<span class="course-dir-arrow" style="transform:rotate('+angle.toFixed(1)+'deg)"><svg viewBox="0 0 18 18" aria-hidden="true"><path d="M2 15L9 4 16 15" fill="none" stroke="#32134f" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" opacity=".88"/><path d="M2 15L9 4 16 15" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg></span>';
    L.marker(ll,{pane:'courseDirectionPane',interactive:false,keyboard:false,icon:L.divIcon({className:'course-dir-icon',html:svg,iconSize:[18,18],iconAnchor:[9,9]})}).addTo(out);
  }
  return out;
}
const COURSE_DIRECTION_MIN_ZOOM=11;
function _syncCourseDirectionVisibility(){map.getContainer().classList.toggle('course-directions-hidden',map.getZoom()<COURSE_DIRECTION_MIN_ZOOM);}
map.on('zoomend',_syncCourseDirectionVisibility);_syncCourseDirectionVisibility();
const courseLayers={};    // 서브카테고리 -> layerGroup(전체 코스 그룹에 포함)
const _staticCidLayers={};   // 정적 코스 cid -> [{grp,l}] (삭제/숨김용)
const _staticExpeditionCids=new Set();   // 모든 회원에게 기본 표시할 운영 엑스페디션
const _hiddenStaticCids=new Set();
const allCoursesGroup=L.layerGroup().addTo(map);   // 코스 전체 토글(단일 레이어 항목)
let _courseHiddenIds=new Set();
function _receiveServerCourseHidden(ids){_courseHiddenIds=new Set(Array.isArray(ids)?ids.map(String):[]);setTimeout(_applyCourseFocus,0);}
function _setOwnCourseVisible(id,visible){
  const u=getUser(),key=String(id),previous=new Set(_courseHiddenIds);if(!u||!u.uid)return;
  if(visible)_courseHiddenIds.delete(key);else _courseHiddenIds.add(key);
  if(!visible&&_pcDockSelected==='k'+key)_pcDockSelected='';
  _applyCourseFocus();_pcDockScheduleRender();
  fetch(WORKER_URL.replace(/\/+$/,'')+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'course-visibility',id:u.uid,tok:u.tok||'',courseHiddenIds:Array.from(_courseHiddenIds)})}).then(function(r){if(!r.ok)throw new Error('save');return r.json();}).then(function(d){if(d&&d.profile)_appProfile=d.profile;}).catch(function(){_courseHiddenIds=previous;_applyCourseFocus();_pcDockScheduleRender();alert('코스 표시 설정을 저장하지 못했습니다. 다시 시도해 주세요.');});
}
// 실제로 함께 표시 중인 코스의 공통 물길만 두 색 이상이 번갈아 보이도록 덮는다.
const _courseStripePane=map.createPane('courseStripePane');_courseStripePane.style.zIndex='450';_courseStripePane.style.pointerEvents='none';
const _courseStripeRenderer=L.svg({pane:'courseStripePane',padding:.4});
const _courseStripeGroup=L.layerGroup().addTo(map);
let _courseStripeTimer=0;
function _courseStripeSamples(route,step){
  const coords=route.coords||[],segs=[];let total=0;
  for(let i=1;i<coords.length;i++){
    const a=coords[i-1],b=coords[i];if(!a||!b)continue;
    const p=L.CRS.EPSG3857.project(L.latLng(a)),q=L.CRS.EPSG3857.project(L.latLng(b));
    const dx=q.x-p.x,dy=q.y-p.y,len=Math.hypot(dx,dy);if(!isFinite(len)||len<.01)continue;
    segs.push({a,b,p,dx,dy,len,start:total,end:total+len,ux:dx/len,uy:dy/len});total+=len;
  }
  if(!segs.length)return [];
  const out=[];let j=0;
  for(let d=0;d<=total+step*.25;d+=step){
    const at=Math.min(d,total);while(j<segs.length-1&&segs[j].end<at)j++;
    const s=segs[j],f=Math.max(0,Math.min(1,(at-s.start)/s.len));
    out.push({ll:[s.a[0]+(s.b[0]-s.a[0])*f,s.a[1]+(s.b[1]-s.a[1])*f],x:s.p.x+s.dx*f,y:s.p.y+s.dy*f,ux:s.ux,uy:s.uy,d:at});
    if(at===total)break;
  }
  if(out[out.length-1].d<total-step*.25){const s=segs[segs.length-1];out.push({ll:s.b,x:s.p.x+s.dx,y:s.p.y+s.dy,ux:s.ux,uy:s.uy,d:total});}
  return out;
}
function _courseOverlapRuns(routes){
  const step=24,cell=36,tolerance=20,minLength=72,buckets=new Map();
  const sampled=routes.map(function(route,i){return {route,i,points:_courseStripeSamples(route,step)};});
  sampled.forEach(function(r){r.points.forEach(function(p){const key=Math.floor(p.x/cell)+','+Math.floor(p.y/cell);if(!buckets.has(key))buckets.set(key,[]);buckets.get(key).push({i:r.i,p});});});
  const runs=[];
  sampled.forEach(function(r){
    const marks=r.points.map(function(p){const near=new Set([r.i]),cx=Math.floor(p.x/cell),cy=Math.floor(p.y/cell);
      for(let x=cx-1;x<=cx+1;x++)for(let y=cy-1;y<=cy+1;y++)(buckets.get(x+','+y)||[]).forEach(function(other){
        if(other.i===r.i||near.has(other.i))return;
        const q=other.p;if(Math.hypot(p.x-q.x,p.y-q.y)<=tolerance&&Math.abs(p.ux*q.ux+p.uy*q.uy)>=.82)near.add(other.i);
      });
      const ids=Array.from(near).sort(function(a,b){return a-b;});return ids.length>1&&ids[0]===r.i?{key:ids.join(','),ids}:null;
    });
    // 한 표본의 GPS/스무딩 차이로 생긴 작은 틈은 잇되, 교차만 하는 지점은 최소 길이에서 제외한다.
    for(let i=1;i<marks.length-1;i++)if(!marks[i]&&marks[i-1]&&marks[i+1]&&marks[i-1].key===marks[i+1].key)marks[i]=marks[i-1];
    for(let start=0;start<marks.length;){if(!marks[start]){start++;continue;}let end=start;while(end+1<marks.length&&marks[end+1]&&marks[end+1].key===marks[start].key)end++;
      if(r.points[end].d-r.points[start].d>=minLength)runs.push({coords:r.points.slice(start,end+1).map(function(p){return p.ll;}),colors:marks[start].ids.map(function(i){return routes[i].color;}),ids:marks[start].ids.map(function(i){return routes[i].id;})});
      start=end+1;
    }
  });
  return runs;
}
function _visibleCourseStripeRoutes(){
  if(!map.hasLayer(allCoursesGroup))return [];
  const routes=[];
  COURSES.features.forEach(function(f){const p=f.properties||{},id=String(p.cid||'');if(!id||_hiddenStaticCids.has(id))return;
    const layers=_staticCidLayers[id]||[];
    if(!layers.some(function(e){return e.l.options&&e.l.options.weight===5&&e.grp.hasLayer(e.l);}))return;
    const coords=(f.geometry&&f.geometry.coordinates||[]).map(function(c){return [c[1],c[0]];});
    if(coords.length>1)routes.push({id:'c'+id,name:p.name||'코스',km:Number(p.km)||0,coords,color:validCourseColor(p.color)||courseLineColor(courseSubcat(p.name),id)});
  });
  Object.keys(_kvCourseLayers).forEach(function(id){const e=_kvCourseLayers[id],c=_kvCourses[id];if(!e||!c||!e.grp.hasLayer(e.ls[1])||!Array.isArray(c.coords))return;
    routes.push({id:'k'+id,name:c.name||'코스',km:Number(c.km)||0,coords:c.coords,color:validCourseColor(c.color)||courseLineColor(courseSubcat(c.name),id)});
  });
  return routes;
}
function _courseClickDistancePx(coords,point){
  let best=Infinity;
  for(let i=1;i<coords.length;i++){
    const a=map.latLngToContainerPoint(coords[i-1]),b=map.latLngToContainerPoint(coords[i]);
    if(point.x<Math.min(a.x,b.x)-12||point.x>Math.max(a.x,b.x)+12||point.y<Math.min(a.y,b.y)-12||point.y>Math.max(a.y,b.y)+12)continue;
    const dx=b.x-a.x,dy=b.y-a.y,len2=dx*dx+dy*dy;
    const t=len2?Math.max(0,Math.min(1,((point.x-a.x)*dx+(point.y-a.y)*dy)/len2)):0;
    best=Math.min(best,Math.hypot(point.x-a.x-t*dx,point.y-a.y-t*dy));
  }
  return best;
}
function _courseClickChoices(latlng,clickedId){
  const point=map.latLngToContainerPoint(latlng),found=new Map();
  _visibleCourseStripeRoutes().forEach(function(route){
    const distance=_courseClickDistancePx(route.coords,point);
    if(distance<=11&&!found.has(route.id))found.set(route.id,{...route,distance});
  });
  return [...found.values()].sort(function(a,b){
    if(a.id===clickedId)return -1;if(b.id===clickedId)return 1;return a.distance-b.distance;
  });
}
function _courseLineClicked(e,kind,id){
  if(e.originalEvent)L.DomEvent.stopPropagation(e.originalEvent);
  const clickedId=kind+id,choices=e.latlng?_courseClickChoices(e.latlng,clickedId):[];
  if(choices.length<2){courseCmt(kind,id,true);return;}
  const box=L.DomUtil.create('div','course-picker'),heading=L.DomUtil.create('h3','',box),list=L.DomUtil.create('div','course-picker-list',box);
  heading.textContent='겹친 코스 '+choices.length+'개 · 선택해 주세요';
  choices.forEach(function(course){
    const button=L.DomUtil.create('button','course-picker-item',list);button.type='button';
    button.setAttribute('aria-label',course.name+' 상세보기');
    const swatch=L.DomUtil.create('span','course-picker-swatch',button);swatch.style.setProperty('--course-color',course.color);
    const label=L.DomUtil.create('span','course-picker-text',button),name=L.DomUtil.create('b','',label),meta=L.DomUtil.create('small','',label);
    name.textContent=course.name;meta.textContent=(course.km?course.km.toFixed(1)+' km · ':'')+'코스 상세보기';
    button.onclick=function(){map.closePopup();courseCmt(course.id.charAt(0),course.id.slice(1),true);};
  });
  L.DomEvent.disableClickPropagation(box);L.DomEvent.disableScrollPropagation(box);
  L.popup({maxWidth:320,minWidth:230,autoPan:true,className:'course-picker-popup'}).setLatLng(e.latlng).setContent(box).openOn(map);
}
function _refreshCourseStripes(){
  _courseStripeGroup.clearLayers();const routes=_visibleCourseStripeRoutes();if(routes.length<2)return;
  _courseOverlapRuns(routes).forEach(function(run){const count=run.colors.length,unit=13,pattern=unit+' '+(unit*(count-1));
    run.colors.forEach(function(color,i){L.polyline(run.coords,{renderer:_courseStripeRenderer,color,weight:5.5,opacity:1,dashArray:pattern,dashOffset:String(-unit*i),lineCap:'butt',lineJoin:'round',interactive:false}).addTo(_courseStripeGroup);});
  });
}
function _scheduleCourseStripes(){clearTimeout(_courseStripeTimer);_courseStripeTimer=setTimeout(_refreshCourseStripes,70);}
map.on('overlayadd overlayremove',function(e){if(e.layer===allCoursesGroup)_scheduleCourseStripes();});
const _favLayerIdx={};   // 즐겨찾기 필터용: target -> [{l,parent}]
const _ownedCourseTargets=new Set();
function _favReg(target,l,parent){ (_favLayerIdx[target]=_favLayerIdx[target]||[]).push({l:l,parent:parent}); }
let _favList=[], _favSet=new Set(), _favLoaded=false;
let _favOnly=false; try{ _favOnly=localStorage.getItem('mc_favonly')==='1'; }catch(e){}
let _courseLegendHtml='';
const _courseOver={};
let _courseStaticReady=false, _courseKvReady=false, _courseFavSyncBusy=false;
function _applyCourseOver(f){
  const p=f.properties||{}, cid=p.cid;
  if(cid!=null && _courseOver[String(cid)]){
    const o=_courseOver[String(cid)];
    if(o.name) p.name=o.name;
    if(o.km!=null && isFinite(parseFloat(o.km))) p.km=parseFloat(o.km);
    if(validCourseColor(o.color)) p.color=validCourseColor(o.color);
    if(o.waterType!=null) p.waterType=o.waterType;
    if(o.travelMode!=null) p.travelMode=o.travelMode;
    if(Array.isArray(o.segments)) p.segments=o.segments;
    if(Array.isArray(o.coords)&&o.coords.length>=2&&f.geometry) f.geometry.coordinates=o.coords.map(function(c){return [c[1],c[0]];});
    f.properties=p;
  }
  p.name=normalizeExpedition({id:cid,static:true,name:p.name},String(cid)).name;
  return f;
}
function _applyCourseFocus(){
  if(combinedRouteRefs().length){
    Object.values(_staticCidLayers).forEach(function(entries){entries.forEach(function(e){e.grp.removeLayer(e.l);});});
    Object.values(_kvCourseLayers).forEach(function(e){e.ls.forEach(function(line){e.grp.removeLayer(line);});});
    if(typeof _scheduleCourseStripes==='function')_scheduleCourseStripes();return;
  }
  const focusId=String(_courseFocusId||'').trim();
  const isFocused=!!focusId;
  const focusStatic = isFocused && focusId.charAt(0)!=='k' ? focusId : '';
  const focusKv = isFocused && focusId.charAt(0)==='k' ? focusId.slice(1) : '';
  const showStaticAll = !isFocused && isAdmin();
  const member=getUser(), showMemberExpeditions=!isFocused&&!!(member&&member.uid);
  Object.keys(_staticCidLayers).forEach(function(cid){
    const arr=_staticCidLayers[cid]; if(!arr) return;
    const target='course_c'+cid;
    const defaultVisible=showStaticAll || (showMemberExpeditions&&(_staticExpeditionCids.has(String(cid))||courseSubcat((_courseByCid[cid]||{}).name)==='번버리Pick'));
    const keep=!_hiddenStaticCids.has(String(cid)) && ((defaultVisible&&(!_favOnly||_favSet.has(target))) || (focusStatic&&String(cid)===focusStatic));
    arr.forEach(function(e){ if(keep) e.grp.addLayer(e.l); else e.grp.removeLayer(e.l); });
  });
  Object.keys(_kvCourseLayers).forEach(function(cid){
    const e=_kvCourseLayers[cid]; if(!e) return;
    const c=_kvCourses[cid]||{}, target='course_k'+cid;
    const defaultVisible=showStaticAll || (showMemberExpeditions&&String(c.owner||'')==='admin'&&['엑스페디션','번버리Pick'].includes(courseSubcat(c.name)));
    const keep=(defaultVisible&&(!_favOnly||_favSet.has(target)||_ownedCourseTargets.has(target))) || (focusKv&&String(cid)===focusKv);
    e.ls.forEach(function(l){ if(keep) e.grp.addLayer(l); else e.grp.removeLayer(l); });
  });
}
function _adminCourseFavTargets(){
  const out=[], seen={};
  COURSES.features.forEach(function(f){
    const p=f.properties||{};
    if(p.cid==null) return;
    const t='course_c'+p.cid, n=p.name||'코스';
    if(seen[t]) return; seen[t]=1; out.push({t:t,n:n,k:'c'});
  });
  Object.keys(_kvCourses).forEach(function(id){
    const c=_kvCourses[id]; if(!c) return;
    const t='course_k'+id, n=c.name||'코스';
    if(seen[t]) return; seen[t]=1; out.push({t:t,n:n,k:'c'});
  });
  return out;
}
function _maybeSyncAdminCourseFavs(){
  const u=getUser(); if(!u||!u.uid||!isAdmin()||!_favLoaded) return;
  if(!_courseStaticReady) return;
  if(!_courseKvReady && Object.keys(_kvCourses).length===0) return;
  if(_courseFavSyncBusy) return;
  const miss=_adminCourseFavTargets().filter(function(x){ return !_favSet.has(x.t); });
  if(!miss.length) return;
  _courseFavSyncBusy=true;
  Promise.all(miss.map(function(x){
    return fetch(fapi('/fav'),{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({id:u.uid,tok:u.tok||'',target:x.t,on:true,name:x.n,kind:x.k})})
      .then(function(r){ return r.ok; }).catch(function(){ return false; });
  })).then(function(){
    return loadFavs();
  }).finally(function(){ _courseFavSyncBusy=false; });
}
function _renderStaticCourses(){
  const groups={};   // 서브카테고리 -> features
  const focusId=String(_courseFocusId||'').trim();
  COURSES.features.forEach(function(f){ _applyCourseOver(f); const p=f.properties||{}; p.name=canonicalCourseName(p.name);
    if(focusId && String(p.cid)===focusId) _courseFocusFound=true;
    if(p.cid!=null) _courseByCid[String(p.cid)]={id:p.cid, static:true, name:p.name||'코스', km:p.km||0, color:validCourseColor(p.color), waterType:p.waterType||'', travelMode:p.travelMode||'', segments:p.segments||[], coords:(f.geometry&&f.geometry.coordinates||[]).map(function(c){return [c[1],c[0]];})};
    const sc=courseSubcat(p.name); if(sc==='엑스페디션'&&p.cid!=null)_staticExpeditionCids.add(String(p.cid)); (groups[sc]=groups[sc]||[]).push(f);
  });
  Object.keys(groups).forEach(function(sc){
    const fc={type:'FeatureCollection',features:groups[sc]};
    const reg=function(f,l,parent){ const cid=(f.properties||{}).cid; if(cid!=null) _favReg('course_c'+cid,l,parent); };
    const casing=L.geoJSON(fc,{style:{color:'#2a0a4a',weight:8,opacity:0.55},interactive:false,
      onEachFeature:function(f,l){ reg(f,l,null); }});
    const line=L.geoJSON(fc,{style:function(f){ const p=f.properties||{}; return {color:validCourseColor(p.color)||courseLineColor(sc, p.cid!=null?p.cid:p.name), weight:5, opacity:0.95}; },interactive:false,
      onEachFeature:function(f,l){ reg(f,l,null); }});
    const directions=L.layerGroup();
    fc.features.forEach(function(f){
      const p=f.properties||{}, raw=(f.geometry&&f.geometry.coordinates)||[], coords=raw.map(function(c){return [c[1],c[0]];});
      const dir=courseDirectionLayer(coords);directions.addLayer(dir);
      if(p.cid!=null){_favReg('course_c'+p.cid,dir,directions);(_staticCidLayers[p.cid]=_staticCidLayers[p.cid]||[]).push({grp:directions,l:dir});}
    });
    // 투명 넓은 탭 영역(어디를 탭/클릭해도 정보)
    const hit=L.geoJSON(fc,{style:function(f){ const p=f.properties||{}; return {color:validCourseColor(p.color)||courseLineColor(sc, p.cid!=null?p.cid:p.name), weight:22, opacity:0}; },
      onEachFeature:(f,l)=>{ const p=f.properties||{};
        if(p.cid!=null){ l.on('click',function(e){ _courseLineClicked(e,'c',p.cid); }); if(!isTouch) l.bindTooltip(courseHoverHtml(p),{sticky:true,direction:'auto',opacity:0.95,className:'course-hover-tooltip',pane:'courseTooltipPane'}); }
        else { l.bindPopup('<b>'+pmEsc(p.name||'카누잉코스')+'</b>'); }
        reg(f,l,null); }
    });
    // 등록 시 parent 지정(제거/복원용)
    Object.keys(_favLayerIdx).forEach(function(t){ _favLayerIdx[t].forEach(function(e){ if(!e.parent){ e.parent=(casing.hasLayer(e.l)?casing:(line.hasLayer(e.l)?line:hit)); } }); });
    // cid별 레이어 등록(정적 코스 삭제용)
    [casing,line,hit].forEach(function(grp){ grp.eachLayer(function(l){ const cid=((l.feature&&l.feature.properties)||{}).cid; if(cid!=null) (_staticCidLayers[cid]=_staticCidLayers[cid]||[]).push({grp:grp,l:l}); }); });
    courseLayers[sc]=L.layerGroup([casing,line,directions,hit]); allCoursesGroup.addLayer(courseLayers[sc]);
  });
  _courseStaticReady=true;
  _hiddenStaticCids.forEach(function(cid){ _hideStaticCourse(cid); });
  if(_favOnly) applyFavFilter();
  _applyCourseFocus();
  _maybeSyncAdminCourseFavs();
  _pcDockScheduleRender();
}
fetch(courseReadUrl('/course?over=1')).then(function(r){return r.json();}).then(function(o){ Object.assign(_courseOver,o||{}); _renderStaticCourses(); }).catch(function(){ _renderStaticCourses(); });

// ---- 장소 상세 모달 + 코멘트 ----
function placeSlug(lat,lng){ return lat.toFixed(5)+'_'+lng.toFixed(5); }
function pmEsc(s){ return (s||'').replace(/[<>&]/g,function(c){return {'<':'&lt;','>':'&gt;','&':'&amp;'}[c];}); }
function linkify(s){ return pmEsc(s||'').replace(/(https?:\/\/[^\s<]+)/g,function(u){
  var tail='',m=u.match(/[.,!?)\]]+$/); if(m){ tail=m[0]; u=u.slice(0,-tail.length); }
  return '<a href="'+u+'" target="_blank" rel="noopener" style="color:#1565c0;word-break:break-all">'+u+'</a>'+tail; }); }
// Place descriptions keep operator notes and verified destination links together.
const SPOT_LINKS=__SPOT_LINKS__;
function _placeDescriptionHtml(pl){
  function esc(value){return String(value||'').replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  const memo=String(pl.memo||'');
  const cleanName=function(v){return String(v||'').replace(/\s/g,'');};
  const entry=SPOT_LINKS.find(function(x){
    const sameName=cleanName(x.name)===cleanName(pl.name);
    const near=Math.abs(Number(pl.lat)-x.lat)<0.01&&Math.abs(Number(pl.lng)-x.lng)<0.01;
    return sameName&&(String(x.place_id)===String(pl.id)||near);
  });
  let text=esc(memo).replace(/https?:\/\/[^\s<]+/g,function(u){
    let tail='';const end=u.match(/[.,!?)\]]+$/);if(end){tail=end[0];u=u.slice(0,-tail.length);}
    return '<a href="'+u+'" target="_blank" rel="noopener noreferrer" style="color:#1565c0;overflow-wrap:anywhere">'+u+'</a>'+tail;
  });
  if(entry){
    const seen=new Set();
    const links=entry.links.filter(function(link){
      if(!/^https?:\/\//i.test(link.url)||seen.has(link.url)||memo.includes(link.url))return false;
      seen.add(link.url);return true;
    }).map(function(link){return '<a href="'+esc(link.url)+'" target="_blank" rel="noopener noreferrer" style="color:#1565c0;overflow-wrap:anywhere">'+esc(link.label)+'</a>';});
    if(links.length)text+=(text?'\n':'')+links.join(' · ');
  }
  return text?'<div class="pm-memo" style="white-space:pre-line;overflow-wrap:anywhere">'+text+'</div>':'';
}
let _placeOver={};   // 통합 장소 오버라이드(KV placeover): id -> {name,memo,cat,del,new,lat,lng}
function featPlace(f){ const p=f.properties||{},c=f.geometry.coordinates; const o=_placeOver[p.id]||{};
  const nm=(o.name!=null?o.name:p.name)||''; const mo=(o.memo!=null?o.memo:p.memo)||'';
  const raw=o.cat||p.cat; const cat=raw==='spot'?'명소':(raw==='candidate'?'런칭/랜딩 후보지':(raw==='canoe'?'런칭/랜딩':(isSpot(nm)?'명소':'런칭/랜딩')));
  return {name:nm,lat:c[1],lng:c[0],memo:mo,cat:cat,id:p.id,rv:!!p.rv}; }
function _visiblePlaceCat(cat){ return !(cat==='런칭/랜딩 후보지' && !isAdmin()); }
// ---- 현재 날씨(Open-Meteo, 키·CORS 불필요) — 장소/코스 좌표 기준 ----
const _wxCache={};
function _wxEmoji(c){ if(c===0) return '☀️'; if(c<=2) return '🌤️'; if(c===3) return '☁️'; if(c<=48) return '🌫️';
  if(c<=67) return '🌧️'; if(c<=77) return '❄️'; if(c<=82) return '🌦️'; if(c<=86) return '❄️'; return '⛈️'; }
function _wxText(c){ if(c===0) return '맑음'; if(c<=2) return '구름조금'; if(c===3) return '흐림'; if(c<=48) return '안개';
  if(c<=55) return '이슬비'; if(c<=57) return '어는비'; if(c<=65) return '비'; if(c<=67) return '어는비';
  if(c<=77) return '눈'; if(c<=82) return '소나기'; if(c<=86) return '소나기눈'; return '뇌우'; }
function _wxDir(d){ return ['북','북동','동','남동','남','남서','서','북서'][Math.round(((d%360)+360)%360/45)%8]; }
function _windCol(v){ return v>=8?'#c62828':(v>=5?'#e65100':'#667'); }
let _wxView='h'; try{ _wxView=localStorage.getItem('mc_wxview')||'h'; }catch(e){}
function _weatherKey(lat,lng){ return lat.toFixed(2)+','+lng.toFixed(2); }
function _weatherFromJson(j){
  const cu=j&&j.current; if(!cu) return null;
  const w={temp:cu.temperature_2m, wind:cu.wind_speed_10m, dir:cu.wind_direction_10m, rain:cu.precipitation||0, code:cu.weather_code, days:[], hours:[]};
  const dl=j.daily;
  if(dl&&dl.time){ const WD=['일','월','화','수','목','금','토'];
    for(var i=0;i<dl.time.length;i++){ const dt=new Date(dl.time[i]+'T00:00:00');
      w.days.push({label:i===0?'오늘':WD[dt.getDay()], we:(dt.getDay()===0||dt.getDay()===6),
        code:dl.weather_code[i], tmax:dl.temperature_2m_max[i],
        wmax:dl.wind_speed_10m_max[i], wdir:dl.wind_direction_10m_dominant[i]||0,
        rain:dl.precipitation_sum[i]||0, pp:dl.precipitation_probability_max[i]||0}); } }
  const hl=j.hourly;
  if(hl&&hl.time){ const WD2=['일','월','화','수','목','금','토']; let prevDay=null;
    var start=0; for(var k=0;k<hl.time.length;k++){ if(new Date(hl.time[k]).getTime()>=Date.now()-1800000){ start=k; break; } }
    for(var i2=start;i2<hl.time.length && w.hours.length<16;i2+=3){ const ht=new Date(hl.time[i2]);
      const dk=ht.getDate(), newDay=(prevDay!==null && dk!==prevDay); prevDay=dk;
      w.hours.push({label:ht.getHours()+'시', day:newDay?((ht.getMonth()+1)+'/'+dk+'('+WD2[ht.getDay()]+')'):'',
        code:hl.weather_code[i2], temp:hl.temperature_2m[i2],
        wind:hl.wind_speed_10m[i2], wdir:hl.wind_direction_10m[i2]||0,
        rain:hl.precipitation[i2]||0, pp:hl.precipitation_probability[i2]||0}); } }
  return w;
}
function fetchWeatherData(lat,lng){
  const key=_weatherKey(lat,lng), c=_wxCache[key];
  if(c && Date.now()-c.ts<600000) return Promise.resolve(c.w);
  return fetch('https://api.open-meteo.com/v1/forecast?latitude='+lat+'&longitude='+lng
    +'&current=temperature_2m,wind_speed_10m,wind_direction_10m,precipitation,weather_code'
    +'&hourly=temperature_2m,wind_speed_10m,wind_direction_10m,precipitation,precipitation_probability,weather_code&forecast_hours=51'
    +'&daily=weather_code,temperature_2m_max,wind_speed_10m_max,wind_direction_10m_dominant,precipitation_sum,precipitation_probability_max&forecast_days=7'
    +'&wind_speed_unit=ms&timezone=Asia%2FSeoul')
    .then(function(r){return r.json();})
    .then(function(j){ const w=_weatherFromJson(j); if(w) _wxCache[key]={w:w,ts:Date.now()}; return w; })
    .catch(function(){ return null; });
}
function _renderWeatherBox(el,w){
  const AR=['↓','↙','←','↖','↑','↗','→','↘'];   // 풍향(불어오는 방향) → 부는 쪽 화살표
  function render(one){
    if(!one){ el.innerHTML=''; return; }
    const wind=one.wind, col=_windCol(wind);
    let h='<div class="pm-wx-now"><span>'+_wxEmoji(one.code)+' '+one.temp.toFixed(0)+'° '+_wxText(one.code)+'</span>'
      +'<span style="color:'+col+';font-weight:'+(wind>=5?'700':'400')+'">바람 '+wind.toFixed(1)+'㎧ '+_wxDir(one.dir)+(wind>=8?' ⚠️강풍':wind>=5?' 주의':'')+'</span>'
      +'<span style="color:#1565c0">강수 '+((one.rain||0)<10?(one.rain||0):Math.round(one.rain))+'㎜</span>'+'</div>';
    h+='<div class="pm-wx-tabs"><a data-v="h" class="'+(_wxView==='h'?'on':'')+'">시간대별</a><a data-v="d" class="'+(_wxView==='d'?'on':'')+'">주간</a></div>';
    if(_wxView==='h' && one.hours && one.hours.length){
      h+='<div class="pm-wx-days pm-wx-hscroll">'+one.hours.map(function(d){
        const ar=AR[Math.round(((d.wdir%360)+360)%360/45)%8];
        return (d.day?'<div class="wxd-day">'+d.day+'</div>':'')
          +'<div class="wxd"><div class="wxd-n">'+d.label+'</div><div>'+_wxEmoji(d.code)+'</div>'
          +'<div class="wxd-t">'+Math.round(d.temp)+'°</div>'
          +'<div class="wxd-w" style="color:'+_windCol(d.wind)+'">'+ar+d.wind.toFixed(0)+'㎧</div>'
          +'<div class="wxd-p">'+(d.pp>=10?d.pp+'%':'')+'</div>'
          +'<div class="wxd-p">'+(d.rain>=0.3?(d.rain<10?d.rain.toFixed(1):Math.round(d.rain))+'㎜':'')+'</div></div>';
      }).join('')+'</div>';
    } else if(one.days&&one.days.length){
      h+='<div class="pm-wx-days">'+one.days.map(function(d){
        const ar=AR[Math.round(((d.wdir%360)+360)%360/45)%8];
        return '<div class="wxd'+(d.we?' wxd-we':'')+'"><div class="wxd-n">'+d.label+'</div><div>'+_wxEmoji(d.code)+'</div>'
          +'<div class="wxd-t">'+Math.round(d.tmax)+'°</div>'
          +'<div class="wxd-w" style="color:'+_windCol(d.wmax)+'">'+ar+d.wmax.toFixed(0)+'㎧</div>'
          +'<div class="wxd-p">'+(d.pp>=10?d.pp+'%':'')+'</div>'
          +'<div class="wxd-p">'+(d.rain>=0.5?(d.rain<10?d.rain.toFixed(1):Math.round(d.rain))+'㎜':'')+'</div></div>';
      }).join('')+'</div>';
    }
    el.innerHTML=h;
    el.querySelectorAll('.pm-wx-tabs a').forEach(function(a){ a.onclick=function(){ _wxView=a.getAttribute('data-v'); try{localStorage.setItem('mc_wxview',_wxView);}catch(e){} render(one); }; });
  }
  render(w);
}
function placeWeather(lat,lng){
  const el=document.getElementById('pmWx'); if(!el) return;
  const key=_weatherKey(lat,lng), c=_wxCache[key];
  if(c && Date.now()-c.ts<600000){ _renderWeatherBox(el,c.w); return; }
  el.innerHTML='<span class="wl-loading">날씨 조회…</span>';
  fetchWeatherData(lat,lng).then(function(w){ _renderWeatherBox(el,w); }).catch(function(){ _renderWeatherBox(el,null); });
}
function courseWeather(lat,lng,elId){
  const el=document.getElementById(elId||'cmWx'); if(!el) return;
  const key=_weatherKey(lat,lng), c=_wxCache[key];
  if(c && Date.now()-c.ts<600000){ _renderWeatherBox(el,c.w); return; }
  el.innerHTML='<span class="wl-loading">날씨 조회…</span>';
  fetchWeatherData(lat,lng).then(function(w){ _renderWeatherBox(el,w); }).catch(function(){ _renderWeatherBox(el,null); });
}
let _pmPlace=null,_pmSlug=null;
function setCommentInputLimit(limit){ const input=document.getElementById('pmInput'); input.maxLength=limit; input.placeholder='코멘트 (최대 '+limit+'자)'; }
function openPlaceModal(pl){
  if(pl&&pl.cat==='런칭/랜딩 후보지'&&!isAdmin()) return;
  _courseSegmentPointGrp.clearLayers();
  _pmPlace=pl; _pmSlug=placeSlug(pl.lat,pl.lng);
  if(pl.cat==='런칭/랜딩')logDetailView('place',pl.id!=null?String(pl.id):_pmSlug,pl.name,pl);
  _pmTarget=_pmSlug; _pmKind='p'; _pmName=pl.name||'장소'; _pmLL=[pl.lat,pl.lng];
  setCommentInputLimit(100);
  document.getElementById('pmTitle').textContent=(pl.name||'장소');
  renderPmCat(pl);
  _clearPhoto(); renderRateRow();
  const warn=(pl.cat==='런칭/랜딩 후보지')?'<div class="pm-note pm-note-warn">⚠️ 런칭/랜딩 가능한지 확인이 필요한 곳</div>':'';
  const share=(pl.cat==='런칭/랜딩'||pl.cat==='런칭/랜딩 후보지')?'<div class="course-actions"><a class="course-btn" onclick="sharePlace(_pmPlace)">🔗 공유</a></div>':'';
  document.getElementById('pmLinks').innerHTML=warn+'<div id="pmWx" class="pm-wx"></div>'
    +extLinks(pl.lat,pl.lng,pl.name||'위치',pl.rv,pl.id)+_placeDescriptionHtml(pl)
    +share
    +((isAdmin()&&pl.id!=null)?'<div class="pm-padmin"><a onclick="editPlace()">✏️ 수정</a><a onclick="movePlace()">📍 위치 이동</a><a onclick="deletePlace()">🗑 삭제</a></div>':'');
  placeWeather(pl.lat,pl.lng);
  document.getElementById('pmAdmin').innerHTML='';
  document.getElementById('pmCmts').innerHTML='<div class="pm-empty">불러오는 중…</div>';
  document.getElementById('pmCnt').textContent=''; document.getElementById('pmInput').value=''; document.getElementById('pmMsg').textContent='';
  document.getElementById('pmodal').classList.add('open');
  gaEvent('place_open',{name:pl.name||''}); loadComments();
}
function closePlaceModal(){ document.getElementById('pmodal').classList.remove('open'); }
function _shareMapVersion(value){let hash=2166136261;const text=JSON.stringify(value);for(let i=0;i<text.length;i++)hash=Math.imul(hash^text.charCodeAt(i),16777619);return 'map2-'+(hash>>>0).toString(36);}
function placeShareUrl(pl){
  if(pl&&pl.id!=null&&pl.cat==='런칭/랜딩')return WORKER_URL.replace(/\/+$/,'')+'/p/'+encodeURIComponent(String(pl.id))+'?v='+_shareMapVersion([pl.name,pl.lat,pl.lng]);
  const u=new URL(location.href);u.searchParams.delete('course');u.searchParams.delete('river');u.searchParams.delete('riverAt');
  if(pl&&pl.id!=null)u.searchParams.set('place',String(pl.id));
  else if(pl)u.searchParams.set('placeAt',(+pl.lat).toFixed(5)+','+(+pl.lng).toFixed(5));
  return u.toString();
}
function sharePlace(pl){const u=placeShareUrl(pl);gaEvent('place_share',{name:(pl&&pl.name)||''});if(navigator.share){navigator.share({title:'카누맵 · '+((pl&&pl.name)||'런칭/랜딩'),url:u}).catch(function(){});}else if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(u).then(function(){alert('장소 링크가 복사됐어요!\n'+u);}).catch(function(){prompt('아래 링크 복사',u);});}else prompt('아래 링크 복사',u);}
let _placeUrlFocused=false;
function focusPlaceFromUrl(){
  if(_placeUrlFocused)return;const u=new URL(location.href),id=u.searchParams.get('place'),at=(u.searchParams.get('placeAt')||'').split(',').map(Number);let e=id!=null?_placeMarkerById[id]:null;
  if(!e&&isFinite(at[0])&&isFinite(at[1])){let best=null,gap=Infinity;Object.keys(_placeMarkerById).forEach(function(k){const x=_placeMarkerById[k],ll=x&&x.m&&x.m.getLatLng();if(!ll)return;const d=(ll.lat-at[0])*(ll.lat-at[0])+(ll.lng-at[1])*(ll.lng-at[1]);if(d<gap){gap=d;best=x;}});if(gap<0.000001)e=best;}
  if(!e||e.deleted)return;const pl=e.rec||(e.f?featPlace(e.f):null);if(!pl||!_visiblePlaceCat(pl.cat))return;_placeUrlFocused=true;map.setView([pl.lat,pl.lng],16);
  if(u.searchParams.get('view')==='roadview'){
    if(!_rvUrlOpened){const s=_roadviewStateFromUrl()||{};_rvUrlOpened=true;_rvOpenedFromUrl=true;let tries=0;(function waitSdk(){if(_kakaoReady&&_rvClient)openRoadview(pl.lat,pl.lng,pl.name,pl.id,s);else if(tries++<50)setTimeout(waitSdk,120);})();}
    return;
  }
  openPlaceModal(pl);
}
setTimeout(focusPlaceFromUrl,1200);
// ---- 관리자: 장소 제목·내용 수정 / 삭제(숨김) — 통합 placeover ----
function editPlace(){ if(!isAdmin()||!_pmPlace||_pmPlace.id==null) return; const p=_pmPlace;
  document.getElementById('pmLinks').innerHTML='<div class="pm-editform"><input id="peName" maxlength="60" value="'+pmEsc(p.name||'')+'" placeholder="제목">'
    +'<textarea id="peMemo" rows="3" maxlength="500" placeholder="내용(메모)">'+pmEsc(p.memo||'')+'</textarea>'
    +'<div><button class="sg-submit" onclick="savePlaceEdit()">저장</button> <a class="pe-cancel" onclick="openPlaceModal(_pmPlace)">취소</a></div><div id="peMsg"></div></div>'; }
async function savePlaceEdit(){ if(!isAdmin()||!_pmPlace||_pmPlace.id==null) return; const p=_pmPlace;
  const nm=(document.getElementById('peName').value||'').trim().slice(0,60); const mo=(document.getElementById('peMemo').value||'').slice(0,500);
  const ent=_placeMarkerById[p.id],cat=(ent&&ent.cat)||'canoe';
  const msg=document.getElementById('peMsg'); msg.textContent='저장 중…';
  try{ const r=await fetch(fapi('/placeover'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({adminKey:adminKey(),id:String(p.id),name:nm,memo:mo,cat:cat})});
    if(r.ok){ _placeOver[p.id]=Object.assign({},_placeOver[p.id]||{},{name:nm,memo:mo,cat:cat});
      const e=_placeMarkerById[p.id]; if(e){ e.name=nm; if(e.f){e.f.properties.name=nm;e.f.properties.memo=mo;} if(e.rec){e.rec.name=nm;e.rec.memo=mo;} }
      _pmPlace.name=nm; _pmPlace.memo=mo; gaEvent('place_edit'); openPlaceModal(_pmPlace); }
    else msg.textContent=(r.status===403?'권한 없음':'실패'); }catch(e){ msg.textContent='오류'; } }
async function deletePlace(){ if(!isAdmin()||!_pmPlace||_pmPlace.id==null) return; if(!confirm('이 장소를 지도에서 숨길까요? (되돌릴 수 있음)')) return; const p=_pmPlace;
  try{ const r=await fetch(fapi('/placeover'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({adminKey:adminKey(),id:String(p.id),del:1})});
    if(r.ok){ _placeOver[p.id]=Object.assign({},_placeOver[p.id]||{},{del:1}); const e=_placeMarkerById[p.id]; if(e&&e.m){ (e.cat==='spot'?famousLayer:canoeLayer).removeLayer(e.m); } gaEvent('place_del'); closePlaceModal(); }
    else alert(r.status===403?'권한 없음':'실패'); }catch(e){ alert('오류'); } }
// 코스 코멘트 — 장소 모달(#pmodal) 재사용, 코스별 키로 저장
// Verified official expedition display metadata. No geometry or distance changes.
const EXPEDITIONS = Object.freeze({
  1:['남한강','탄금강천길'],2:['남한강','장회서창길'],3:['평창강','대상선암길'],
  4:['남한강','영월영춘길'],5:['금강','섬바위소이나루길'],6:['금강','연주장계길'],
  7:['금강','방우용화길'],8:['금강','천내구강길'],9:['금강','금정백지길'],
  10:['동강','문산삼옥길'],11:['북한강','구만오월길'],12:['금강','용방연주길']
});
function expeditionNumber(course, shareId){
  if(!course)return 0;
  const id=String(shareId||'');
  if(course.static||id&&id.charAt(0)!=='k')return /^[1-9]$/.test(id||String(course.id))?Number(id||course.id):0;
  if(String(course.owner||'')!=='admin')return 0;
  const match=String(course.name||'').match(/^(?:마이카누\s+)?엑스페디션\s*#\s*(\d+)(?!\d)/);
  const n=match?Number(match[1]):0;
  return EXPEDITIONS[n]?n:0;
}
function normalizeExpedition(course, shareId){
  if(!course)return course;
  const n=expeditionNumber(course,shareId),meta=EXPEDITIONS[n];
  if(isSoyangTraverseCourse(course))return {...course,name:String(course.name||'').replace(/^번버리(?: 픽|Pick)\s*/,'')};
  return meta?{...course,name:'마이카누 엑스페디션 #'+n+' · '+meta[0]+' · '+meta[1]}:{...course,name:(course.static||String(course.owner||'')==='admin'?canonicalCourseName(course.name):String(course.name||'').replace(/^번버리(?: 픽|Pick)(?=\s|$)/,'번버리Pick'))};
}

const _courseByCid={};
COURSES.features.forEach(function(f){ _applyCourseOver(f); const p=f.properties||{}; if(p.cid!=null) _courseByCid[String(p.cid)]={id:p.cid,static:true,name:p.name||'코스',km:p.km||0,color:validCourseColor(p.color),waterType:p.waterType||'',travelMode:p.travelMode||'',segments:p.segments||[],coords:(f.geometry&&f.geometry.coordinates||[]).map(function(c){return [c[1],c[0]];})}; });
const _courseSegmentPointGrp=L.layerGroup();
let _courseSegmentPointHost=null;
function _coursePointAtFraction(coords,fraction){
  if(!Array.isArray(coords)||coords.length<2)return null;
  const lengths=[];let total=0;
  for(let i=1;i<coords.length;i++){const length=map.distance(coords[i-1],coords[i]);lengths.push(length);total+=length;}
  if(!total)return null;
  let target=Math.max(0,Math.min(1,fraction))*total;
  for(let i=0;i<lengths.length;i++){
    if(target<=lengths[i]||i===lengths.length-1){const t=lengths[i]?Math.max(0,Math.min(1,target/lengths[i])):0;return [coords[i][0]+(coords[i+1][0]-coords[i][0])*t,coords[i][1]+(coords[i+1][1]-coords[i][1])*t];}
    target-=lengths[i];
  }
  return null;
}
function _renderCourseSegmentPoints(course){
  if(_courseSegmentPointHost)_courseSegmentPointHost.removeLayer(_courseSegmentPointGrp);
  _courseSegmentPointHost=null;
  _courseSegmentPointGrp.clearLayers();
  const segments=Array.isArray(course&&course.segments)?course.segments.slice(0,40).filter(function(s){return s&&Number.isFinite(Number(s.km))&&Number(s.km)>=0;}):[];
  if(segments.length<2||!Array.isArray(course.coords)||course.coords.length<2)return;
  const total=segments.reduce(function(sum,s){return sum+Number(s.km);},0);
  if(!total)return;
  const layer=_kvCourseLayers[String(course.id)];
  _courseSegmentPointHost=layer&&layer.grp||map;
  _courseSegmentPointHost.addLayer(_courseSegmentPointGrp);
  let cumulative=0;
  segments.slice(0,-1).forEach(function(segment,index){
    const km=Number(segment.km);cumulative+=km;
    const end=segment.end,exact=Array.isArray(end)&&end.length===2&&Number.isFinite(Number(end[0]))&&Number.isFinite(Number(end[1]))&&Math.abs(Number(end[0]))<=90&&Math.abs(Number(end[1]))<=180;
    const point=exact?[Number(end[0]),Number(end[1])]:_coursePointAtFraction(course.coords,cumulative/total);
    if(!point)return;
    const number=index+1,icon=L.divIcon({className:'course-segment-marker',html:'<span class="course-segment-dot'+(exact?'':' approx')+'" aria-hidden="true">'+number+'</span>',iconSize:[44,44],iconAnchor:[22,22]});
    const waypointName=String(segment.waypointName||'').slice(0,40);
    const marker=L.marker(point,{icon:icon,title:(waypointName||'경유'+number)+' 구간 거리'+(exact?'':' · 위치 추정'),zIndexOffset:800}).addTo(_courseSegmentPointGrp);
    marker.bindTooltip(_segmentDistanceCardHtml(number,km,cumulative,!exact,waypointName),{direction:'top',offset:[0,-18],opacity:1,className:'course-segment-tooltip'});
    if(isTouch)marker.on('click',function(){marker.openTooltip();});
  });
}
let _courseInfoCourse=null, _courseInfoOpen=false;
function _curUid(){ const u=getUser(); return (u&&u.uid)||''; }
// Verified event dates in Korea; not post timestamps or course creation dates.
const EXPEDITION_DATES = {"1":["2025-05-01","2025-05-02"],"2":["2025-06-06","2025-06-07"],"3":["2025-07-20"],"4":["2025-09-06"],"5":["2025-10-18"],"6":["2025-11-22"],"7":["2026-04-11"],"8":["2026-05-09"],"9":["2026-06-06"],"10":["2026-07-04"],"11":["2026-10-03","2026-10-04"],"12":["2026-11-07","2026-11-08"]};
const SOYANG_TRAVERSE_PARTICIPANTS=['요트맨','토끼사냥꾼','번버리'];
function isSoyangTraverseCourse(course){
  return !!(course&&String(course.owner||'')==='admin'&&String(course.id).replace(/^k/,'')==='1792928342277');
}
function expeditionDateHtml(course,shareId){
  const dates=isSoyangTraverseCourse(course)?['2026-10-22','2026-10-24']:EXPEDITION_DATES[expeditionNumber(course,shareId)];if(!dates)return '';
  return '<div class="expedition-date" aria-label="개최 날짜">📅 '+dates.map(function(date,index){const parts=date.split('-').map(Number);if(index&&date.slice(0,4)===dates[0].slice(0,4))parts.shift();return '<time datetime="'+date+'">'+parts.join('. ')+'.</time>';}).join(' ~ ')+'</div>';
}
function _isCourseOwner(course){ const u=_curUid(); if(!u) return false; return String((course&&course.owner)||'')===String(u); }
function _canEditCourse(course, shareId){
  if(isAdmin()) return true;
  if(shareId && String(shareId).charAt(0)!=='k') return false;   // 정적 코스는 관리자만
  return _isCourseOwner(course);
}
function courseSegmentDetail(course){
  const segments=Array.isArray(course&&course.segments)?course.segments.slice(0,40).filter(function(s){return s&&Number.isFinite(Number(s.km))&&Number(s.km)>=0;}):[];
  if(!segments.length)return '';
  let cumulative=0;
  const rows=segments.map(function(segment,index){
    const km=Number(segment.km);cumulative+=km;
    const name=String(segment.name||('구간 '+(index+1))).slice(0,30);
    return '<tr><td>'+pmEsc(name)+'</td><td>'+km.toFixed(2)+' km</td><td>'+cumulative.toFixed(2)+' km</td></tr>';
  }).join('');
  return '<section class="course-segments" aria-label="구간별 거리"><h3>구간별 거리</h3><table><thead><tr><th scope="col">구간</th><th scope="col">거리</th><th scope="col">누적</th></tr></thead><tbody>'+rows+'</tbody></table></section>';
}
function openCourseComments(key,course,shareId){
  course=normalizeExpedition(course||{},shareId);
  if(shareId)logDetailView('course',String(shareId),course.name);
  _renderCourseSegmentPoints(course);
  _courseInfoCourse=course; _courseInfoOpen=false;
  const name=course.name||'코스', km=course.km||0;
  _pmPlace={name:name}; _pmSlug=key;
  _pmTarget=key; _pmKind='c'; _pmName=name||'코스'; _pmLL=null;
  setCommentInputLimit(500);
  const water=courseWaterInfo(course),character=courseCharacterText(course);
  document.getElementById('pmTitle').textContent=(water?water.icon+' ':'')+(name||'코스');
  document.getElementById('pmCat').innerHTML='';
  _clearPhoto(); renderRateRow();
  const canAnalyze=!!(course.coords && course.coords.length>=2);
  const actions=[
    (shareId?'<button type="button" class="course-btn ghost" onclick="openCombinedRoutes(\'course:'+shareId+'\')">코스 묶기</button>':''),
    (shareId?'<a class="course-btn" onclick="shareCourse(\''+shareId+'\')">🔗 공유</a>':''),
    (TOUR_MODE&&canAnalyze&&!_trk&&!_tourStopping?'<button class="course-btn on" id="pmTourRecord" type="button">🛶 이 코스로 투어 기록</button>':''),
    (canAnalyze?'<a class="course-btn ghost" onclick="toggleCourseAnalysis()">📊 분석</a>':''),
    (canAnalyze?'<a class="course-btn ghost" onclick="openOfflineModal(_courseInfoCourse)">📥 오프라인 저장</a>':''),
    (canAnalyze?'<button class="course-btn ghost" type="button" onclick="downloadCourseGpx(_courseInfoCourse)">↓ GPX 다운로드</button>':'')
  ].join('');
  let _cadm='';
  if(shareId && _canEditCourse(course, shareId)){
    if(String(shareId).charAt(0)==='k'){ const kid=String(shareId).slice(1);
      _cadm='<div class="pm-padmin"><a class="course-btn ghost" onclick="editCourse(\''+kid+'\')">✏️ 수정</a><a class="course-btn danger" onclick="deleteCourse(\''+kid+'\')">🗑 삭제</a></div>'; }
    else { _cadm='<div class="pm-padmin"><a class="course-btn ghost" onclick="editStaticCourse(\''+shareId+'\')">✏️ 수정</a><a class="course-btn danger" onclick="deleteStaticCourse(\''+shareId+'\')">🗑 삭제</a></div>'; } }
  if(_cadm&&canAnalyze) _cadm=_cadm.replace('</div>','<button type="button" class="course-btn ghost" onclick="openWaypointEditor(\''+shareId+'\')">경유지 편집</button></div>');
  document.getElementById('pmLinks').innerHTML=expeditionDateHtml(course,shareId)+(character?'<div class="course-character-meta">'+character+'</div>':'')+(km?'<div class="pm-memo">약 '+km+'km</div>':'')+courseSegmentDetail(course)
    +((actions||_cadm)?'<div class="course-actions">'+actions+'</div>':'')
    +_cadm
    +'<div id="courseAnalysisPanel" class="cm-analysis" style="display:none"></div>'
    +expeditionDetail(course,shareId);
  document.getElementById('pmAdmin').innerHTML='';
  document.getElementById('pmCmts').innerHTML='<div class="pm-empty">불러오는 중…</div>';
  document.getElementById('pmCnt').textContent=''; document.getElementById('pmInput').value=''; document.getElementById('pmMsg').textContent='';
  const tourButton=document.getElementById('pmTourRecord');if(tourButton)tourButton.onclick=function(){const selected=_tourCourseOption(course,shareId,'등록 코스');closePlaceModal();openTripStart(selected);};
  document.getElementById('pmodal').classList.add('open');
  gaEvent('course_open',{name:name||''}); loadComments(); if(shareId)_prepareCoursePreview(shareId,course);
}

// Verified attendance only: participantId identifies a person, expedition identifies a round.
// Each round counts attendance only through that round; participantId preserves identity.
function expeditionParticipantNicknames(records,round){
  const people=new Map(),collator=new Intl.Collator('ko-KR',{usage:'sort',sensitivity:'variant'});
  (Array.isArray(records)?records:[]).forEach(function(record){
    if(!record||typeof record.participantId!=='string'||!record.participantId.trim()||typeof record.nickname!=='string'||!record.nickname.trim()||!Number.isSafeInteger(record.expedition)||record.expedition<1)return;
    if(round!=null&&record.expedition>round)return;
    const id=record.participantId,nickname=record.nickname.trim();
    if(!people.has(id))people.set(id,{id:id,nickname:nickname,rounds:new Set()});
    const person=people.get(id);person.nickname=nickname;person.rounds.add(record.expedition);
  });
  return Array.from(people.values()).filter(function(p){return round==null||p.rounds.has(round);})
    .sort(function(a,b){return b.rounds.size-a.rounds.size||collator.compare(a.nickname,b.nickname)||collator.compare(a.id,b.id);})
    .map(function(p){return p.nickname;});
}
function expeditionParticipantHtml(records,round){
  const nicknames=expeditionParticipantNicknames(records,round);
  return nicknames.length?nicknames.map(function(nickname){return '<span class="expedition-nickname">'+pmEsc(nickname)+'</span>';}).join(''):'<span class="pm-empty">등록된 참가자 정보가 없습니다</span>';
}

function expeditionDetail(course,shareId){
  const n=expeditionNumber(course,shareId),soyang=!n&&isSoyangTraverseCourse(course);if(!n&&!soyang)return '';
  // Only verified attendance records are rendered; never infer from photos/comments.
  const src=soyang?'/assets/expedition/soyang_lake_traverse_2026.png':'/assets/expedition/expedition_'+String(n).padStart(2,'0')+([2,3,4,5,8,9].indexOf(n)>=0?'.jpg':'.png');
  const alt=soyang?'소양호 종주 완주기념 스티커':'마이카누 엑스페디션 '+n+'회 완주기념 스티커';
  const people=soyang?SOYANG_TRAVERSE_PARTICIPANTS.map(function(name){return '<span class="expedition-nickname">'+pmEsc(name)+'</span>';}).join(''):expeditionParticipantHtml(EXPEDITION_PARTICIPANTS,n);
  return '<section class="expedition-detail" aria-label="마이카누 엑스페디션 완주기념"><div class="expedition-sticker"><img class="expedition-art-'+(soyang?'soyang':n)+'" src="'+src+'" fetchpriority="high" alt="'+alt+'"></div><h3>함께한 참가자</h3><div class="expedition-nicknames">'+people+'</div></section>';
}
function courseGpx(course){
  const coords=course&&course.coords;
  if(!Array.isArray(coords)||coords.length<2)throw new Error('다운로드할 코스 경로가 없습니다');
  if(coords.some(function(p){return !Array.isArray(p)||typeof p[0]!=='number'||typeof p[1]!=='number'||!Number.isFinite(p[0])||!Number.isFinite(p[1])||Math.abs(p[0])>90||Math.abs(p[1])>180;}))throw new Error('코스에 유효하지 않은 좌표가 있습니다');
  const xml=function(v){return String(v||'').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g,'').replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c];});};
  return '<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="카누맵" xmlns="http://www.topografix.com/GPX/1/1"><trk><name>'+xml(course.name||'카누맵 코스')+'</name><trkseg>'+coords.map(function(p){return '<trkpt lat="'+p[0]+'" lon="'+p[1]+'"/>';}).join('')+'</trkseg></trk></gpx>';
}
function downloadCourseGpx(course){
  let xml;try{xml=courseGpx(course);}catch(e){alert(e.message);return;}
  const name=String(course.name||'카누맵 코스').replace(/[\/\\:*?"<>|\u0000-\u001f]/g,'_').slice(0,100)+'.gpx';
  const url=URL.createObjectURL(new Blob([xml],{type:'application/gpx+xml;charset=utf-8'})),a=document.createElement('a');
  a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();
  // Safari needs the URL alive while its download is being handed off.
  setTimeout(function(){URL.revokeObjectURL(url);},60000);
}

async function toggleCourseAnalysis(){
  const box=document.getElementById('courseAnalysisPanel'); if(!box || !_courseInfoCourse || !_courseInfoCourse.coords || !_courseInfoCourse.coords.length) return;
  const on=box.style.display!=='none';
  if(on){ box.style.display='none'; return; }
  box.style.display='block';
  await renderCourseAnalysis(_courseInfoCourse,'courseAnalysisPanel');
}
function courseCmt(kind,id,fromMap){
  if(fromMap&&_pcDockIsActive())_pcDockSelect((kind==='c'?'c':'k')+id,false);
  if(kind==='c'){ const c=_courseByCid[String(id)]; if(c) openCourseComments('course_c'+id, c, id); }
  else { const c=_kvCourses[id]; if(c) openCourseComments('course_k'+id, c, 'k'+id); }
}
// ---- 지형지물(보/징검다리/잠수교/용치/낮은바닥/여울/유명지/강풍지대/식당·카페/캠핑사이트) ----
// 줌 게이팅: 마커를 전용 pane에 넣고 줌<12(런칭/랜딩 아이콘 전환 기준)에서는 pane 자체를 숨김
// (레이어 토글과 독립 — 체크 상태 유지한 채 줌으로만 표시/숨김)
map.createPane('walkingTrailPane'); map.getPane('walkingTrailPane').style.zIndex='510';
map.createPane('obsPane'); map.getPane('obsPane').style.zIndex='640';
map.createPane('wlPane');  map.getPane('wlPane').style.zIndex='650';
map.createPane('damPane'); map.getPane('damPane').style.zIndex='648';
map.createPane('cctvPane'); map.getPane('cctvPane').style.zIndex='645';
map.createPane('launchPane'); map.getPane('launchPane').style.zIndex='690';   // 지도 콘텐츠 중 최상위: 런칭/랜딩·후보지
function _zoomPaneGate(){ const on=map.getZoom()>=13?'':'none';
  map.getPane('wlPane').style.display=on; map.getPane('cctvPane').style.display=on;
  map.getPane('damPane').style.display=map.getZoom()>=10?'':'none';
  map.getPane('obsPane').style.display=map.getZoom()>=13?'':'none';
  map.getPane('walkingTrailPane').style.display=map.getZoom()>=13?'':'none'; }
map.on('zoomend', _zoomPaneGate);
const OBS_TYPES={'보':{c:'obs-bo',e:'🚧',label:'보'},'징검다리':{c:'obs-jing',e:'🪨',label:'징검다리'},'잠수교':{c:'obs-lowbridge',e:'🌉',label:'잠수교'},'용치':{c:'obs-dragons',e:'🔺',label:'용치'},'낮은바닥':{c:'obs-shal',e:'〰️',label:'얕음'},'여울':{c:'obs-yeoul',e:'🌊',label:'여울'},'바위지대':{c:'obs-rock',e:'🪨',label:'바위지대'},'통과지점':{c:'obs-pass',e:'↓',label:'통과지점'},'유명지':{c:'obs-spot',e:'⭐',label:'유명지'},'탐조지':{c:'obs-birdwatching',e:'🐦',label:'탐조지'},'강풍지대':{c:'obs-wind',e:'💨',label:'강풍지대'},'식당/카페':{c:'obs-food',e:'🍽️',label:'식당/카페'},'주차장':{c:'obs-parking',e:'🅿️',label:'주차장'},'화장실':{c:'obs-toilet',e:'🚻',label:'화장실'},'캠핑사이트':{c:'obs-camp',e:'🏕️',label:'캠핑사이트',adminOnly:true},'계곡':{c:'obs-valley',e:'🏞️',label:'계곡',adminOnly:true},'육로':{c:'obs-land',e:'🥾',label:'육로'}};
function _obHasName(ty){ return !!OBS_TYPES[ty]; }
function _obHasKakao(ty){ return ty==='식당/카페'; }
function _obAdminOnly(o){ return !!o&&!!(OBS_TYPES[o.type]||{}).adminOnly; }
function _adminOnlyBadge(){ return '<span class="admin-only-badge">🔒 관리자 전용</span>'; }
function _obKakaoUrl(v){
  const raw=String(v||'').trim(); if(!raw) return '';
  try{ const u=new URL(raw), h=u.hostname.toLowerCase();
    if((u.protocol==='https:'||u.protocol==='http:')&&(h==='map.kakao.com'||h==='place.map.kakao.com'||h==='kko.to')){u.protocol='https:';return u.href.slice(0,500);}
    return '';
  }catch(e){ return ''; }
}
function _obKakaoLink(o){
  const exact=_obKakaoUrl(o&&o.kakaoUrl); if(exact) return exact;
  const nm=String(o&&o.name||'식당/카페').replace(/,/g,' ').trim().slice(0,30)||'식당/카페';
  return 'https://map.kakao.com/link/map/'+encodeURIComponent(nm)+','+Number(o.lat)+','+Number(o.lng);
}
const obstacleLayer=L.layerGroup();
// 육로도 일반 지형지물과 같은 ID·검색·관리자 편집 흐름을 사용한다.
const walkingTrailLayer=L.layerGroup().addTo(obstacleLayer);
map.createPane('walkingFocusPane');map.getPane('walkingFocusPane').style.zIndex='510';
// SVG는 경로만 클릭을 받도록 해 빈 육로 영역 아래의 구역·코스를 선택할 수 있게 한다.
const _walkingTrailRenderers={
  walkingTrailPane:L.svg({pane:'walkingTrailPane'}),
  walkingFocusPane:L.svg({pane:'walkingFocusPane'})
};
const _walkingTrailSeeds={};
let _activeWalkingTrailId='';
const _obstacles={};
let _trailUrlFocused=false;
function walkingTrailUrl(id){
  const u=new URL('/',['localhost','127.0.0.1'].includes(location.hostname)?location.origin:'https://canoe.crowdbase.kr/');
  u.searchParams.set('trail',String(id).replace(/^trail:/,''));
  return u.toString();
}
function shareWalkingTrail(id){
  const o=_obstacles[id];if(!o)return;
  const url=walkingTrailUrl(id);
  if(navigator.share){navigator.share({title:o.name||'육로',url:url}).catch(function(e){if(e.name!=='AbortError')prompt('육로 URL 복사',url);});}
  else if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(url).then(function(){_obToast('육로 URL을 복사했습니다');}).catch(function(){prompt('육로 URL 복사',url);});}
  else prompt('육로 URL 복사',url);
}
function _walkingDistance(geometry){
  const lines=geometry.type==='LineString'?[geometry.coordinates]:geometry.coordinates;
  let meters=0;
  lines.forEach(function(line){for(let i=1;i<line.length;i++)meters+=map.distance([line[i-1][1],line[i-1][0]],[line[i][1],line[i][0]]);});
  return meters/1000;
}
function _walkingPopup(o){
  const seed=_walkingTrailSeeds[o.id],official=seed&&JSON.stringify(seed.geometry)===JSON.stringify(o.geometry);
  const km=official?seed.designatedDistanceKm:_walkingDistance(o.geometry);
  const title=official?'지정 거리':'거리';
  const safeId=encodeURIComponent(String(o.id)).replace(/'/g,'%27');
  const source=official?'<br><a href="'+pmEsc(seed.sourceUrl)+'" target="_blank" rel="noopener">'+pmEsc(seed.sourceTitle)+' ↗</a>':'';
  return '<b>'+pmEsc(o.name||'육로')+'</b><small style="margin-left:6px">육로</small><br>'+title+' '+km.toFixed(2)+' km'+(o.note?'<div style="margin:7px 0">'+linkify(o.note)+'</div>':'')+source
    +'<div style="display:flex;gap:8px;align-items:center;margin-top:10px"><button type="button" class="addplace-btn" onclick="shareWalkingTrail(decodeURIComponent(\''+safeId+'\'))">URL 공유</button>'
    +'<button type="button" class="addplace-btn" onclick="openCombinedRoutes(decodeURIComponent(\'trail:'+safeId.replace(/^trail%3A/,'')+'\'))">코스 묶기</button>'
    +(isAdmin()?'<button type="button" class="addplace-btn" onclick="editObstacle(decodeURIComponent(\''+safeId+'\'))">수정</button><button type="button" class="addplace-btn" onclick="deleteObstacle(decodeURIComponent(\''+safeId+'\'))">삭제</button>':'')+'</div>';
}
function _renderWalkingTrail(o){
  if(!o.geometry||!['LineString','MultiLineString'].includes(o.geometry.type))return;
  const pane=o.id===_activeWalkingTrailId?'walkingFocusPane':'walkingTrailPane';
  const group=L.featureGroup(),feature={type:'Feature',properties:{},geometry:o.geometry};
  const renderer=_walkingTrailRenderers[pane];
  L.geoJSON(feature,{pane:pane,renderer:renderer,interactive:false,style:{color:'#fff',weight:8,opacity:.9}}).addTo(group);
  const line=L.geoJSON(feature,{pane:pane,renderer:renderer,style:{color:'#8d4e28',weight:5,opacity:1,dashArray:'8 6',lineCap:'round'}}).addTo(group);
  line.bindTooltip(pmEsc(o.name||'육로')+' · 육로',{sticky:true});
  line.bindPopup(function(){return _walkingPopup(o);},{maxWidth:280});
  if(!isCombinedTrail(o.id))group.addTo(walkingTrailLayer);o._m=group;o._trailLine=line;
}
function focusWalkingTrail(id){
  const o=_obstacles[id];if(!o||o.type!=='육로'||!o._m)return false;
  obstacleLayer.addTo(map);
  if(_activeWalkingTrailId!==id){
    const previous=_obstacles[_activeWalkingTrailId];_activeWalkingTrailId=id;
    if(previous)renderObstacle(Object.assign({},previous));
    renderObstacle(Object.assign({},o));
  }
  const current=_obstacles[id],bounds=current._m.getBounds(),size=map.getSize();
  map.fitBounds(bounds,{paddingTopLeft:[24,size.x<600?190:32],paddingBottomRight:[24,90],maxZoom:16,animate:false});
  _zoomPaneGate();
  current._trailLine.openPopup(bounds.getCenter());return true;
}
function _focusWalkingTrailFromUrl(){
  if(combinedRouteRefs().length)return;
  const raw=new URLSearchParams(location.search).get('trail');if(!raw||_trailUrlFocused)return;
  const id=_obstacles[raw]?raw:'trail:'+raw;
  if(focusWalkingTrail(id))_trailUrlFocused=true;
}
WALKING_TRAILS.features.forEach(function(feature){
  const p=feature.properties,bounds=L.geoJSON(feature).getBounds(),center=bounds.getCenter();
  const item=Object.assign({},p,{id:'trail:'+feature.id,type:'육로',lat:center.lat,lng:center.lng,geometry:feature.geometry,note:''});
  _walkingTrailSeeds[item.id]=item;renderObstacle(Object.assign({},item));
});
setTimeout(_focusWalkingTrailFromUrl,0);
function staticWeirId(w){ return 'weir:'+encodeURIComponent(String(w.nm||'보'))+'|'+Number(w.lat).toFixed(5)+'|'+Number(w.lng).toFixed(5); }
function _obDisplayName(o){const t=OBS_TYPES[o&&o.type]||OBS_TYPES['보'];return (o&&o.name&&String(o.name).trim())?String(o.name).trim():t.label;}
function obsIcon(type,name,alwaysLabel){const t=OBS_TYPES[type]||OBS_TYPES['보'],showName=type==='유명지'||!!alwaysLabel,raw=(name&&String(name).trim())?String(name).trim():t.label,disp=pmEsc(raw);return L.divIcon({className:'obs-div',html:'<span class="obs-ic '+t.c+(showName?'':' obs-icon-only')+'" aria-label="'+pmEsc(raw+(_obAdminOnly({type:type})?' · 관리자 전용':''))+'">'+t.e+(showName?' '+disp:'')+(_obAdminOnly({type:type})?'<span class="obs-private-lock" aria-hidden="true">🔒</span>':'')+'</span>',iconSize:[44,44],iconAnchor:[22,22]});}
function obsPopup(o){ if(_obAdminOnly(o)&&!isAdmin())return ''; if(o.type==='육로')return _walkingPopup(o); const t=OBS_TYPES[o.type]||OBS_TYPES['보']; const nm=(o.name&&String(o.name).trim())?pmEsc(String(o.name).trim()):'';
  const kakao=o.type==='식당/카페'?'<div style="margin:8px 0 4px"><a href="'+_obKakaoLink(o)+'" target="_blank" rel="noopener" style="color:#1565c0;font-weight:700">🟡 카카오맵 장소 상세</a></div>':'';
  const matched=o.kakaoPlaceName?'<div style="margin:6px 0 0;color:#60747c;font-size:11.5px">카카오맵 자동 연결: '+pmEsc(o.kakaoPlaceName)+(isFinite(Number(o.kakaoMatchDistance))?' · '+Math.round(Number(o.kakaoMatchDistance))+'m':'')+'</div>':'';
  return '<span class="obs-ic '+t.c+'">'+t.e+' '+(nm||t.label)+'</span>'+(nm?'<small style="color:#99a;margin-left:6px">'+t.label+'</small>':'')+(_obAdminOnly(o)?' '+_adminOnlyBadge():'')+matched+(o.note?'<div style="margin:7px 0 4px;color:#445;font-size:13px">'+linkify(o.note)+'</div>':'<br>')+kakao
    +(isAdmin()?'<a onclick="editObstacle(\''+o.id+'\')" style="color:#1565c0;cursor:pointer;margin-right:10px">✏️ 수정</a><a onclick="moveObstacle(\''+o.id+'\')" style="color:#2e9e5b;cursor:pointer;margin-right:10px">📍 이동</a><a onclick="deleteObstacle(\''+o.id+'\')" style="color:#c62828;cursor:pointer">삭제</a>':''); }
function renderObstacle(o){ if(!o||o.lat==null||(_obAdminOnly(o)&&!isAdmin())) return;
  const previous=_obstacles[o.id];if(previous&&previous._m){if(previous.type==='육로')walkingTrailLayer.removeLayer(previous._m);else obstacleLayer.removeLayer(previous._m);}
  if(o.del){delete _obstacles[o.id];return;}
  _obstacles[o.id]=o;if(o.type==='육로'){_renderWalkingTrail(o);return;}
  const m=L.marker([o.lat,o.lng],{icon:obsIcon(o.type,o.name,o.alwaysLabel),pane:'obsPane'});
  if(!isTouch&&o.type!=='유명지')m.bindTooltip(pmEsc(_obDisplayName(o))+(_obAdminOnly(o)?' '+_adminOnlyBadge():''),{direction:'top',opacity:.95});
  if(isAdmin()||o.type==='식당/카페'||o.type==='통과지점') m.bindPopup(obsPopup(o));   // 통과지점은 모바일에서도 모든 회원이 이름·메모 확인
  m.addTo(obstacleLayer); o._m=m; }
function renderStaticWeir(w){ if(!w||w.lat==null) return; renderObstacle({id:staticWeirId(w),lat:w.lat,lng:w.lng,type:'보',note:'',name:w.nm,alwaysLabel:!!w.alwaysLabel}); }
// 관리자 인증이 로드 뒤에 될 수 있어, 관리자 활성 시 지형지물 팝업 재바인딩
function _refreshObsPopups(){ const on=isAdmin(); Object.keys(_obstacles).forEach(function(id){ const o=_obstacles[id]; if(!o||!o._m) return;
  if(o.type==='육로')return;
  if(on||o.type==='식당/카페'||o.type==='통과지점') o._m.bindPopup(obsPopup(o)); else o._m.unbindPopup(); }); }
let _obstacleLoadSeq=0;
function _clearStoredObstacles(){Object.keys(_obstacles).forEach(function(id){if(String(id).indexOf('weir:')===0||_walkingTrailSeeds[id])return;const o=_obstacles[id];if(o&&o._m){if(o.type==='육로')walkingTrailLayer.removeLayer(o._m);else obstacleLayer.removeLayer(o._m);}delete _obstacles[id];});}
function _removeAdminOnlyObstacles(){Object.keys(_obstacles).forEach(function(id){const o=_obstacles[id];if(!_obAdminOnly(o))return;if(o&&o._m){if(o.type==='육로')walkingTrailLayer.removeLayer(o._m);else obstacleLayer.removeLayer(o._m);}delete _obstacles[id];});}
async function loadObstacles(adminMode){const seq=++_obstacleLoadSeq,url=WORKER_URL.replace(/\/+$/,'')+'/obstacles';try{
  const r=adminMode?await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'list-admin',adminKey:adminKey()})}):await fetch(url,{cache:'no-store'});
  if(!r.ok)throw 0;const list=await r.json();if(seq!==_obstacleLoadSeq)return;_clearStoredObstacles();(list||[]).forEach(function(o){if(o)renderObstacle(Object.assign({},_walkingTrailSeeds[o.id]||{},o));});_focusWalkingTrailFromUrl();
}catch(e){}}
function reloadObstaclesForViewer(){const adminMode=isAdmin();if(!adminMode)_removeAdminOnlyObstacles();loadObstacles(adminMode);}
obstacleLayer.addTo(map);   // 기본 ON — 별도 토글(통합 패널), 줌<12에서는 pane 게이팅으로 숨김
_zoomPaneGate();
WEIRS.forEach(renderStaticWeir);
// 단양수중보: K-water 외중방리–하진리 구간, VWorld 정사영상에서 확인한 수중보 중앙.
renderStaticWeir({nm:'단양수중보',lat:36.9267,lng:128.2917,alwaysLabel:true});
loadObstacles(false);
// 지형지물 추가(관리자 전용 버튼 — 거리측정 버튼 옆)
let obsPlaceMode=false;
const ObstacleCtl=L.Control.extend({ options:{position:'topleft'},
  onAdd:function(){ const d=L.DomUtil.create('div','measbtn obsbtn'); d.id='obsBtnBox'; d.innerHTML='<span class="map-action-icon">🗺️</span><span class="map-action-label">지형지물</span>'; d.title='지형지물 추가(관리자)'; d.style.display='none';
    L.DomEvent.disableClickPropagation(d); L.DomEvent.disableScrollPropagation(d);
    L.DomEvent.on(d,'click',function(e){ L.DomEvent.preventDefault(e); toggleObsPlace(); });
    return d; } });
// (버튼 추가는 공지 버튼 다음 — 거리측정/공지/지형지물 순서)
function toggleObsPlace(){ obsPlaceMode=!obsPlaceMode; const b=document.getElementById('obsBtnBox');
  if(b){ b.classList.toggle('on',obsPlaceMode); b.innerHTML=obsPlaceMode?'<span class="map-action-icon">📍</span><span class="map-action-label">지점 탭…</span>':'<span class="map-action-icon">🗺️</span><span class="map-action-label">지형지물</span>'; }
  map.getContainer().style.cursor=obsPlaceMode?'crosshair':'';
  measHint(obsPlaceMode?'🗺️ 지형지물을 표시할 지점을 지도에서 탭하세요':false); }
map.on('click', function(e){ if(!obsPlaceMode) return; toggleObsPlace(); openObsModal('add',{lat:e.latlng.lat,lng:e.latlng.lng}); });
// 지형지물 모달
let _obMode='add', _obCur=null, _obLL=null;
let _obTrailGeometry=null,_obTrailEntries=[];
async function readObstacleTrail(file){
  if(!isAdmin()||!file)return;
  const status=document.getElementById('obTrailStatus'),select=document.getElementById('obTrailEntry');
  if(file.size>5*1024*1024){status.textContent='5MB 이하의 GPX 파일을 선택해 주세요.';return;}
  const previous=_obTrailGeometry;document.getElementById('obSave').disabled=true;
  try{
    const core=await import(new URL('/diary/core.mjs',['localhost','127.0.0.1'].includes(location.hostname)?location.origin:'https://canoe.crowdbase.kr/').href);
    _obTrailEntries=core.parseGpx(await file.text());
    select.replaceChildren();
    _obTrailEntries.forEach(function(entry,index){const option=document.createElement('option');option.value=String(index);option.textContent=entry.label;select.appendChild(option);});
    select.hidden=_obTrailEntries.length<2;selectObstacleTrail(0);
  }catch(e){_obTrailGeometry=previous;status.textContent=e.message||'GPX 파일을 읽지 못했습니다.';}
  finally{document.getElementById('obSave').disabled=false;}
}
function selectObstacleTrail(index){
  const entry=_obTrailEntries[Number(index)];if(!entry)return;
  const lines=entry.parts.filter(function(part){return part.length>=2;}).map(function(part){return part.map(function(p){return [p.lon,p.lat];});});
  if(!lines.length)throw new Error('두 지점 이상 이어진 경로가 필요합니다.');
  if(lines.some(function(line){return line.some(function(p){return !Number.isFinite(p[0])||!Number.isFinite(p[1])||Math.abs(p[0])>180||Math.abs(p[1])>85;});}))throw new Error('경로 좌표를 확인해 주세요.');
  _obTrailGeometry={type:'MultiLineString',coordinates:lines};
  const name=document.getElementById('obName');if(!name.value)name.value=entry.label.slice(0,40);
  document.getElementById('obTrailStatus').textContent='경로 '+_walkingDistance(_obTrailGeometry).toFixed(2)+' km';
}

function closeObsModal(){ document.getElementById('obsModal').classList.remove('open'); }
function _obToast(m){ const h=document.getElementById('hint'); if(!h) return; h.textContent=m; h.style.opacity='1'; clearTimeout(window._obHid); window._obHid=setTimeout(function(){h.style.opacity='0';},3800); }
function _obType(){ const e=document.querySelector('#obBody .seg-b.on'); return e?e.getAttribute('data-ty'):'보'; }
function obPick(el){ const bs=document.querySelectorAll('#obBody .seg-b'); for(let i=0;i<bs.length;i++) bs[i].classList.remove('on'); el.classList.add('on');
  const ty=el.getAttribute('data-ty'), row=document.getElementById('obNameRow'), kr=document.getElementById('obKakaoRow');
  if(row) row.style.display=_obHasName(ty)?'block':'none'; if(kr) kr.style.display=_obHasKakao(ty)?'block':'none'; const tr=document.getElementById('obTrailRow');if(tr)tr.hidden=ty!=='육로'; }
function openObsModal(mode,data){ if(!isAdmin()) return;
  _obMode=mode; let ty='보', note='', name='', kakaoUrl='', kakaoAuto='';
  if(mode==='edit'){ _obCur=data; _obLL={lat:data.lat,lng:data.lng}; ty=data.type; note=data.note||''; name=data.name||'';
    if(data.kakaoPlaceId) kakaoAuto='현재 자동 연결: '+pmEsc(data.kakaoPlaceName||name)+(isFinite(Number(data.kakaoMatchDistance))?' · '+Math.round(Number(data.kakaoMatchDistance))+'m':'')+' (저장 시 다시 검색)';
    else kakaoUrl=data.kakaoUrl||''; }
  else { _obCur=null; _obLL={lat:data.lat,lng:data.lng}; }
  _obTrailGeometry=mode==='edit'&&data.type==='육로'?data.geometry:null;_obTrailEntries=[];
  const tys=['보','징검다리','잠수교','용치','낮은바닥','여울','바위지대','통과지점','유명지','탐조지','강풍지대','식당/카페','주차장','화장실','캠핑사이트','계곡','육로'];
  let seg=''; for(let i=0;i<tys.length;i++){ const t=tys[i],info=OBS_TYPES[t]; seg+='<button class="seg-b'+(t===ty?' on':'')+'" data-ty="'+t+'" onclick="obPick(this)">'+info.e+' '+t+(info.adminOnly?_adminOnlyBadge():'')+'</button>'; }
  document.getElementById('obBody').innerHTML=
    '<h3>'+(mode==='edit'?'✏️ 지형지물 수정':'🗺️ 지형지물 추가')+'</h3>'
    +'<div class="sg-label">유형</div><div class="seg">'+seg+'</div>'
    +'<div id="obNameRow" style="display:'+(_obHasName(ty)?'block':'none')+'"><div class="sg-label">제목 (선택)</div>'
    +'<input id="obName" maxlength="40" placeholder="예: 도담삼봉 / 한강 여울 / 강변 캠핑사이트" value="'+pmEsc(name)+'"></div>'
    +'<div id="obKakaoRow" style="display:'+(_obHasKakao(ty)?'block':'none')+'"><div class="sg-label">카카오맵 장소 URL (직접 지정할 때만)</div>'
    +'<input id="obKakaoUrl" maxlength="500" placeholder="비워두면 이름과 좌표로 자동 연결" value="'+pmEsc(kakaoUrl)+'">'
    +(kakaoAuto?'<div style="margin:-5px 0 10px;color:#60747c;font-size:11.5px">'+kakaoAuto+'</div>':'')+'</div>'
    +'<div id="obTrailRow"'+(ty==='육로'?'':' hidden')+'><div class="sg-label">육로 경로 GPX</div><input type="file" accept=".gpx,application/gpx+xml" onchange="readObstacleTrail(this.files[0])"><select id="obTrailEntry" hidden onchange="selectObstacleTrail(this.value)"></select><div id="obTrailStatus">'+(_obTrailGeometry?'현재 경로 '+_walkingDistance(_obTrailGeometry).toFixed(2)+' km':'')+'</div></div>'
    +'<div class="sg-label">메모 (선택)</div>'
    +'<textarea id="obNote" rows="2" placeholder="예: 우안 하선 후 30m 우회. 수위 높을 때 위험" maxlength="200">'+pmEsc(note)+'</textarea>'
    +'<button class="sg-submit" id="obSave">'+(mode==='edit'?'수정 완료':'추가')+'</button><div id="obMsg"></div>';
  document.getElementById('obsModal').classList.add('open');
  document.getElementById('obSave').onclick=doSaveObs; }
async function doSaveObs(){ if(!isAdmin()||!_obLL) return;
  const type=_obType(), note=(document.getElementById('obNote').value||'').trim().slice(0,200);
  const nmEl=document.getElementById('obName'); const name=(_obHasName(type)&&nmEl)?(nmEl.value||'').trim().slice(0,40):'';
  const msg=document.getElementById('obMsg'); msg.style.color='#888'; msg.textContent='저장 중…';
  const kuEl=document.getElementById('obKakaoUrl'), kuRaw=(_obHasKakao(type)&&kuEl)?(kuEl.value||'').trim():'', kakaoUrl=_obKakaoUrl(kuRaw);
  if(kuRaw&&!kakaoUrl){ msg.style.color='#c0392b'; msg.textContent='카카오맵 장소 링크를 확인하세요'; return; }
  if(type==='육로'&&!_obTrailGeometry){msg.style.color='#c0392b';msg.textContent='육로 GPX 경로를 입력해 주세요.';return;}
  const base=WORKER_URL.replace(/\/+$/,'')+'/obstacle';
  try{ let body;
    if(_obMode==='edit'&&_obCur){ body={action:'edit',adminKey:adminKey(),obsId:_obCur.id,type:type,note:note,name:name,kakaoUrl:kakaoUrl}; }
    else { body={action:'add',adminKey:adminKey(),lat:_obLL.lat,lng:_obLL.lng,type:type,note:note,name:name,kakaoUrl:kakaoUrl}; }
    body.lat=_obLL.lat;body.lng=_obLL.lng;
    if(type==='육로'){body.geometry=_obTrailGeometry;const center=L.geoJSON(_obTrailGeometry).getBounds().getCenter();body.lat=center.lat;body.lng=center.lng;}
    const r=await fetch(base,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.ok){ const d=await r.json().catch(function(){return {};}); gaEvent('obstacle_'+_obMode); closeObsModal();
      const saved=(d&&d.obstacle)||{id:Date.now(),lat:_obLL.lat,lng:_obLL.lng,type:type,note:note,name:name,kakaoUrl:kakaoUrl};
      if(_obMode==='edit'&&_obCur){ if(_obCur._m){if(_obCur.type==='육로')walkingTrailLayer.removeLayer(_obCur._m);else obstacleLayer.removeLayer(_obCur._m);} renderObstacle(Object.assign({},_obCur,saved,{_m:null})); }
      else renderObstacle(saved);
      map.closePopup();
      if(type==='식당/카페'&&!kuRaw) _obToast(saved.kakaoUrl?'카카오맵 '+(saved.kakaoPlaceName||name)+' 자동 연결 완료':'일치 장소가 없어 좌표 링크로 연결했어요');
    } else { msg.style.color='#c0392b'; msg.textContent=(r.status===403?'관리자 권한 확인 필요':'저장 실패'); }
  }catch(e){ msg.style.color='#c0392b'; msg.textContent='오류'; } }
function editObstacle(id){ const o=_obstacles[id]; if(o) openObsModal('edit',o); }
function moveObstacle(id){ if(!isAdmin()) return; const o=_obstacles[id]; if(!o||!o._m) return; const m=o._m; map.closePopup();
  if(m.dragging) m.dragging.enable(); m._preLL=m.getLatLng(); measHint('📍 지형지물을 끌어 옮긴 뒤 손을 떼세요');
  m.once('dragend',function(){ const ll=m.getLatLng(); if(m.dragging) m.dragging.disable(); measHint(false);
    if(confirm('이 위치로 이동시킬까요?')){ saveObstacleMove(id, ll.lat, ll.lng, m); } else if(m._preLL){ m.setLatLng(m._preLL); } }); }
async function saveObstacleMove(id, lat, lng, m){ if(!isAdmin()) return; const o=_obstacles[id]; if(!o) return;
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/obstacle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'edit',adminKey:adminKey(),obsId:id,type:o.type,note:o.note||'',name:o.name||'',lat:lat,lng:lng})});
    if(r.ok){ o.lat=lat; o.lng=lng; gaEvent('obstacle_move'); } else { if(m._preLL) m.setLatLng(m._preLL); alert('이동 실패(권한 확인)'); } }
  catch(e){ if(m._preLL) m.setLatLng(m._preLL); alert('오류'); } }
async function deleteObstacle(id){ if(!isAdmin()) return; if(!confirm('이 지형지물을 삭제할까요?')) return;
  const o=_obstacles[id];
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/obstacle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'delete',adminKey:adminKey(),obsId:id})});
    if(r.ok){ if(o&&o._m){if(o.type==='육로')walkingTrailLayer.removeLayer(o._m);else obstacleLayer.removeLayer(o._m);} delete _obstacles[id]; map.closePopup(); } }catch(e){} }
async function loadComments(){ if(!WORKER_URL||!_pmSlug) return;
  try{ const u=getUser(),headers=u&&u.uid&&u.tok?{'X-User-Id':u.uid,'X-Auth-Token':u.tok}:{};
    const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/comments?place='+encodeURIComponent(_pmSlug),{cache:'no-store',headers:headers}); renderComments(await r.json()); }
  catch(e){ renderComments({}); document.getElementById('pmCmts').innerHTML='<div class="pm-empty">코멘트를 불러오지 못했어요(잠시 후 다시)</div>'; } }
let _pmCommentRows=new Map();
function fiveStars(value,label){ const filled=Math.max(0,Math.min(5,Math.round(Number(value)||0)));
  return '<span class="rating-stars" role="img" aria-label="'+label+'"><span class="filled">'+'★'.repeat(filled)+'</span><span class="empty">'+'☆'.repeat(5-filled)+'</span></span>'; }
function renderComments(d){ d=d||{}; let ah='';
  if(d.admin) ah+='<div class="pm-adminbox"><b>📌 관리자</b><div>'+linkify(d.admin)+'</div></div>';
  if(isAdmin()) ah+='<button class="pm-admedit" onclick="editAdminComment()">관리자 코멘트 '+(d.admin?'수정':'작성')+'</button>';
  document.getElementById('pmAdmin').innerHTML=ah; window._pmAdminCur=d.admin||'';
  const list=d.list||[]; _pmCommentRows=new Map(list.map(function(c){return [Number(c.id),c];})); document.getElementById('pmCnt').textContent='('+list.length+')';
  document.getElementById('pmCmts').innerHTML = list.length? list.slice().reverse().map(function(c){
    const stars=(c.stars>=1&&c.stars<=5)?' <span class="pm-cmt-stars">'+fiveStars(c.stars,'별점 '+c.stars+'점 / 5점')+'</span>':'';
    const tm=c.t?' <span class="pm-cmt-t">'+_cmtTime(c.t)+(c.editedAt?' · 수정됨':'')+'</span>':'';
    const im=c.img?'<div class="pm-cmt-img"><img src="'+imgUrl(c.img)+'" loading="lazy" onclick="openImg(\''+c.img+'\')"></div>':'';
    const adm=isAdmin()||c.mine?'<span class="pm-cmt-adm"><button type="button" style="color:#1565c0" onclick="editCmt('+c.id+')">수정</button><button type="button" style="color:#c62828" onclick="delCmt('+c.id+')">삭제</button></span>':'';
    return '<div class="pm-cmt"><div class="pm-cmt-h">'+adm+'<b>'+pmEsc(c.nick||'익명')+'</b>'+stars+tm+'</div>'
      +(c.text?'<div class="pm-cmt-b">'+linkify(c.text)+'</div>':'')+im+'</div>';
  }).join('') : '<div class="pm-empty">첫 코멘트를 남겨보세요</div>';
}
async function delCmt(cid){ const c=_pmCommentRows.get(Number(cid)),u=getUser(); if(!c||!(isAdmin()||c.mine)) return; if(!confirm('이 코멘트(첨부 사진 포함)를 삭제할까요?')) return;
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/comments',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({action:'cmtdel',adminKey:isAdmin()?adminKey():'',id:u&&u.uid,tok:u&&u.tok,place:_pmSlug,cid:cid,rev:c.rev||1})});
    if(r.ok){ const d=await r.json().catch(function(){return {};}); if(d.comments) renderComments(d.comments); else loadComments(); fetchRate((getUser()||{}).uid); }
    else if(r.status===409){alert('다른 변경이 먼저 반영됐습니다. 코멘트를 새로 불러옵니다.');loadComments();}
    else alert('삭제할 수 없습니다. 다시 로그인하거나 권한을 확인해 주세요.'); }catch(e){alert('삭제 중 오류가 발생했습니다.');} }
async function editCmt(cid){ const c=_pmCommentRows.get(Number(cid)),u=getUser(); if(!c||!(isAdmin()||c.mine)) return; const nt=prompt('코멘트 수정',c.text||''); if(nt===null||nt.trim()===(c.text||'')) return;
  const limit=_pmKind==='c'?500:100; if(nt.trim().length>limit){ alert('코멘트는 최대 '+limit+'자까지 입력할 수 있습니다.'); return; }
  try{ const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/comments',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({action:'cmtedit',adminKey:isAdmin()?adminKey():'',id:u&&u.uid,tok:u&&u.tok,place:_pmSlug,cid:cid,rev:c.rev||1,text:nt.trim()})});
    if(r.ok){ const d=await r.json().catch(function(){return {};}); if(d.comments) renderComments(d.comments); else loadComments(); }
    else if(r.status===409){alert('다른 변경이 먼저 반영됐습니다. 코멘트를 새로 불러옵니다.');loadComments();}
    else alert('수정할 수 없습니다. 다시 로그인하거나 권한을 확인해 주세요.'); }catch(e){alert('수정 중 오류가 발생했습니다.');} }
function _cmtTime(t){ if(!t) return ''; const d=new Date(t), p=function(v){return String(v).padStart(2,'0');}; return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+' '+p(d.getHours())+':'+p(d.getMinutes()); }
let _pmPhotoFile=null;
function _setPhotoPrev(){ const el=document.getElementById('pmPhotoPrev'); const btn=document.getElementById('pmPhotoBtn'); if(!el) return;
  if(_pmPhotoFile){ const u=URL.createObjectURL(_pmPhotoFile);
    el.innerHTML='<span class="pm-prev"><img src="'+u+'"><a onclick="_clearPhoto()">✕</a> 사진 1장</span>'; if(btn) btn.classList.add('on'); }
  else { el.innerHTML=''; if(btn) btn.classList.remove('on'); } }
function _clearPhoto(){ _pmPhotoFile=null; const f=document.getElementById('pmPhoto'); if(f) f.value=''; _setPhotoPrev(); }
async function submitComment(){ const u=getUser(); if(!u||!u.uid){ alert('로그인 후 이용하세요'); return; }
  const commentSlug=_pmSlug;
  const inp=document.getElementById('pmInput'); const t=(inp.value||'').trim();
  if(!t && !_pmPhotoFile){ return; }
  const msg=document.getElementById('pmMsg'); msg.textContent=_pmPhotoFile?'사진 올리는 중…':'등록 중…';
  const body={place:commentSlug,name:(_pmPlace||{}).name||'',id:u.uid,tok:u.tok||'',nick:u.nick||'',text:t};
  if(_composeStars>=1) body.stars=_composeStars;
  try{
    if(_pmPhotoFile){ body.img=await uploadImg(_pmPhotoFile); }
    msg.textContent='등록 중…';
    const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/comments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.ok){ const d=await r.json().catch(function(){return {};}); inp.value=''; _clearPhoto(); msg.textContent=''; gaEvent('comment_add',{stars:_composeStars||0,photo:body.img?1:0});
      if(_pmSlug===commentSlug&&d.comments) renderComments(d.comments); else if(_pmSlug===commentSlug) loadComments(); fetchRate(u.uid); }
    else if(r.status===401){ msg.textContent='보안 강화 — 로그아웃 후 다시 로그인해 주세요'; }
    else msg.textContent='등록 실패'; }
  catch(e){ msg.textContent=(typeof e==='string'?e:'오류'); } }
function editAdminComment(){ if(!isAdmin()) return; const u=getUser();
  const t=prompt('관리자 코멘트 (이 장소 설명)', window._pmAdminCur||''); if(t===null) return;
  fetch(WORKER_URL.replace(/\/+$/,'')+'/comments',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({place:_pmSlug,name:(_pmPlace||{}).name||'',id:u.uid,adminKey:adminKey(),nick:u.nick||'',admin:true,text:t.slice(0,300)})})
    .then(async function(r){ if(r.ok){ const d=await r.json().catch(function(){return {};}); if(d.comments) renderComments(d.comments); else loadComments(); } }).catch(function(){}); }
(function(){ const s=document.getElementById('pmSend'); if(s) s.onclick=submitComment;
  const i=document.getElementById('pmInput'); if(i) i.addEventListener('keydown',function(e){ if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){ e.preventDefault(); submitComment(); } });
  const ph=document.getElementById('pmPhoto'); if(ph) ph.addEventListener('change',function(){ const f=this.files&&this.files[0];
    if(f && f.type.indexOf('image')===0){ _pmPhotoFile=f; } else { _pmPhotoFile=null; } _setPhotoPrev(); }); })();

// ---- 카누 점: 명소(핑크) vs 런칭/랜딩(파랑) ----
const SPOTS=['마이카누','라온카누','캐나디언카누클럽','장자늪카누체험장','올리버보트','카페벌곡'];
function isSpot(nm){ nm=(nm||'').replace(/\s/g,''); return SPOTS.some(function(s){ return nm.indexOf(s.replace(/\s/g,''))>=0; }); }
function ptPopup(f){ const p=f.properties, c=f.geometry.coordinates;
  let h='<b>'+(p.name||'(이름없음)')+'</b>'; if(p.memo) h+='<br>'+p.memo;
  h+=extLinks(c[1],c[0],p.name,!!p.rv); return h; }
const CANOE_SVG='<svg viewBox="0 0 64 40"><path d="M2 20C2 13 16 10 32 10C48 10 62 13 62 20C62 27 48 30 32 30C16 30 2 27 2 20Z" fill="#fff"/><path d="M9.5 20C9.5 15.7 19.5 13.8 32 13.8C44.5 13.8 54.5 15.7 54.5 20C54.5 24.3 44.5 26.2 32 26.2C19.5 26.2 9.5 24.3 9.5 20Z" fill="#cfe3f5"/><path d="M23 15.5V24.5M41 15.5V24.5" stroke="#5a9bd4" stroke-width="2.2" stroke-linecap="round"/></svg>';
const WOODEN_CANOE_SVG='<svg viewBox="0 0 42 86" aria-label="위에서 본 우든카누"><path d="M21 2C11 9 5 24 5 43s6 34 16 41c10-7 16-22 16-41S31 9 21 2Z" fill="#58341f" stroke="#fff6e3" stroke-width="2"/><path d="M21 7C14 15 9 28 9 43s5 28 12 36c7-8 12-21 12-36S28 15 21 7Z" fill="#d9a15b"/><path d="M14 16Q19 29 19 43T14 70M28 16Q23 29 23 43T28 70M21 8V78" fill="none" stroke="#f4d397" stroke-width="1.2" opacity=".85"/><path d="M11 28H31M10 43H32M11 58H31" stroke="#4c2d1b" stroke-width="3" stroke-linecap="round"/><rect x="15" y="32" width="12" height="5" rx="1" fill="#6d4024"/><rect x="15" y="49" width="12" height="5" rx="1" fill="#6d4024"/></svg>';
const MODEL_Y_SVG='<svg viewBox="0 0 52 82" aria-label="위에서 본 Tesla Model Y"><rect x="2" y="18" width="5" height="18" rx="2.5" fill="#172a36"/><rect x="45" y="18" width="5" height="18" rx="2.5" fill="#172a36"/><rect x="2" y="49" width="5" height="17" rx="2.5" fill="#172a36"/><rect x="45" y="49" width="5" height="17" rx="2.5" fill="#172a36"/><path d="M26 2C15 2 10 8 8 17L6 31v24l3 17c1 5 7 8 17 8s16-3 17-8l3-17V31l-2-14C42 8 37 2 26 2Z" fill="#f8fbfd" stroke="#17384b" stroke-width="2"/><path d="M15 18Q26 10 37 18L40 31H12Z" fill="#243f50"/><path d="M12 35H40V56H12Z" fill="#9dc9dc"/><path d="M14 59H38L36 70Q26 74 16 70Z" fill="#314d5c"/><path d="M11 14Q26 7 41 14" fill="none" stroke="#a8e2ff" stroke-width="2.5" stroke-linecap="round"/><path d="M13 73Q26 77 39 73" fill="none" stroke="#ef5350" stroke-width="2.5" stroke-linecap="round"/><path d="M8 30L3 26M44 30L49 26" stroke="#f8fbfd" stroke-width="3" stroke-linecap="round"/></svg>';
const PERSON_SVG='<svg viewBox="0 0 40 48" aria-label="위에서 본 보행자, 위쪽이 진행방향"><path d="M12 31L10 41M28 31L30 41" stroke="#fff" stroke-width="8" stroke-linecap="round"/><path d="M12 31L10 41M28 31L30 41" stroke="#314b5b" stroke-width="4" stroke-linecap="round"/><path d="M9 22Q4 24 5 33M31 22Q36 24 35 33" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"/><path d="M9 22Q4 24 5 33M31 22Q36 24 35 33" fill="none" stroke="#314b5b" stroke-width="3" stroke-linecap="round"/><ellipse cx="20" cy="27" rx="12" ry="9" fill="#1976d2" stroke="#fff" stroke-width="2"/><circle cx="20" cy="17" r="8" fill="#ffd2a6" stroke="#314b5b" stroke-width="1.5"/><path d="M17 10L20 5L23 10" fill="#ffd2a6" stroke="#314b5b" stroke-width="1.5" stroke-linejoin="round"/><path d="M13 18Q20 24 27 18" fill="none" stroke="#314b5b" stroke-width="3" stroke-linecap="round"/></svg>';
const CANDIDATE_SVG='<svg viewBox="0 0 64 40"><path d="M2 20C2 13 16 10 32 10C48 10 62 13 62 20C62 27 48 30 32 30C16 30 2 27 2 20Z" fill="#fff"/><path d="M9.5 20C9.5 15.7 19.5 13.8 32 13.8C44.5 13.8 54.5 15.7 54.5 20C54.5 24.3 44.5 26.2 32 26.2C19.5 26.2 9.5 24.3 9.5 20Z" fill="#fff3e0"/><path d="M23 15.5V24.5M41 15.5V24.5" stroke="#ef6c00" stroke-width="2.2" stroke-linecap="round"/></svg>';
function canoeSvg(kind){ return kind==='candidate'?CANDIDATE_SVG:CANOE_SVG; }
function canoeIcon(kind){ kind=kind||'canoe'; return L.divIcon({className:'canoe-pin'+(kind==='candidate'?' candidate':''),html:'<span class="canoe-pin-in'+(kind==='candidate'?' candidate':'')+'">'+canoeSvg(kind)+'</span>',iconSize:[26,26],iconAnchor:[13,13]}); }
const WRECK_SVG='<svg viewBox="0 0 48 48"><path d="M0 27q6-4 12 0t12 0 12 0 12 0V48H0Z" fill="#4aa3e0"/><circle cx="11" cy="19" r="3.7" fill="#ffd2a6"/><path d="M7.5 23 L4 18 M14.5 23 L18 18" stroke="#ffd2a6" stroke-width="2.6" stroke-linecap="round"/><g transform="rotate(-20 30 27)"><path d="M16 25Q31 17 44 25Q41 31 30 32Q19 31 16 25Z" fill="#fff"/><path d="M20 25Q31 20 40 25" fill="none" stroke="#bcd6ea" stroke-width="1.4"/></g><path d="M0 31q6-4 12 0t12 0 12 0 12 0V48H0Z" fill="#2f80c9"/></svg>';
function wreckIcon(){ return L.divIcon({className:'wreck-pin',html:'<span class="wreck-in">'+WRECK_SVG+'</span>',iconSize:[34,34],iconAnchor:[17,17]}); }
function isWreck(nm){ return (nm||'').replace(/\s/g,'').indexOf('번버리')>=0; }
const BEAVERTAIL_PADDLE_SVG='<svg viewBox="0 0 32 32" aria-hidden="true"><g transform="rotate(-34 16 16)"><path d="M15.05 4.2h1.9c.65 0 1.18.53 1.18 1.18v13.1c0 .65-.53 1.18-1.18 1.18h-1.9c-.65 0-1.18-.53-1.18-1.18V5.38c0-.65.53-1.18 1.18-1.18Z" fill="#8d5a2b"/><path d="M16 1.75c1.95 0 3.85 1.06 3.85 2.42 0 .62-.38 1.16-.99 1.55-.78.5-1.8.75-2.86.75s-2.08-.25-2.86-.75c-.61-.39-.99-.93-.99-1.55 0-1.36 1.9-2.42 3.85-2.42Z" fill="#8d5a2b"/><path d="M16 18.35c-4.15 0-7.25 2.18-7.25 5.88 0 2.34 1.22 4.78 3.2 5.86 1.17.64 2.62.96 4.05.96s2.88-.32 4.05-.96c1.98-1.08 3.2-3.52 3.2-5.86 0-3.7-3.1-5.88-7.25-5.88Z" fill="#f7f1df"/><path d="M16 18.35c-3.1 0-5.55 1.74-5.55 4.84 0 2 .87 4.08 2.35 5 .92.57 2.06.86 3.2.86s2.28-.29 3.2-.86c1.48-.92 2.35-3 2.35-5 0-3.1-2.45-4.84-5.55-4.84Z" fill="#c77b32"/><path d="M13.3 19.25c.55 2.9.48 6.02-.2 8.86M16 18.75v10.45M18.7 19.25c-.55 2.9-.48 6.02.2 8.86" fill="none" stroke="#e2ad6b" stroke-width=".75" stroke-linecap="round" opacity=".9"/></g></svg>';
function beavertailPaddleIcon(){ return L.divIcon({className:'spot-pin',html:'<span class="spot-pin-in">'+BEAVERTAIL_PADDLE_SVG+'</span>',iconSize:[30,30],iconAnchor:[15,15]}); }
// 줌아웃: 작은 점 / 줌인(>=Z_ICON): 아이콘
const Z_ICON=12;
function dotIcon(kind){ const c=kind==='spot'?'dot-spot':kind==='wreck'?'dot-wreck':(kind==='candidate'?'dot-candidate':'dot-canoe'); return L.divIcon({className:'dotpin '+c,html:'',iconSize:[10,10],iconAnchor:[5,5]}); }
function fullIcon(kind){ return kind==='spot'?beavertailPaddleIcon():kind==='wreck'?wreckIcon():canoeIcon(kind); }
function _placePane(kind){ return (kind==='canoe'||kind==='candidate')?'launchPane':'markerPane'; }
function makeMarker(ll,kind){ const dot=map.getZoom()<Z_ICON; const m=L.marker(ll,{icon:dot?dotIcon(kind):fullIcon(kind),pane:_placePane(kind),zIndexOffset:(kind==='canoe'||kind==='candidate')?1000:0}); m._kind=kind; m._isDot=dot; return m; }
const _placeMarkerById={};   // id -> {m, cat:'spot'|'canoe', name}
function _measPickPoint(ll, label){
  const pt=L.latLng(+ll.lat, +ll.lng);
  pt._measLabel=(label||'').trim();
  _measQueue.push({pt:pt, mode:measMode});
  L.circleMarker(pt,{radius:5,color:'#bf360c',fillColor:'#ff7043',fillOpacity:1}).addTo(measDraft);
  measHint(label?'📍 '+label+' 선택됨 · 계속 아이콘이나 지도를 탭하세요':'');
  _runMeasQueue();
}
function _bindPlaceClick(m, getPlace, label){
  m.on('click',function(e){
    if(measureMode){
      if(e&&e.originalEvent) L.DomEvent.stopPropagation(e.originalEvent);
      _measPickPoint(m.getLatLng(), typeof label==='function'?label():(label||'장소'));
      return;
    }
    openPlaceModal(getPlace());
  });
}
const famousLayer = L.layerGroup().addTo(map);
const canoeLayer = L.layerGroup().addTo(map);
// 카테고리 오버라이드(관리자가 바꾼 분류) — KV에서 로드해 적용
function setPlaceKind(id, cat, save){
  const e=_placeMarkerById[id]; if(!e || (cat!=='spot'&&cat!=='canoe'&&cat!=='candidate')) return;
  if(cat==='candidate' && !isAdmin()){
    if(e.m){ (e.cat==='spot'?famousLayer:canoeLayer).removeLayer(e.m); }
    e.cat=cat;
    return;
  }
  if(e.cat!==cat){
    (e.cat==='spot'?famousLayer:canoeLayer).removeLayer(e.m);
    const ik=(cat==='spot')?'spot':(cat==='candidate'?'candidate':(isWreck(e.name)?'wreck':'canoe'));
    e.m._kind=ik; e.m.options.pane=_placePane(ik); e.m.options.zIndexOffset=(ik==='canoe'||ik==='candidate')?1000:0; const dot=map.getZoom()<Z_ICON; e.m._isDot=dot; e.m.setIcon(dot?dotIcon(ik):fullIcon(ik));
    (cat==='spot'?famousLayer:canoeLayer).addLayer(e.m); e.cat=cat;
  }
  const catLabel=cat==='spot'?'명소':(cat==='candidate'?'런칭/랜딩 후보지':'런칭/랜딩');
  if(e.rec)e.rec.cat=catLabel;
  if(e.f)e.f.properties.cat=cat;
  if(_pmPlace&&String(_pmPlace.id)===String(id))_pmPlace.cat=catLabel;
  if(save){
    fetch(fapi('/placeover'),{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({adminKey:adminKey(),id:String(id),cat:cat})})
      .then(function(r){if(!r.ok)throw new Error(String(r.status));_placeOver[id]=Object.assign({},_placeOver[id]||{},{cat:cat});gaEvent('placecat',{cat:cat});})
      .catch(function(){alert('분류 저장에 실패했습니다. 관리자 권한을 다시 확인해 주세요.');reloadSecurePlaces();});
  }
}
// ---- 통합 장소 오버라이드(placeover): 임베드 점 수정/삭제/분류 + 신규 점 ----
function renderNewPlace(id,o){ if(_placeMarkerById[id]||o.del||o.lat==null) return;
  const k=(o.cat==='spot'||o.cat==='명소')?'spot':(o.cat==='candidate'?'candidate':'canoe');
  if(k==='candidate' && !isAdmin()) return;
  const rec={id:id,name:o.name||'',memo:o.memo||'',lat:o.lat,lng:o.lng,cat:(k==='spot'?'명소':(k==='candidate'?'런칭/랜딩 후보지':'런칭/랜딩')),_new:true};
  const m=makeMarker([o.lat,o.lng],k); _bindPlaceClick(m,function(){return rec;},function(){return rec.name||'장소';}); m.addTo(k==='spot'?famousLayer:canoeLayer);
  _favReg(placeSlug(o.lat,o.lng),m,null);
  _placeMarkerById[id]={m:m,cat:k,name:o.name||'',rec:rec}; _kvPlaces.push(rec); }
function applyPlaceOver(){ Object.keys(_placeOver).forEach(function(id){ const o=_placeOver[id]; const e=_placeMarkerById[id];
  if(!e){ if(o.new) renderNewPlace(id,o); return; }
  if(o.del){ (e.cat==='spot'?famousLayer:canoeLayer).removeLayer(e.m); e.deleted=true; return; }
  if(o.cat){ setPlaceKind(id,o.cat,false); }
  if(o.lat!=null&&o.lng!=null){ e.m.setLatLng([o.lat,o.lng]); if(e.f) e.f.geometry.coordinates=[o.lng,o.lat]; if(e.rec){ e.rec.lat=o.lat; e.rec.lng=o.lng; } } }); }
// ---- 관리자: "위치 이동" 버튼 → 해당 마커만 드래그 → dragend에 좌표 저장 + 데이터 이관 ----
function movePlace(){ if(!isAdmin()||!_pmPlace||_pmPlace.id==null) return;
  const id=_pmPlace.id, e=_placeMarkerById[id]; if(!e||!e.m){ alert('지도에서 이 마커를 찾을 수 없어요'); return; }
  const m=e.m, fromSlug=placeSlug(_pmPlace.lat,_pmPlace.lng);
  closePlaceModal();
  if(m.dragging){ m.dragging.enable(); } m._preLL=m.getLatLng();
  measHint('📍 아이콘을 끌어 위치를 옮긴 뒤 손을 떼세요(취소하려면 제자리)');
  m.once('dragend',function(){ const ll=m.getLatLng(); if(m.dragging) m.dragging.disable(); measHint(false);
    if(confirm('이 위치로 이동시킬까요?\n(코멘트·별점·즐겨찾기도 함께 이동됩니다)')){ savePlaceMove(id, ll.lat, ll.lng, m, fromSlug); }
    else if(m._preLL){ m.setLatLng(m._preLL); } }); }
async function savePlaceMove(id, lat, lng, m, fromSlug){ if(!isAdmin()) return;
  const toSlug=placeSlug(lat,lng);
  try{ const r=await fetch(fapi('/placeover'),{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({adminKey:adminKey(),id:String(id),lat:lat,lng:lng,mvFrom:fromSlug,mvTo:toSlug})});
    if(r.ok){ _placeOver[id]=Object.assign({},_placeOver[id]||{},{lat:lat,lng:lng});
      const e=_placeMarkerById[id]; if(e){ if(e.f) e.f.geometry.coordinates=[lng,lat]; if(e.rec){ e.rec.lat=lat; e.rec.lng=lng; } }
      gaEvent('place_move'); alert('위치 이동 완료 — 코멘트·별점·즐겨찾기도 함께 이동됐어요'); }
    else { if(m&&m._preLL) m.setLatLng(m._preLL); alert('이동 실패(권한 확인)'); } }
  catch(e){ if(m&&m._preLL) m.setLatLng(m._preLL); alert('오류'); } }
function applyZoomIcons(){ const dot=map.getZoom()<Z_ICON; const f=function(m){ if(!m._kind||m._isDot===dot) return; m._isDot=dot; m.setIcon(dot?dotIcon(m._kind):fullIcon(m._kind)); };
  famousLayer.eachLayer(f); canoeLayer.eachLayer(f); }
map.on('zoomend', applyZoomIcons);
// 장소 마커 parent 연결(즐겨찾기 필터용)
Object.keys(_favLayerIdx).forEach(function(t){ _favLayerIdx[t].forEach(function(e){
  if(!e.parent){ e.parent = famousLayer.hasLayer(e.l)?famousLayer:(canoeLayer.hasLayer(e.l)?canoeLayer:e.parent); } }); });

// ==== 별점 + 즐겨찾기 + 마이페이지 ====
let _pmTarget=null,_pmKind='p',_pmName='',_pmLL=null;
function fapi(p){ return WORKER_URL.replace(/\/+$/,'')+p; }
function courseReadUrl(path){
  let v=''; try{ v=localStorage.getItem('mc_course_v')||''; }catch(e){}
  return fapi(path)+(v?(path.indexOf('?')>=0?'&':'?')+'_v='+encodeURIComponent(v):'');
}
function bumpCourseVersion(){
  try{ localStorage.setItem('mc_course_v',String(Date.now())); }catch(e){}
}
// ---- 이미지: 클라 압축 → 업로드 → /img 서빙 ----
function imgUrl(key){ return WORKER_URL.replace(/\/+$/,'')+'/img?k='+encodeURIComponent(key); }
function _compressImg(file, maxDim, q){ return new Promise(function(resolve,reject){
  const img=new Image(), url=URL.createObjectURL(file);
  img.onload=function(){ URL.revokeObjectURL(url);
    let w=img.width,h=img.height; const s=Math.min(1,(maxDim||1280)/Math.max(w,h));
    w=Math.round(w*s); h=Math.round(h*s);
    const cv=document.createElement('canvas'); cv.width=w; cv.height=h;
    cv.getContext('2d').drawImage(img,0,0,w,h);
    resolve(cv.toDataURL('image/jpeg', q||0.7)); };
  img.onerror=function(){ URL.revokeObjectURL(url); reject('이미지를 읽지 못했어요'); };
  img.src=url; }); }
async function uploadImg(file){ const u=getUser(); if(!u||!u.uid) throw '로그인 필요';
  const dataUrl=await _compressImg(file,1280,0.7);
  const r=await fetch(fapi('/upload'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:u.uid,tok:u.tok||'',img:dataUrl})});
  if(!r.ok){ throw (r.status===413?'사진 용량이 커요(다시 시도)':r.status===401?'재로그인이 필요해요':'업로드 실패'); }
  return (await r.json()).key; }
function openImg(key){ let o=document.getElementById('imgLightbox');
  if(!o){ o=document.createElement('div'); o.id='imgLightbox'; o.onclick=function(){ o.style.display='none'; }; document.body.appendChild(o); }
  o.innerHTML='<img src="'+imgUrl(key)+'">'; o.style.display='flex'; }
function loadFavs(){ const u=getUser(); if(!u||!u.uid){ _favLoaded=true; return Promise.resolve(); }
  return fetch(fapi('/fav?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''))).then(function(r){return r.json();})
    .then(function(list){ _favList=list||[]; _favSet=new Set(_favList.map(function(x){return x.t;})); _favLoaded=true;
      if(_favOnly) applyFavFilter(); _maybeSyncAdminCourseFavs(); })
    .catch(function(){ _favLoaded=true; });
}
function applyFavFilter(){
  Object.keys(_favLayerIdx).forEach(function(t){
    const keep=!_favOnly || _favSet.has(t) || _ownedCourseTargets.has(t);
    _favLayerIdx[t].forEach(function(e){ if(!e.parent) return;
      if(keep){ if(!e.parent.hasLayer(e.l)) e.parent.addLayer(e.l); }
      else { if(e.parent.hasLayer(e.l)) e.parent.removeLayer(e.l); } });
  });
  _scheduleCourseStripes();
}
function setFavOnly(on){ _favOnly=!!on; try{ localStorage.setItem('mc_favonly',_favOnly?'1':'0'); }catch(e){} applyFavFilter(); }
// 별점/하트 줄 — 장소·코스 모달 공용
function renderPmCat(pl){   // 관리자 전용: 장소 분류(명소/런칭·랜딩) 토글
  const el=document.getElementById('pmCat'); if(!el) return;
  if(!isAdmin() || pl.id==null || !_placeMarkerById[pl.id]){ el.innerHTML=''; return; }
  const cur=_placeMarkerById[pl.id].cat;
  el.innerHTML='<span class="pm-catlbl">분류(관리자)</span>'
    +'<a data-k="spot" class="pm-cat'+(cur==='spot'?' on':'')+'">📍 카누명소</a>'
    +'<a data-k="canoe" class="pm-cat'+(cur==='canoe'?' on':'')+'">🛶 런칭/랜딩</a>'
    +'<a data-k="candidate" class="pm-cat'+(cur==='candidate'?' on':'')+'">🟠 후보지</a>';
  el.querySelectorAll('a').forEach(function(a){ a.onclick=function(){ const k=a.getAttribute('data-k');
    setPlaceKind(pl.id,k,true);
    el.querySelectorAll('a').forEach(function(x){ x.classList.toggle('on',x===a); }); }; });
}
let _composeStars=0;   // 코멘트 작성란에서 고른 별점
function renderRateRow(){
  const el=document.getElementById('pmRate'); if(!el||!_pmTarget) return;
  const u=getUser(), heart=_favSet.has(_pmTarget);
  el.innerHTML='<span id="rateAvg" class="rate-avg">'+fiveStars(0,'평균 별점 없음')+' -</span>'
    +'<button id="favBtn" class="fav-btn'+(heart?' on':'')+'">'+(heart?'♥ 즐겨찾기':'♡ 즐겨찾기')+'</button>';
  document.getElementById('favBtn').onclick=toggleFav;
  // 작성란 별점(인터랙티브) — 내 기존 별점 프리필
  _composeStars=0;
  const st=document.getElementById('pmStars');
  if(st){ st.innerHTML=[1,2,3,4,5].map(function(i){return '<a data-s="'+i+'">☆</a>';}).join('');
    st.querySelectorAll('a').forEach(function(a){ a.onclick=function(){ if(!u||!u.uid){ alert('로그인 후 이용하세요'); return; } _composeStars=+a.getAttribute('data-s'); _paintCompose(); }; }); }
  if(!u||!u.uid){ fetchRate(0); } else fetchRate(u.uid);
}
function _paintCompose(){ const st=document.getElementById('pmStars'); if(st) st.querySelectorAll('a').forEach(function(a,i){ a.textContent=(i<_composeStars)?'★':'☆'; a.classList.toggle('on',i<_composeStars); }); }
function _paintStars(avg,n,my){
  const av=document.getElementById('rateAvg'); if(av){ const value=n?Number(avg):0;
    av.innerHTML=fiveStars(value,n?'평균 별점 '+value.toFixed(1)+'점 / 5점':'평균 별점 없음')+' '+(n?value.toFixed(1):'-')+' <small>('+n+')</small>'; }
  if(my && !_composeStars){ _composeStars=my; _paintCompose(); }   // 내 기존 별점을 작성란에 반영
}
function fetchRate(uid){
  fetch(fapi('/rate?targets='+encodeURIComponent(_pmTarget)+(uid?'&uid='+encodeURIComponent(uid)+'&tok='+encodeURIComponent((getUser()||{}).tok||''):'')))
    .then(function(r){return r.json();}).then(function(d){ const x=d&&d[_pmTarget]; if(x) _paintStars(x.avg,x.n,x.my||0); }).catch(function(){});
}
function setRate(stars){ const u=getUser(); if(!u||!u.uid) return;
  fetch(fapi('/rate'),{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({id:u.uid,tok:u.tok||'',target:_pmTarget,stars:stars})})
    .then(function(r){ if(r.status===401){ alert('보안 강화 — 로그아웃 후 다시 로그인해 주세요'); throw 0; } return r.json(); })
    .then(function(d){ if(d&&d.ok){ gaEvent('rate',{stars:stars}); _paintStars(d.avg,d.n,d.my); } }).catch(function(){});
}
function toggleFav(){ const u=getUser(); if(!u||!u.uid){ alert('로그인 후 이용하세요'); return; }
  const on=!_favSet.has(_pmTarget);
  fetch(fapi('/fav'),{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({id:u.uid,tok:u.tok||'',target:_pmTarget,on:on,name:_pmName,kind:_pmKind,lat:_pmLL?_pmLL[0]:null,lng:_pmLL?_pmLL[1]:null})})
    .then(function(r){ if(r.status===401){ alert('보안 강화 — 로그아웃 후 다시 로그인해 주세요'); throw 0; } if(!r.ok) throw 0;
      if(on){ _favSet.add(_pmTarget); _favList.unshift({t:_pmTarget,n:_pmName,k:_pmKind,lat:_pmLL?_pmLL[0]:null,lng:_pmLL?_pmLL[1]:null}); }
      else { _favSet.delete(_pmTarget); _favList=_favList.filter(function(x){return x.t!==_pmTarget;}); }
      gaEvent('fav_'+(on?'add':'del'));
      const b=document.getElementById('favBtn'); if(b){ b.classList.toggle('on',on); b.textContent=(on?'♥ 즐겨찾기':'♡ 즐겨찾기'); }
      if(_favOnly) applyFavFilter();
    }).catch(function(){ alert('저장 실패'); });
}
// 마이페이지
function syncMyPageViewport(viewport){
  const modal=document.getElementById('myModal');if(!modal||!modal.classList.contains('open'))return;
  if(window.matchMedia('(min-width:621px)').matches){modal.style.cssText='';return;}
  const vv=viewport||window.visualViewport;
  if(!vv)return;
  // iOS Safari에서는 고정 레이어의 기준과 실제 보이는 영역이 달라질 수 있다.
  modal.style.top=Math.round(vv.offsetTop||0)+'px';modal.style.left=Math.round(vv.offsetLeft||0)+'px';
  modal.style.width=Math.round(vv.width||window.innerWidth)+'px';modal.style.height=Math.round(vv.height||window.innerHeight)+'px';
  modal.style.right='auto';modal.style.bottom='auto';
}
if(window.visualViewport){window.visualViewport.addEventListener('resize',function(){syncMyPageViewport();});window.visualViewport.addEventListener('scroll',function(){syncMyPageViewport();});}
window.addEventListener('resize',function(){syncMyPageViewport();});
function closeMyPage(){ const modal=document.getElementById('myModal');modal.classList.remove('open');modal.style.cssText=''; }
function openMyPage(initialTab){ const u=getUser(); if(!u||!u.uid) return;
  document.getElementById('myModal').classList.add('open');
  syncMyPageViewport();
  const body=document.getElementById('myBody');
  async function loadMyCourses(){
    try{
      const r=await fetch(courseReadUrl('/courses?mine=1&uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||'')));
      return await r.json();
    }catch(e){ return []; }
  }
  async function loadMyTrips(){
    try{ const r=await fetch(fapi('/trips?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||'')));if(!r.ok)throw new Error('투어 기록을 불러오지 못했습니다.');state.tripError='';return await r.json(); }
    catch(e){state.tripError=e.message||'투어 기록을 불러오지 못했습니다.';return [];}
  }
  async function loadMyDiaries(){
    if(state.diaryLoading)return;
    state.diaryLoading=true;
    try{
      let cursor='',items=[],seen=new Set();
      do{
        const url=fapi('/diaries'+(cursor?'?cursor='+encodeURIComponent(cursor):''));
        const r=await fetch(url,{headers:{'X-User-Id':u.uid,'X-Auth-Token':u.tok||''},cache:'no-store'});
        if(!r.ok)throw new Error(r.status===401?'로그인이 만료되었습니다. 다시 로그인해 주세요.':'다이어리를 불러오지 못했습니다.');
        const data=await r.json();
        if(!Array.isArray(data.items))throw new Error('다이어리 목록 형식이 올바르지 않습니다.');
        items=items.concat(data.items);
        const next=data.cursor||'';
        if(next&&seen.has(next))throw new Error('다이어리 목록을 끝까지 불러오지 못했습니다.');
        if(next)seen.add(next);
        cursor=next;
      }while(cursor);
      state.diaries=items.sort(function(a,b){return String(b.date||'').localeCompare(String(a.date||''))||(+b.updatedAt||0)-(+a.updatedAt||0);});
      state.diaryError='';
    }catch(e){state.diaries=[];state.diaryError=e.message||'다이어리를 불러오지 못했습니다.';}
    state.diaryLoading=false;
    if(state.tab==='diary'&&document.getElementById('myModal').classList.contains('open'))renderDiary();
  }
  async function loadMyProfile(){
    try{const r=await fetch(fapi('/profile?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||'')));if(!r.ok)return;const d=await r.json();if(d.profile){_appProfile=d.profile;u.nick=d.profile.nick;setUser(u);renderAuth();}}catch(e){}
  }
  function focusCourseCourse(c){
    if(!c||!c.coords||c.coords.length<2) return;
    _courseFocusId='k'+c.id;
    _courseFocusFound=true;
    _applyCourseFocus();
    _fitAndPop(c.coords, c.name, c.km);
    openCourseComments('course_k'+c.id, c, 'k'+c.id);
  }
  let state={tab:initialTab==='diary'?'diary':'info',mine:[],trips:[],tripError:'',tripLoading:false,diaries:null,diaryLoading:false,diaryError:'',q:'',favKind:'all'};
  function dateText(t){ if(!t) return '기록 없음'; const d=new Date(t),p=function(v){return String(v).padStart(2,'0');}; return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate()); }
  function durText(sec){ sec=Math.max(0,+sec||0); const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60); return h?h+'시간 '+m+'분':m+'분'; }
  function shell(content){
    const tabs=[['info','내 정보'],['favs','즐겨찾기'],['courses','내 코스'],['diary','카누잉 기록']];
    body.innerHTML='<div class="my-head"><h3>'+pmEsc(u.nick||'회원')+'님의 마이페이지</h3><p>내 정보와 저장한 콘텐츠를 관리합니다</p></div>'
      +'<div class="my-tabs">'+tabs.map(function(x){return '<button class="my-tab'+(state.tab===x[0]?' on':'')+'" data-tab="'+x[0]+'">'+x[1]+'</button>';}).join('')+'</div>'
      +'<div class="my-pane">'+content+'</div>';
    body.querySelectorAll('.my-tab').forEach(function(b){b.onclick=function(){state.tab=b.getAttribute('data-tab'); render();};});
  }
  function renderInfo(){
    const p=_appProfile||{}, km=state.trips.reduce(function(s,x){return s+((x.recordVersion===2||!x.estimated)?(+x.distKm||0):0);},0), sec=state.trips.reduce(function(s,x){return s+(+x.durSec||0);},0);
    const nickAvailableAt=+p.nickChangeAvailableAt||0, nickLocked=nickAvailableAt>Date.now();
    shell('<div class="my-profile"><div class="my-avatar">'+pmEsc((u.nick||'회').charAt(0))+'</div><div><b>'+pmEsc(u.nick||'회원')+'</b><span>카카오 계정 연결됨 · '+(isAdmin()?'관리자':'일반회원')+'</span></div></div>'
      +'<div class="my-section-title">기본정보</div><div class="my-info-row"><span>가입일</span><b>'+dateText(p.t)+'</b></div><div class="my-info-row"><span>닉네임</span><div class="my-nick-value"><b>'+pmEsc(u.nick||'회원')+'</b><button id="myNickEdit" class="my-icon-btn"'+(nickLocked?' disabled':'')+'>변경</button></div></div><p class="my-nick-note">'+(nickLocked?'다음 변경 가능: '+dateText(nickAvailableAt)+' (마지막 변경 후 14일)':'닉네임은 변경 후 14일이 지나야 다시 바꿀 수 있습니다.')+'</p><form id="myNickForm" class="my-nick-form" hidden><input id="myNickInput" type="text" minlength="2" maxlength="20" autocomplete="nickname" aria-label="새 닉네임" placeholder="새 닉네임 (2~20자)"><button class="my-icon-btn" type="submit">저장</button><button id="myNickCancel" class="my-icon-btn" type="button">취소</button></form><p id="myNickError" class="my-nick-error" role="status"></p><div class="my-info-row"><span>카누맵 사용 방법</span><button id="myTutorial" class="my-icon-btn">튜토리얼 다시보기</button></div>'
      +'<div class="my-section-title">카누잉 위켄드</div><div class="my-info-row"><span>사는 지역</span><b>'+pmEsc(p.weekendProfile?(p.weekendProfile.province+' '+(p.weekendProfile.city===p.weekendProfile.province?'':p.weekendProfile.city)):'미입력')+'</b></div><p class="my-nick-note">나에게 맞는 주말 물길 추천을 위한 정보입니다. 카카오톡 자동 발송은 준비 중입니다.</p><button id="myWeekendEdit" class="my-icon-btn">'+(p.weekendProfile?'추천 정보 수정':'추천 정보 입력')+'</button><p id="myWeekendError" role="status"></p>'
      +CanoemapChannel.subscribeCard()
      +'<div class="my-section-title">활동통계</div><div class="my-stats"><div class="my-stat"><b>'+_favList.length+'</b><span>즐겨찾기</span></div><div class="my-stat"><b>'+state.mine.length+'</b><span>내 코스</span></div>'
      +'<div class="my-stat"><b>'+state.trips.length+'</b><span>패들링</span></div><div class="my-stat"><b>'+km.toFixed(1)+'</b><span>실측 km</span></div></div>'
      +(state.trips.length?'<div class="my-info-row"><span>누적 시간</span><b>'+durText(sec)+'</b></div>':'')
      +'<div class="my-section-title">회원정보 보호</div><div style="font-size:12px;line-height:1.55;color:#64747c">카카오 ID는 회원 DB에 원문으로 저장하지 않으며, 가명 회원번호와 30일 만료 세션을 사용합니다.</div><button id="myWithdraw" class="my-icon-btn del" style="margin-top:12px">회원 탈퇴</button><p class="my-withdraw-note">탈퇴 후에는 지도를 이용하거나 같은 카카오 계정으로 바로 재가입할 수 없습니다. 재가입을 원하시면 <a href="mailto:crowd@kakao.com">crowd@kakao.com</a>으로 문의해 주세요.</p>');
    const nickEdit=document.getElementById('myNickEdit'),nickForm=document.getElementById('myNickForm'),nickInput=document.getElementById('myNickInput'),nickError=document.getElementById('myNickError');
    nickEdit.onclick=function(){nickForm.hidden=false;nickInput.value='';nickError.textContent='';nickInput.focus();};
    document.getElementById('myNickCancel').onclick=function(){nickForm.hidden=true;nickError.textContent='';};
    nickForm.onsubmit=async function(e){e.preventDefault();const nick=nickInput.value.trim().replace(/\s+/g,' ');if(nick.length<2||nick.length>20){nickError.textContent='2~20자로 입력해 주세요.';return;}const save=nickForm.querySelector('[type=submit]');save.disabled=true;nickError.textContent='';
      try{const r=await fetch(fapi('/profile'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'change-nick',id:u.uid,tok:u.tok||'',nick:nick})});const d=await r.json();if(!r.ok){nickError.textContent=d.error==='duplicate'?'이미 사용 중인 닉네임입니다.':d.error==='cooldown'?'14일 후 다시 변경할 수 있습니다.':d.error==='unchanged'?'현재 닉네임과 같습니다.':d.error==='invalid'?'2~20자 한글·영문·숫자와 공백, . _ - 만 사용할 수 있습니다.':d.error==='relogin'?'다시 로그인해 주세요.':'변경하지 못했습니다. 잠시 후 다시 시도해 주세요.';return;}
        _appProfile=d.profile;u.nick=d.profile.nick;setUser(u);renderAuth();renderInfo();
      }catch(err){nickError.textContent='연결 오류입니다. 다시 시도해 주세요.';}finally{save.disabled=false;}
    };
    document.getElementById('myWeekendEdit').onclick=async function(){
      try{const weekend=await import('/assets/weekend/v2/form.mjs');await weekend.openEditor({profile:(_appProfile||{}).weekendProfile,save:async function(value){
        const r=await fetch(fapi('/profile'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'weekend-profile',id:u.uid,tok:u.tok||'',weekendProfile:value,weekendPrivacyAgreed:true})});
        const d=await r.json();if(!r.ok)throw new Error(d.message||(r.status===401?'다시 로그인해 주세요.':'저장하지 못했습니다. 다시 시도해 주세요.'));
        _appProfile=d.profile;renderInfo();
      }});}catch(e){document.getElementById('myWeekendError').textContent='입력 화면을 열지 못했습니다. 다시 시도해 주세요.';}
    };
    const tutorial=document.getElementById('myTutorial');if(tutorial)tutorial.onclick=function(){closeMyPage();openOnboardingTutorial('mypage');};
    const withdraw=document.getElementById('myWithdraw'); if(withdraw)withdraw.onclick=async function(){
      if(!confirm('탈퇴하면 지도를 이용하거나 바로 재가입할 수 없습니다. 닉네임·최근 기기정보는 제거되지만 기존 작성 콘텐츠는 자동 삭제되지 않습니다. 탈퇴할까요?'))return;
      try{const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'withdraw',id:u.uid,tok:u.tok||''})});if(!r.ok)throw 0;rememberWithdrawal();setUser(null);_profilePromise=null;_appProfile=null;closeMyPage();renderAuth();showMemberBlock('complete');}catch(e){alert('탈퇴 처리에 실패했습니다. 다시 시도해 주세요.');}
    };
  }
  function renderFavs(){
    const q=state.q.toLowerCase(), list=_favList.map(function(x,i){return {x:x,i:i};}).filter(function(z){return (state.favKind==='all'||z.x.k===state.favKind)&&(!q||String(z.x.n||z.x.t).toLowerCase().indexOf(q)>=0);});
    let h='<div class="my-tools"><input id="mySearch" value="'+pmEsc(state.q)+'" placeholder="이름 검색"><select id="favKind"><option value="all">전체</option><option value="p">장소</option><option value="c">코스</option></select><label class="my-toggle"><input type="checkbox" id="favOnlyChk"'+(_favOnly?' checked':'')+'> 지도에 즐겨찾기만 표시</label></div>';
    h+=list.length?list.map(function(z){const x=z.x;return '<div class="my-list-row"><span class="my-kind">'+(x.k==='c'?'〰️':'📍')+'</span><div class="my-list-main" data-fi="'+z.i+'"><b>'+pmEsc(x.n||x.t)+'</b><small>'+(x.k==='c'?'코스':'장소')+'</small></div><div class="my-actions"><button class="my-icon-btn" data-fi="'+z.i+'" title="지도에서 보기">⌖ <span class="label">지도</span></button><button class="my-icon-btn del" data-fd="'+z.i+'" title="즐겨찾기 해제">✕</button></div></div>';}).join(''):'<div class="my-empty"><b>즐겨찾기가 없습니다</b>장소나 코스 상세에서 ♡를 눌러 추가할 수 있습니다.</div>';
    shell(h); const sel=document.getElementById('favKind'); sel.value=state.favKind; sel.onchange=function(){state.favKind=this.value;renderFavs();};
    document.getElementById('mySearch').oninput=function(){const pos=this.selectionStart;state.q=this.value;renderFavs();const n=document.getElementById('mySearch');n.focus();n.setSelectionRange(pos,pos);}; document.getElementById('favOnlyChk').onchange=function(){setFavOnly(this.checked);};
    body.querySelectorAll('[data-fi]').forEach(function(a){a.onclick=function(){gotoFav(_favList[+a.getAttribute('data-fi')]);};});
    body.querySelectorAll('[data-fd]').forEach(function(a){a.onclick=function(){const x=_favList[+a.getAttribute('data-fd')]; fetch(fapi('/fav'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:u.uid,tok:u.tok||'',target:x.t,on:false})}).then(function(r){if(r.ok){_favSet.delete(x.t);_favList=_favList.filter(function(y){return y.t!==x.t;});if(_favOnly)applyFavFilter();renderFavs();}});};});
  }
  function renderCourses(){
    const q=state.q.toLowerCase(), list=state.mine.filter(function(c){return !q||String(c.name||'').toLowerCase().indexOf(q)>=0;}).sort(function(a,b){return (+b.t||0)-(+a.t||0);});
    let h='<div class="my-tools"><input id="mySearch" value="'+pmEsc(state.q)+'" placeholder="코스명 검색"><span style="font-size:12px;color:#718087">최근 생성순</span></div>';
    h+=list.length?list.map(function(c){const mine=_isCourseOwner(c),visible=!_courseHiddenIds.has(String(c.id));return '<div class="my-list-row"><span class="my-kind">〰️</span><div class="my-list-main" data-cgo="'+c.id+'"><b>'+pmEsc(c.name||'코스')+'</b><small>'+(c.km?(+c.km).toFixed(1)+'km · ':'')+dateText(c.t)+(mine&&!visible?' · 지도에서 숨김':'')+'</small></div><div class="my-actions">'+(mine?'<button class="my-icon-btn" data-cvis="'+c.id+'" aria-label="'+(visible?'지도에서 숨기기':'지도에 표시하기')+'" title="'+(visible?'지도에서 숨기기':'지도에 표시하기')+'">'+(visible?'◉':'○')+' <span class="label">'+(visible?'표시':'숨김')+'</span></button>':'')+'<button class="my-icon-btn" data-cshare="'+c.id+'" title="공유 링크 복사">↗ <span class="label">공유</span></button><button class="my-icon-btn" data-cedit="'+c.id+'" title="수정">✎</button><button class="my-icon-btn del" data-cdel="'+c.id+'" title="삭제">✕</button></div></div>';}).join(''):'<div class="my-empty"><b>만든 코스가 없습니다</b>거리측정 후 코스로 등록하면 이곳에서 관리할 수 있습니다.</div>';
    shell(h); document.getElementById('mySearch').oninput=function(){const pos=this.selectionStart;state.q=this.value;renderCourses();const n=document.getElementById('mySearch');n.focus();n.setSelectionRange(pos,pos);};
    body.querySelectorAll('[data-cgo]').forEach(function(a){a.onclick=function(){const c=state.mine.find(function(x){return String(x.id)===a.getAttribute('data-cgo');});if(c)focusCourseCourse(c);};});
    body.querySelectorAll('[data-cvis]').forEach(function(a){a.onclick=function(){const id=a.getAttribute('data-cvis'),c=state.mine.find(function(x){return String(x.id)===id;});if(!c||!_isCourseOwner(c))return;_setOwnCourseVisible(id,_courseHiddenIds.has(id));renderCourses();};});
    body.querySelectorAll('[data-cshare]').forEach(function(a){a.onclick=function(){const id=a.getAttribute('data-cshare'),c=state.mine.find(function(x){return String(x.id)===id;});if(c){_kvCourses[c.id]=c;shareCourse('k'+id,c.name,c.km);}};});
    body.querySelectorAll('[data-cedit]').forEach(function(a){a.onclick=function(){const id=a.getAttribute('data-cedit'),c=state.mine.find(function(x){return String(x.id)===id;});if(c){_kvCourses[c.id]=c;closeMyPage();editCourse(c.id);}};});
    body.querySelectorAll('[data-cdel]').forEach(function(a){a.onclick=function(){const id=a.getAttribute('data-cdel'),c=state.mine.find(function(x){return String(x.id)===id;});if(!c||!confirm('이 코스를 삭제할까요?'))return;const req=isAdmin()?{action:'delete',adminKey:adminKey(),courseId:c.id}:{action:'deleteuser',id:u.uid,tok:u.tok||'',courseId:c.id};fetch(fapi('/course'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(req)}).then(function(r){if(r.ok){state.mine=state.mine.filter(function(x){return String(x.id)!==id;});renderCourses();}else alert('삭제 실패');});};});
  }
  function renderDiary(){
    const year=Number(new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Seoul',year:'numeric'}).format(new Date()));
    const diaries=state.diaries||[],trips=state.trips||[];
    const linked=new Set(),tripById=new Map(trips.map(function(x){return [String(x.id),x];}));
    const list=diaries.map(function(x){
      const tripId=x.source==='tour'?(x.tripId||String(x.id||'').replace(/^t_/,'')):'';
      const trip=tripById.get(String(tripId));
      if(trip)linked.add(String(trip.id));
      return {date:x.date||'',title:x.title||'카누잉 기록',distanceKm:trip?trip.distKm:x.distanceKm,
        diaryId:x.id,tripId:trip?.id||'',source:x.source,archiveSource:x.archiveSource,
        countDistance:x.source!=='course'&&(!trip||trip.recordVersion===2||!trip.estimated),updatedAt:x.updatedAt||0};
    });
    trips.forEach(function(x){
      if(linked.has(String(x.id)))return;
      const started=new Date(Number(x.start));
      const parts=Number.isFinite(started.getTime())?new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(started):[];
      const date=function(type){return parts.find(function(p){return p.type===type;})?.value||'';};
      list.push({date:parts.length?date('year')+'-'+date('month')+'-'+date('day'):'',title:x.title||'카누잉 투어',
        distanceKm:x.distKm,tripId:x.id,source:'tour',countDistance:x.recordVersion===2||!x.estimated,updatedAt:x.start||0});
    });
    list.sort(function(a,b){return String(b.date).localeCompare(String(a.date))||(+b.updatedAt||0)-(+a.updatedAt||0);});
    const annual=list.filter(function(x){return String(x.date).slice(0,4)===String(year);});
    const km=annual.reduce(function(sum,x){const value=x.distanceKm==null?NaN:Number(x.distanceKm);return sum+(x.countDistance&&Number.isFinite(value)&&value>=0?value:0);},0);
    const totalsReady=state.diaries!==null&&!state.diaryError&&!state.tripError&&!state.tripLoading;
    let h='<div class="my-diary-summary" aria-label="'+year+'년 카누잉 누적 기록">'
      +'<div class="my-diary-stat"><span>'+year+'년 기록</span><strong>'+(totalsReady?annual.length:'—')+' <small>회</small></strong></div>'
      +'<div class="my-diary-stat"><span>'+year+'년 기록 거리</span><strong>'+(totalsReady?km.toFixed(1):'—')+' <small>km</small></strong></div>'
      +'<div class="my-diary-stat"><span>전체 기록</span><strong>'+(totalsReady?list.length:'—')+' <small>회</small></strong></div></div>'
      +'<div class="my-diary-head"><h4>투어 · 다이어리</h4><button class="my-diary-add" id="myDiaryAdd" type="button">+ 기록 추가</button></div>';
    if(state.diaryError||state.tripError)h+='<div class="my-diary-message" role="alert">'+pmEsc(state.diaryError||state.tripError)+' <button class="my-icon-btn" id="myDiaryRetry" type="button">다시 시도</button></div>';
    else if(state.diaries===null||state.tripLoading)h+='<div class="my-diary-message" role="status">기록을 불러오는 중…</div>';
    else if(!list.length)h+='<div class="my-diary-message">아직 투어·다이어리 기록이 없습니다. 기록 추가로 첫 카누잉을 남겨보세요.</div>';
    else{
      h+='<div class="my-diary-table-wrap"><table class="my-diary-table"><thead><tr><th scope="col">날짜</th><th scope="col">기록</th><th scope="col">거리</th><th scope="col">유형</th></tr></thead><tbody>'
        +list.map(function(x){const value=x.distanceKm==null?NaN:Number(x.distanceKm);
          const distance=Number.isFinite(value)&&value>=0?value.toFixed(1)+' km'+(x.source==='course'?' (코스)':!x.countDistance?' (추정)':''):'—';
          const kind=x.archiveSource==='tour'?'투어 백업':x.diaryId&&x.tripId?'투어 · 다이어리':x.diaryId?(x.source==='course'?'등록 코스':x.source==='manual'?'수기':x.source==='gpx'?'GPX':'다이어리'):'투어';
          const diaryId=encodeURIComponent(String(x.diaryId||'')).replace(/'/g,'%27');
          const tripId=encodeURIComponent(String(x.tripId||'')).replace(/'/g,'%27');
          return '<tr data-diary-row="'+diaryId+'" data-trip-row="'+tripId+'"><td>'+pmEsc(x.date||'날짜 없음')+'</td><td><button class="my-diary-row" type="button">'+pmEsc(x.title)+'<span class="my-diary-kind">'+kind+'</span></button>'+(x.diaryId&&x.tripId?'<button class="my-diary-tour-link" type="button" data-tour-id="'+tripId+'">원본 투어 보기</button>':'')+'</td><td>'+distance+'</td><td>'+kind+'</td></tr>';
        }).join('')+'</tbody></table></div>';
    }
    h+='<p class="my-diary-note">연결된 투어·다이어리는 1회로 집계합니다. 올해 기록 거리는 계획 경로·구형 추정 거리·거리 미입력 기록을 제외합니다.</p>';
    shell(h);
    document.getElementById('myDiaryAdd').onclick=function(){closeMyPage();openDiaryEntry();};
    const retry=document.getElementById('myDiaryRetry');if(retry)retry.onclick=function(){
      state.diaries=null;state.diaryError='';state.tripError='';state.tripLoading=true;renderDiary();
      loadMyTrips().then(function(trips){state.trips=trips;state.tripLoading=false;if(state.tab==='diary')renderDiary();});
    };
    body.querySelectorAll('[data-diary-row]').forEach(function(row){row.onclick=function(e){
      const source=e.target.closest('[data-tour-id]'),trip=source?.getAttribute('data-tour-id')||row.getAttribute('data-trip-row');
      if(source||!row.getAttribute('data-diary-row')){if(trip){closeMyPage();viewTrip(decodeURIComponent(trip));}return;}
      location.assign('/diary/?id='+row.getAttribute('data-diary-row'));
    };});
    if(state.diaries===null&&!state.diaryLoading)loadMyDiaries();
  }
  function render(){if(state.tab==='favs')renderFavs();else if(state.tab==='courses')renderCourses();else if(state.tab==='diary')renderDiary();else renderInfo();}
  body.innerHTML='<div class="pm-empty">불러오는 중…</div>';
  if(state.tab==='diary'){state.tripLoading=true;renderDiary();}
  const tripsReady=loadMyTrips().then(function(trips){state.trips=trips||[];state.tripLoading=false;if(state.tab==='diary')renderDiary();return trips;});
  Promise.all([loadFavs(),loadMyCourses(),tripsReady,loadMyProfile()]).then(function(res){state.mine=res[1]||[];render();});
}
setTimeout(function(){
  const query=new URLSearchParams(location.search);
  if(query.get('records')!=='1'||!getUser())return;
  query.delete('records');
  history.replaceState(null,'',location.pathname+(query.toString()?'?'+query:'')+location.hash);
  openMyPage('diary');
},0);
function gotoFav(x){ if(!x) return; closeMyPage();
  if(x.k==='c'){
    if(x.t.indexOf('course_c')===0){ const cid=x.t.slice(8);
      const f=COURSES.features.find(function(y){return String((y.properties||{}).cid)===String(cid);});
      if(f) _fitAndPop(f.geometry.coordinates.map(function(c){return [c[1],c[0]];}), f.properties.name, f.properties.km); }
    else { const kid=x.t.slice(8); const c=_kvCourses[kid]; if(c) _fitAndPop(c.coords, c.name, c.km); }
  } else if(x.lat!=null){ map.setView([x.lat,x.lng],15); }
}
loadFavs();
// 로드뷰 있는 장소 표식 레이어(기본 OFF, 토글) — 장소와 함께 범위 조회
const roadviewLayer = L.layerGroup();
const _roadviewPlaceIds={};
function _addRoadviewFeature(f){
  const pid=String((f.properties||{}).id||''); if(!f.properties.rv||_roadviewPlaceIds[pid]) return;
  _roadviewPlaceIds[pid]=true;
  const c=f.geometry.coordinates, lat=c[1], lng=c[0], d=0.00013;
  const name=f.properties.name||'로드뷰';
  const ll=(f.properties.rvline&&f.properties.rvline.length>=2)
    ? f.properties.rvline.map(function(p){return [p[0],p[1]];})
    : [[lat,lng-d],[lat,lng+d]];
  const ln=L.polyline(ll,{
    color:'#00acc1', weight:7, opacity:0.92, lineCap:'round', lineJoin:'round'
  });
  const dot=L.circleMarker([lat,lng],{radius:5,color:'#fff',weight:2,fillColor:'#00acc1',fillOpacity:1});
  [ln,dot].forEach(function(layer){layer.bindTooltip('🛣️ '+name,{sticky:true,direction:'top',opacity:0.95});layer.on('click',function(){openRoadview(lat,lng,name,f.properties.id);});});
  roadviewLayer.addLayer(L.layerGroup([ln,dot]));
}

// ---- 로그인 사용자용 런칭·랜딩 범위 조회 ----
let _secureLoadTimer=null, _secureReqSeq=0; const _secureBboxSeen={};
function _launchRequest(extra){
  const u=getUser(); if(!u||!u.uid||!u.tok) return null;
  const p=new URLSearchParams();
  Object.keys(extra||{}).forEach(function(k){p.set(k,extra[k]);});
  const h={'X-User-Id':u.uid,'X-Auth-Token':u.tok}; if(isAdmin()&&adminKey())h['X-Admin-Key']=adminKey();
  return {query:p.toString(),headers:h};
}
async function _fetchLaunchSites(extra){
  const req=_launchRequest(extra); if(!req) return [];
  const r=await fetch(fapi('/launch-sites?'+req.query),{cache:'no-store',headers:req.headers});
  if(r.status===401) return [];
  if(!r.ok) throw new Error('launch-sites-'+r.status);
  const d=await r.json(); return Array.isArray(d.items)?d.items:[];
}
function _upsertSecurePlace(x){
  if(!x||!x.id||!isFinite(+x.lat)||!isFinite(+x.lng)) return;
  const id=String(x.id), k=x.cat==='spot'?'spot':(x.cat==='candidate'?'candidate':'canoe');
  if(k==='candidate'&&!isAdmin()) return;
  const f={type:'Feature',geometry:{type:'Point',coordinates:[+x.lng,+x.lat]},properties:{id:id,name:x.name||'',memo:x.memo||'',cat:x.cat||'canoe',rv:!!x.rv,rvline:x.rvline||null}};
  const rec=featPlace(f), old=_placeMarkerById[id];
  if(old){ old.name=rec.name; old.rec=rec; old.f=f; old.m.setLatLng([rec.lat,rec.lng]); setPlaceKind(id,k,false); }
  else {
    const ik=k==='canoe'&&isWreck(rec.name)?'wreck':k, m=makeMarker([rec.lat,rec.lng],ik);
    _bindPlaceClick(m,function(){return (_placeMarkerById[id]||{}).rec||rec;},function(){return ((_placeMarkerById[id]||{}).rec||rec).name||'장소';});
    m.addTo(k==='spot'?famousLayer:canoeLayer); _favReg(placeSlug(rec.lat,rec.lng),m,null);
    _placeMarkerById[id]={m:m,cat:k,name:rec.name,f:f,rec:rec};
  }
  const ix=_kvPlaces.findIndex(function(p){return String(p.id)===id;}); if(ix>=0)_kvPlaces[ix]=rec;else _kvPlaces.push(rec);
  _addRoadviewFeature(f);
}
async function _loadSharedPlace(){
  const id=new URL(location.href).searchParams.get('place'); if(!id||_placeMarkerById[id]) return;
  try{(await _fetchLaunchSites({id:id})).forEach(_upsertSecurePlace);focusPlaceFromUrl();}catch(e){}
}
async function _loadSecureBounds(force){
  const u=getUser(); if(!u||!u.uid||!u.tok) return;
  const b=map.getBounds(), q=[Math.max(123,b.getWest()),Math.max(32,b.getSouth()),Math.min(132,b.getEast()),Math.min(40,b.getNorth())].map(function(v){return (+v).toFixed(3);}).join(',');
  const key=(isAdmin()?'a:':'u:')+q; if(!force&&_secureBboxSeen[key]) return; _secureBboxSeen[key]=1;
  const seq=++_secureReqSeq;
  try{ const list=await _fetchLaunchSites({bbox:q}); if(seq>_secureReqSeq-3) list.forEach(_upsertSecurePlace); focusPlaceFromUrl(); applyZoomIcons(); if(_favOnly)applyFavFilter(); }
  catch(e){ delete _secureBboxSeen[key]; }
}
function reloadSecurePlaces(){ Object.keys(_secureBboxSeen).forEach(function(k){delete _secureBboxSeen[k];}); _loadSharedPlace(); _loadSecureBounds(true); }
function scheduleSecurePlaces(){ clearTimeout(_secureLoadTimer); _secureLoadTimer=setTimeout(function(){_loadSecureBounds(false);},650); }
async function _securePlaceSearch(q){ try{(await _fetchLaunchSites({q:q})).forEach(_upsertSecurePlace);}catch(e){} }
map.on('moveend',scheduleSecurePlaces);
setTimeout(function(){_loadSharedPlace();_loadSecureBounds(false);},0);

// ---- 수위 레이어(HRFCO, 기본 OFF) — 마커 탭 시 실시간 수위 ----
function _wlStage(wl, s){
  const v=parseFloat(wl); const th=function(x){ const n=parseFloat(x); return isFinite(n)?n:null; };
  const att=th(s.att), wrn=th(s.wrn), alm=th(s.alm), srs=th(s.srs);
  if(!isFinite(v)) return ['-','#888'];
  if(srs!=null&&v>=srs) return ['심각','#b71c1c'];
  if(alm!=null&&v>=alm) return ['경계','#e53935'];
  if(wrn!=null&&v>=wrn) return ['주의','#fb8c00'];
  if(att!=null&&v>=att) return ['관심','#fbc02d'];
  return ['정상','#2e7d32'];
}
function _wlTime(t){
  if(!t) return '';
  if(t.length>=12) return (+t.slice(4,6))+'.'+(+t.slice(6,8))+' '+t.slice(8,10)+':'+t.slice(10,12);
  if(t.length>=10) return (+t.slice(4,6))+'.'+(+t.slice(6,8))+' '+t.slice(8,10)+':00';
  if(t.length>=8) return (+t.slice(4,6))+'.'+(+t.slice(6,8))+' 일자료';
  return '';
}
const _wlCache={};   // cd -> {rec, ts} (10분 클라이언트 캐시)
function _wlRecent1H(cd){   // 일부 관측소는 최신 10M 엔드포인트가 비어 있어 1H 최신값으로 보완
  if(!HRFCO_KEY) return Promise.resolve(null);
  const now=new Date(), from=new Date(now.getTime()-48*3600*1000);
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/1H/'+cd+'/'+_hrfcoYmdh(from)+'/'+_hrfcoYmdh(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const rec=(j.content||[]).filter(function(x){return isFinite(parseFloat(x.wl));})[0]; return rec?{wl:rec.wl,fw:rec.fw,t:rec.ymdhm,src:'1H',cd:cd}:null; })
    .catch(function(){ return null; });
}
function _wlRecent1D(cd){   // 최후 보완: 10M/1H가 모두 비는 관측소의 최근 일자료
  if(!HRFCO_KEY) return Promise.resolve(null);
  const now=new Date(), from=new Date(now.getTime()-7*86400*1000);
  function ymd(d){ return d.getFullYear()+('0'+(d.getMonth()+1)).slice(-2)+('0'+d.getDate()).slice(-2); }
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/1D/'+cd+'/'+ymd(from)+'/'+ymd(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const rec=(j.content||[]).filter(function(x){return isFinite(parseFloat(x.wl));})[0]; return rec?{wl:rec.wl,fw:rec.fw,t:rec.ymdhm||rec.ymd,src:'1D',cd:cd}:null; })
    .catch(function(){ return null; });
}
function _wlGetCode(cd){
  const direct = HRFCO_KEY
    ? fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/10M/'+cd+'.json')
        .then(function(r){return r.json();})
        // 일부 중단 관측소는 결측을 0.00으로 반환한다. 0은 시간·일자료에서 다시 확인한 뒤 채택한다.
        .then(function(j){ const rec=(j.content||[])[0],wl=rec&&parseFloat(rec.wl); return (rec&&isFinite(wl)&&wl!==0)?{wl:rec.wl,fw:rec.fw,t:rec.ymdhm,src:'10M',cd:cd}:null; })
    : Promise.reject('nokey');
  return direct.then(function(rec){ return rec || _wlRecent1H(cd); }).catch(function(){   // 직접 호출 실패 시 워커 폴백
      return fetch(WORKER_URL.replace(/\/+$/,'')+'/waterlevel?obs='+cd)
        .then(function(r){return r.json();}).then(function(d){ const rec=(d&&d[cd])||null,wl=rec&&parseFloat(rec.wl); return (rec&&isFinite(wl)&&wl!==0)?{wl:rec.wl,fw:rec.fw,t:rec.t,src:'10M',cd:cd}:null; });
    }).then(function(rec){ return rec || _wlRecent1H(cd); })
    .then(function(rec){ return rec || _wlRecent1D(cd); });
}
function _wlGet(s){
  const key=[s.cd,s.alt||''].join('|');
  const c=_wlCache[key]; if(c && Date.now()-c.ts<600000) return Promise.resolve(c.rec);
  return _wlGetCode(s.cd).then(function(rec){ return rec || (s.alt?_wlGetCode(s.alt):null); })
    .then(function(rec){ _wlCache[key]={rec:rec,ts:Date.now()}; return rec; });
}
function _hrfcoYmdh(d){ return d.getFullYear()+('0'+(d.getMonth()+1)).slice(-2)+('0'+d.getDate()).slice(-2)+('0'+d.getHours()).slice(-2); }
function _wlTrend(cd){   // 최근 24시간 1H 수위 → 스파크라인 SVG
  if(!HRFCO_KEY) return Promise.resolve('');
  const now=new Date(), from=new Date(now.getTime()-24*3600*1000);
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/1H/'+cd+'/'+_hrfcoYmdh(from)+'/'+_hrfcoYmdh(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){
      const vals=(j.content||[]).map(function(x){return parseFloat(x.wl);}).filter(isFinite).reverse();  // 과거→현재
      if(vals.length<4) return '';
      const mn=Math.min.apply(null,vals), mx=Math.max.apply(null,vals), rng=(mx-mn)||0.01;
      const W=150,H=30;
      const pts=vals.map(function(v,i){ return (i*W/(vals.length-1)).toFixed(1)+','+(H-3-(v-mn)/rng*(H-7)).toFixed(1); }).join(' ');
      const d=vals[vals.length-1]-vals[0];
      const arrow=Math.abs(d)<0.02?'─ 보합':(d>0?'<span style="color:#e53935">▲ +'+d.toFixed(2)+'m</span>':'<span style="color:#1565c0">▼ '+d.toFixed(2)+'m</span>');
      return '<div style="margin-top:5px"><svg width="'+W+'" height="'+H+'" style="display:block"><polyline points="'+pts+'" fill="none" stroke="#1e88e5" stroke-width="1.8"/></svg>'
        +'<small style="color:#889">24시간 추이 '+arrow+'</small></div>';
    }).catch(function(){ return ''; });
}
const _wlYrCache={},_wlSparkCache={};
function _wlSpark24M(s,cd){
  if(!HRFCO_KEY)return Promise.resolve('');
  const build=function(rows){
    rows=(rows||[]).filter(function(x){return x&&x.t&&isFinite(x.v);}).sort(function(a,b){return a.t-b.t;});if(rows.length<120)return '';
    const vals=rows.map(function(x){return x.v;}),mn=Math.min.apply(null,vals),mx=Math.max.apply(null,vals),rng=(mx-mn)||.01;
    const W=210,H=54,padL=3,padR=3,padT=5,padB=15,plotW=W-padL-padR,plotH=H-padT-padB;
    const first=rows[0].t.getTime(),last=rows[rows.length-1].t.getTime(),span=(last-first)||1;
    const xOf=function(t){return padL+(t.getTime()-first)/span*plotW;},yOf=function(v){return padT+plotH-(v-mn)/rng*plotH;};
    const pts=rows.map(function(r){return xOf(r.t).toFixed(1)+','+yOf(r.v).toFixed(1);}).join(' ');let ticks='',labs='';
    const cursor=new Date(rows[0].t.getFullYear(),rows[0].t.getMonth(),1);
    while(cursor<=rows[rows.length-1].t){const x=xOf(cursor),quarter=cursor.getMonth()%3===0;if(x>=padL-1&&x<=W-padR+1){ticks+='<line x1="'+x.toFixed(1)+'" y1="'+padT+'" x2="'+x.toFixed(1)+'" y2="'+(padT+plotH+(quarter?3:0))+'" stroke="'+(quarter?'#cbd5da':'#e8edef')+'" stroke-width="'+(quarter?'1':'.7')+'"/>';if(quarter)labs+='<text x="'+x.toFixed(1)+'" y="'+(H-3)+'" text-anchor="middle" font-size="7" fill="#789">'+String(cursor.getFullYear()).slice(2)+'.'+(cursor.getMonth()+1)+'</text>';}cursor.setMonth(cursor.getMonth()+1);}
    let refs='';[['관심',parseFloat(s.att),'#f9a825'],['경계',parseFloat(s.alm),'#d32f2f']].forEach(function(r){if(isFinite(r[1])&&r[1]>=mn&&r[1]<=mx){const y=yOf(r[1]);refs+='<line x1="'+padL+'" y1="'+y.toFixed(1)+'" x2="'+(W-padR)+'" y2="'+y.toFixed(1)+'" stroke="'+r[2]+'" stroke-width=".8" stroke-dasharray="3 3"/>';}});
    const cur=vals[vals.length-1],dlt=cur-vals[0],dTxt=Math.abs(dlt)<.02?'보합':(dlt>0?'+'+dlt.toFixed(2)+'m':dlt.toFixed(2)+'m');
    const months=Math.max(1,Math.round((last-first)/(30.4375*86400000))),period=rows[0].t.getFullYear()+'.'+(rows[0].t.getMonth()+1)+'~'+rows[rows.length-1].t.getFullYear()+'.'+(rows[rows.length-1].t.getMonth()+1);
    return '<div style="margin-top:8px"><small style="color:#667;font-weight:700">지난 '+months+'개월 수위 추이</small><svg width="'+W+'" height="'+H+'" viewBox="0 0 '+W+' '+H+'" style="display:block;margin-top:2px;max-width:100%"><rect x="0" y="0" width="'+W+'" height="'+H+'" rx="6" fill="#f7fafb"/>'+ticks+refs+'<polyline points="'+pts+'" fill="none" stroke="#1976d2" stroke-width="1.7"/><circle cx="'+xOf(rows[rows.length-1].t).toFixed(1)+'" cy="'+yOf(cur).toFixed(1)+'" r="2.3" fill="#263238"/>'+labs+'</svg><small style="color:#889;display:block;margin-top:1px">'+period+' · 범위 '+mn.toFixed(2)+'~'+mx.toFixed(2)+'m · 변화 '+dTxt+'</small></div>';
  };
  const c=_wlSparkCache[cd];if(c&&Date.now()-c.ts<3600000)return Promise.resolve(build(c.rows));
  function ymd(x){return x.getFullYear()+('0'+(x.getMonth()+1)).slice(-2)+('0'+x.getDate()).slice(-2);}function parseDay(v){v=String(v||'');return v.length>=8?new Date(+v.slice(0,4),+v.slice(4,6)-1,+v.slice(6,8)):null;}
  function get(a,b){return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/1D/'+cd+'/'+ymd(a)+'/'+ymd(b)+'.json').then(function(r){return r.json();}).then(function(j){return (j.content||[]).map(function(x){return {t:parseDay(x.ymdhm||x.ymd),v:parseFloat(x.wl)};}).filter(function(x){return x.t&&isFinite(x.v);});});}
  const now=new Date(),mid=new Date(now.getFullYear()-1,now.getMonth(),now.getDate()),from=new Date(now.getFullYear()-2,now.getMonth(),now.getDate()),midPrev=new Date(mid.getTime()-86400000);
  return get(from,midPrev).catch(function(){return [];}).then(function(oldRows){
    return get(mid,now).catch(function(){return [];}).then(function(newRows){return [oldRows,newRows];});
  }).then(function(parts){const byDay={};parts[0].concat(parts[1]).forEach(function(r){byDay[ymd(r.t)]=r;});const rows=Object.keys(byDay).map(function(k){return byDay[k];}).sort(function(a,b){return a.t-b.t;});_wlSparkCache[cd]={rows:rows,ts:Date.now()};return build(rows);}).catch(function(){return '';});
}
function _wlYear(cd, cur){   // 최근 12개월 최저~최고 변동폭 중 현재 수위의 상대 위치
  if(!HRFCO_KEY||!isFinite(cur)) return Promise.resolve('');
  const build=function(vals){
    if(!vals||vals.length<60) return '';
    const mn=Math.min.apply(null,vals), mx=Math.max.apply(null,vals);
    if(mx-mn<0.01) return '';
    const rel=((cur-mn)/(mx-mn))*100;
    const pos=Math.max(0,Math.min(100,rel));
    const fromMin=cur-mn, toMax=mx-cur;
    const minText=fromMin>=0?'최저 대비 +'+fromMin.toFixed(2)+'m':'최저보다 '+Math.abs(fromMin).toFixed(2)+'m 낮음';
    const maxText=toMax>=0?'최고까지 '+toMax.toFixed(2)+'m':'최고보다 '+Math.abs(toMax).toFixed(2)+'m 높음';
    const lab=rel>100?['최근 최고 초과','#e53935']:rel<0?['최근 최저 미만','#1565c0']:rel>=80?['높은 편','#e53935']:rel>=60?['다소 높은 편','#fb8c00']:rel>=20?['중간 범위','#2e7d32']:['낮은 편','#1565c0'];
    return '<div style="margin-top:7px">'
      +'<div style="position:relative;height:8px;border-radius:4px;background:linear-gradient(90deg,#90caf9,#a5d6a7,#ffcc80,#ef9a9a)">'
      +'<span style="position:absolute;left:'+pos.toFixed(1)+'%;top:-3px;transform:translateX(-50%);width:3px;height:14px;background:#263238;border-radius:2px"></span></div>'
      +'<small style="color:#667;display:block;margin-top:2px;white-space:normal;overflow-wrap:anywhere">최근 12개월 '+mn.toFixed(2)+'~'+mx.toFixed(2)+'m</small>'
      +'<div class="wl-year-meta"><b style="color:'+lab[1]+'">현재 '+lab[0]+'</b><span>변동폭의 '+rel.toFixed(0)+'% 위치</span><span>'+minText+'</span><span>'+maxText+'</span></div></div>';
  };
  const c=_wlYrCache[cd];
  if(c && Date.now()-c.ts<3600000) return Promise.resolve(build(c.vals));
  function ymd(d){ return d.getFullYear()+('0'+(d.getMonth()+1)).slice(-2)+('0'+d.getDate()).slice(-2); }
  const now=new Date(), from=new Date(now.getFullYear()-1,now.getMonth(),now.getDate());
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/1D/'+cd+'/'+ymd(from)+'/'+ymd(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const vals=(j.content||[]).map(function(x){return parseFloat(x.wl);}).filter(isFinite);
      _wlYrCache[cd]={vals:vals,ts:Date.now()}; return build(vals); })
    .catch(function(){ return ''; });
}
const waterLevelLayer=L.layerGroup(WLSTN.map(function(s){
  const m=L.marker([s.lat,s.lng],{icon:L.divIcon({className:'wl-div',html:'<span class="wl-badge">💧</span>',iconSize:null}),pane:'wlPane'});
  m.bindPopup('<b>💧 '+pmEsc(s.nm)+'</b><br><span class="wl-loading">수위 조회 중…</span>',{minWidth:220});
  m.on('click',function(){
    _wlGet(s).then(function(rec){
      let h='<b>💧 '+pmEsc(s.nm)+'</b><br>';
      if(rec&&rec.wl&&isFinite(parseFloat(rec.wl))){ const st=_wlStage(rec.wl,s);
        h+='<span style="font-size:19px;font-weight:800">'+parseFloat(rec.wl).toFixed(2)+' m</span> '
          +'<span style="background:'+st[1]+';color:#fff;border-radius:9px;padding:1px 8px;font-size:11.5px;font-weight:700;vertical-align:3px">'+st[0]+'</span>';
        if(isFinite(parseFloat(rec.fw))) h+='<br><small>유량 '+parseFloat(rec.fw).toFixed(1)+' ㎥/s</small>';
        h+='<br><small style="color:#889">'+_wlTime(rec.t)+' 관측'+(rec.src&&rec.src!=='10M'?' · '+rec.src:'')+(rec.cd&&rec.cd!==s.cd?' · 대체 '+rec.cd:'')+'</small>';
        const ths=[]; if(parseFloat(s.att)) ths.push('관심 '+s.att); if(parseFloat(s.alm)) ths.push('경계 '+s.alm);
        if(ths.length) h+='<br><small style="color:#aab">기준: '+ths.join(' · ')+'m</small>';
        h+='<div id="wlTrend_'+s.cd+'"></div><div id="wlSpark_'+s.cd+'"><small style="color:#889">24개월 수위 불러오는 중…</small></div><div id="wlYr_'+s.cd+'"></div>';
      } else h+='<span style="color:#999"><b>N/A</b> · 관측값 없음</span>';
      m.setPopupContent(h);
      const qcd=(rec&&rec.cd)||s.cd;
      _wlTrend(qcd).then(function(svg){ const el=document.getElementById('wlTrend_'+s.cd); if(el&&svg) el.innerHTML=svg; });
      if(rec){_wlSpark24M(s,qcd).then(function(html){const el=document.getElementById('wlSpark_'+s.cd);if(el)el.innerHTML=html||'<small style="color:#999">24개월 수위 자료 없음</small>';});_wlYear(qcd, parseFloat(rec.wl)).then(function(html){ const el=document.getElementById('wlYr_'+s.cd); if(el&&html) el.innerHTML=html; });}
    }).catch(function(){ m.setPopupContent('<b>💧 '+pmEsc(s.nm)+'</b><br><span style="color:#999">수위 서비스 연결 실패</span>'); });
  });
  return m;
}));

// ---- 호수·댐 저수위 레이어(HRFCO dam/list, 기본 OFF) ----
const _damCache={}, _damYrCache={}, _damSparkCache={}, _damDayCache={};
function _damRecent1H(cd){
  if(!HRFCO_KEY) return Promise.resolve(null);
  const now=new Date(), from=new Date(now.getTime()-48*3600*1000);
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/1H/'+cd+'/'+_hrfcoYmdh(from)+'/'+_hrfcoYmdh(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const rec=(j.content||[]).filter(function(x){return parseFloat(x.swl)>0;})[0]; return rec?{swl:rec.swl,inf:rec.inf,tototf:rec.tototf,t:rec.ymdhm,src:'1H'}:null; })
    .catch(function(){ return null; });
}
function _damRecent1D(cd){
  if(!HRFCO_KEY) return Promise.resolve(null);
  const now=new Date(), from=new Date(now.getTime()-14*86400000);
  function ymd(d){ return d.getFullYear()+('0'+(d.getMonth()+1)).slice(-2)+('0'+d.getDate()).slice(-2); }
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/1D/'+cd+'/'+ymd(from)+'/'+ymd(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const rec=(j.content||[]).filter(function(x){return parseFloat(x.swl)>0;})[0]; return rec?{swl:rec.swl,inf:rec.inf,tototf:rec.tototf,t:rec.ymdhm||rec.ymd,src:'1D'}:null; })
    .catch(function(){ return null; });
}
function _damGet(d){
  const c=_damCache[d.cd]; if(c && Date.now()-c.ts<600000) return Promise.resolve(c.rec);
  const direct=HRFCO_KEY
    ? fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/10M/'+d.cd+'.json')
        .then(function(r){return r.json();})
        .then(function(j){ const rec=(j.content||[])[0]; return (rec&&parseFloat(rec.swl)>0)?{swl:rec.swl,inf:rec.inf,tototf:rec.tototf,t:rec.ymdhm,src:'10M'}:null; })
    : Promise.resolve(null);
  return direct.catch(function(){ return null; })
    .then(function(rec){ return rec || _damRecent1H(d.cd); })
    .then(function(rec){ return rec || _damRecent1D(d.cd); })
    .then(function(rec){ _damCache[d.cd]={rec:rec,ts:Date.now()}; return rec; });
}
function _damYear(d, cur){
  if(!HRFCO_KEY||!isFinite(cur)) return Promise.resolve('');
  const build=function(vals){
    if(!vals||vals.length<60) return '';
    const mn=Math.min.apply(null,vals), mx=Math.max.apply(null,vals);
    if(mx-mn<0.01) return '';
    const pct=Math.round(vals.filter(function(v){return v<=cur;}).length/vals.length*100);
    const pos=Math.max(0,Math.min(100,pct));
    const rel=((cur-mn)/(mx-mn))*100;
    const lab=pct>=80?['매우 높은 편','#e53935']:pct>=60?['높은 편','#fb8c00']:pct>=20?['보통 범위','#2e7d32']:['낮은 편','#1565c0'];
    return '<div style="margin-top:7px">'
      +'<div style="position:relative;height:8px;border-radius:4px;background:linear-gradient(90deg,#90caf9,#a5d6a7,#ffcc80,#ef9a9a)">'
      +'<span style="position:absolute;left:'+pos.toFixed(1)+'%;top:-3px;transform:translateX(-50%);width:3px;height:14px;background:#263238;border-radius:2px"></span></div>'
      +'<small style="color:#889;display:block;margin-top:2px;white-space:normal;overflow-wrap:anywhere">최근 1년 저수위 범위 '+mn.toFixed(2)+'~'+mx.toFixed(2)+'m</small>'
      +'<div class="wl-year-meta"><b style="color:'+lab[1]+'">'+lab[0]+'</b><span>최저 대비 +'+Math.max(0,cur-mn).toFixed(2)+'m</span><span>최고 대비 -'+Math.max(0,mx-cur).toFixed(2)+'m</span><span>'+rel.toFixed(0)+'% 지점</span></div></div>';
  };
  const c=_damYrCache[d.cd];
  if(c && Date.now()-c.ts<3600000) return Promise.resolve(build(c.vals));
  function ymd(x){ return x.getFullYear()+('0'+(x.getMonth()+1)).slice(-2)+('0'+x.getDate()).slice(-2); }
  const now=new Date(), from=new Date(now.getTime()-365*86400000);
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/1D/'+d.cd+'/'+ymd(from)+'/'+ymd(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const vals=(j.content||[]).map(function(x){return parseFloat(x.swl);}).filter(function(v){return isFinite(v)&&v>0;});
      _damYrCache[d.cd]={vals:vals,ts:Date.now()}; return build(vals); })
    .catch(function(){ return ''; });
}
function _damSpark24H(d){
  if(!HRFCO_KEY) return Promise.resolve('');
  const build=function(rows){
    rows=(rows||[]).filter(function(x){return x&&isFinite(x.v)&&x.v>0&&x.t;}).sort(function(a,b){return a.t-b.t;});
    if(rows.length<4) return '';
    const vals=rows.map(function(x){return x.v;});
    const mn=Math.min.apply(null,vals), mx=Math.max.apply(null,vals), rng=(mx-mn)||0.01;
    const W=210,H=38,padL=3,padR=3,padT=5,padB=10,plotW=W-padL-padR,plotH=H-padT-padB;
    const first=rows[0].t.getTime(), last=rows[rows.length-1].t.getTime(), span=(last-first)||1;
    const xOf=function(t){ return padL+(t.getTime()-first)/span*plotW; };
    const yOf=function(v){ return padT+plotH-(v-mn)/rng*plotH; };
    const pts=rows.map(function(r){return xOf(r.t).toFixed(1)+','+yOf(r.v).toFixed(1);}).join(' ');
    const dlt=vals[vals.length-1]-vals[0];
    const arrow=Math.abs(dlt)<0.02?'─ 보합':(dlt>0?'<span style="color:#e53935">▲ +'+dlt.toFixed(2)+'m</span>':'<span style="color:#1565c0">▼ '+dlt.toFixed(2)+'m</span>');
    return '<div style="margin-top:8px"><small style="color:#667;font-weight:700">지난 24시간 저수위</small>'
      +'<svg width="'+W+'" height="'+H+'" viewBox="0 0 '+W+' '+H+'" style="display:block;margin-top:2px;max-width:100%">'
      +'<rect x="0" y="0" width="'+W+'" height="'+H+'" rx="6" fill="#f7fafb"/>'
      +'<polyline points="'+pts+'" fill="none" stroke="#00acc1" stroke-width="1.8"/>'
      +'<circle cx="'+xOf(rows[rows.length-1].t).toFixed(1)+'" cy="'+yOf(vals[vals.length-1]).toFixed(1)+'" r="2.2" fill="#263238"/>'
      +'</svg><small style="color:#889">24시간 변화 '+arrow+' · 범위 '+mn.toFixed(2)+'~'+mx.toFixed(2)+'m</small></div>';
  };
  const c=_damDayCache[d.cd];
  if(c && Date.now()-c.ts<600000) return Promise.resolve(build(c.rows));
  function parseHour(s){ s=String(s||''); if(s.length<10) return null; return new Date(+s.slice(0,4),+s.slice(4,6)-1,+s.slice(6,8),+s.slice(8,10)); }
  const now=new Date(), from=new Date(now.getTime()-24*3600*1000);
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/1H/'+d.cd+'/'+_hrfcoYmdh(from)+'/'+_hrfcoYmdh(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){ const rows=(j.content||[]).map(function(x){return {t:parseHour(x.ymdhm),v:parseFloat(x.swl)};}).filter(function(x){return x.t&&isFinite(x.v)&&x.v>0;});
      _damDayCache[d.cd]={rows:rows,ts:Date.now()}; return build(rows); })
    .catch(function(){ return ''; });
}
function _damSpark24M(d){
  if(!HRFCO_KEY) return Promise.resolve('');
  const build=function(rows){
    rows=(rows||[]).filter(function(x){return x&&isFinite(x.v)&&x.v>0&&x.t;}).sort(function(a,b){return a.t-b.t;});
    if(rows.length<120) return '';
    const vals=rows.map(function(x){return x.v;});
    const mn=Math.min.apply(null,vals), mx=Math.max.apply(null,vals);
    const fld=parseFloat(d.fld),pfh=parseFloat(d.pfh),ref=isFinite(fld)?fld:(isFinite(pfh)?pfh:NaN),refName=isFinite(fld)?'제한수위':(isFinite(pfh)?'계획홍수위':'');
    const axisMin=mn,axisMax=Math.max(mx,isFinite(ref)?ref:mx),rng=(axisMax-axisMin)||0.01;
    const W=210,H=54,padL=3,padR=3,padT=5,padB=15,plotW=W-padL-padR,plotH=H-padT-padB;
    const first=rows[0].t.getTime(), last=rows[rows.length-1].t.getTime(), span=(last-first)||1;
    const xOf=function(t){ return padL+(t.getTime()-first)/span*plotW; };
    const yOf=function(v){ return padT+plotH-(v-axisMin)/rng*plotH; };
    const pts=rows.map(function(r){ return xOf(r.t).toFixed(1)+','+yOf(r.v).toFixed(1); }).join(' ');
    let ticks='', labs='';
    const cursor=new Date(rows[0].t.getFullYear(), rows[0].t.getMonth(), 1);
    while(cursor<=rows[rows.length-1].t){
      const x=xOf(cursor), quarter=cursor.getMonth()%3===0;
      if(x>=padL-1&&x<=W-padR+1){
        ticks+='<line x1="'+x.toFixed(1)+'" y1="'+padT+'" x2="'+x.toFixed(1)+'" y2="'+(padT+plotH+(quarter?3:0))+'" stroke="'+(quarter?'#cbd5da':'#e8edef')+'" stroke-width="'+(quarter?'1':'.7')+'"/>';
        if(quarter) labs+='<text x="'+x.toFixed(1)+'" y="'+(H-3)+'" text-anchor="middle" font-size="7" fill="#789">'+String(cursor.getFullYear()).slice(2)+'.'+(cursor.getMonth()+1)+'</text>';
      }
      cursor.setMonth(cursor.getMonth()+1);
    }
    const cur=vals[vals.length-1], dlt=cur-vals[0];
    const dTxt=Math.abs(dlt)<0.05?'보합':(dlt>0?'+'+dlt.toFixed(1)+'m':dlt.toFixed(1)+'m');
    const months=Math.max(1,Math.round((rows[rows.length-1].t-rows[0].t)/(30.4375*86400000)));
    const period=rows[0].t.getFullYear()+'.'+(rows[0].t.getMonth()+1)+'~'+rows[rows.length-1].t.getFullYear()+'.'+(rows[rows.length-1].t.getMonth()+1);
    let refLine='';
    if(isFinite(ref)&&ref>=axisMin&&ref<=axisMax){const ry=yOf(ref);refLine='<line x1="'+padL+'" y1="'+ry.toFixed(1)+'" x2="'+(W-padR)+'" y2="'+ry.toFixed(1)+'" stroke="#c62828" stroke-width="1" stroke-dasharray="3 3"/><text x="'+(W-padR-1)+'" y="'+Math.min(H-padB-1,ry+7).toFixed(1)+'" text-anchor="end" font-size="7" fill="#b71c1c">'+refName+'</text>';}
    return '<div style="margin-top:8px"><small style="color:#667;font-weight:700">지난 '+months+'개월 저수위 추이</small>'
      +'<svg width="'+W+'" height="'+H+'" viewBox="0 0 '+W+' '+H+'" style="display:block;margin-top:2px;max-width:100%">'
      +'<rect x="0" y="0" width="'+W+'" height="'+H+'" rx="6" fill="#f7fafb"/>'
      +ticks+refLine+'<polyline points="'+pts+'" fill="none" stroke="#1976d2" stroke-width="1.7"/>'
      +'<circle cx="'+xOf(rows[rows.length-1].t).toFixed(1)+'" cy="'+yOf(cur).toFixed(1)+'" r="2.3" fill="#263238"/>'
      +labs+'</svg>'
      +'<small style="color:#889;display:block;margin-top:1px">'+period+' · 실제 범위 '+mn.toFixed(2)+'~'+mx.toFixed(2)+'m · 변화 '+dTxt+(isFinite(ref)?' · 축 상단 '+refName+' '+ref.toFixed(2)+'m':'')+'</small></div>';
  };
  const c=_damSparkCache[d.cd];
  if(c && Date.now()-c.ts<3600000) return Promise.resolve(build(c.rows));
  function ymd(x){ return x.getFullYear()+('0'+(x.getMonth()+1)).slice(-2)+('0'+x.getDate()).slice(-2); }
  function parseDay(s){ s=String(s||''); if(s.length<8) return null; return new Date(+s.slice(0,4), +s.slice(4,6)-1, +s.slice(6,8)); }
  function rowsFrom(j){ return (j.content||[]).map(function(x){return {t:parseDay(x.ymdhm||x.ymd),v:parseFloat(x.swl)};}).filter(function(x){return x.t&&isFinite(x.v)&&x.v>0;}); }
  function get(a,b){ return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/dam/list/1D/'+d.cd+'/'+ymd(a)+'/'+ymd(b)+'.json').then(function(r){return r.json();}).then(rowsFrom); }
  const now=new Date(), mid=new Date(now.getFullYear()-1,now.getMonth(),now.getDate()), from=new Date(now.getFullYear()-2,now.getMonth(),now.getDate()), midPrev=new Date(mid.getTime()-86400000);
  return Promise.all([get(from,midPrev),get(mid,now)])
    .then(function(parts){ const byDay={}; parts[0].concat(parts[1]).forEach(function(r){ byDay[ymd(r.t)]=r; });
      const rows=Object.keys(byDay).map(function(k){return byDay[k];}).sort(function(a,b){return a.t-b.t;});
      _damSparkCache[d.cd]={rows:rows,ts:Date.now()}; return build(rows); })
    .catch(function(){ return ''; });
}
function _damPopupHtml(d, rec){
  let h='<b>🏞️ '+pmEsc(d.lake)+'</b> <small style="color:#889">('+pmEsc(d.nm)+')</small><br>';
  if(!rec||!isFinite(parseFloat(rec.swl))) return h+'<span style="color:#999">저수위 조회 실패</span>';
  const swl=parseFloat(rec.swl), pfh=parseFloat(d.pfh), fld=parseFloat(d.fld);
  h+='<span style="font-size:19px;font-weight:800">'+swl.toFixed(2)+' EL.m</span>';
  h+='<br><small style="color:#889">'+_wlTime(rec.t)+' 관측'+(rec.src&&rec.src!=='10M'?' · '+rec.src:'')+'</small>';
  if(isFinite(parseFloat(rec.inf))||isFinite(parseFloat(rec.tototf))){
    h+='<br><small>유입 '+(isFinite(parseFloat(rec.inf))?parseFloat(rec.inf).toFixed(1):'-')+' ㎥/s · 방류 '+(isFinite(parseFloat(rec.tototf))?parseFloat(rec.tototf).toFixed(1):'-')+' ㎥/s</small>';
  }
  const refs=[];
  const fldTip='<span class="info-tip" tabindex="0" data-tip="홍수기 댐 운영에서 홍수 조절 용량을 확보하기 위해 목표로 삼는 상한 수위입니다. 현재 저수위가 이 값에 가까울수록 여유가 줄어듭니다.">?</span>';
  const pfhTip='<span class="info-tip" tabindex="0" data-tip="댐 설계상 홍수 때 물이 도달할 수 있다고 보는 기준 수위입니다. 일반 운항 판단에는 제한수위와 현재 방류량을 더 우선해서 봅니다.">?</span>';
  if(isFinite(fld)) refs.push('제한수위'+fldTip+'까지 '+(fld-swl).toFixed(2)+'m');
  if(isFinite(pfh)) refs.push('계획홍수위'+pfhTip+'까지 '+(pfh-swl).toFixed(2)+'m');
  if(refs.length) h+='<br><small style="color:#aab">'+refs.join(' · ')+'</small>';
  h+='<div id="damSpark_'+d.cd+'"></div><div id="damDay_'+d.cd+'"></div><div id="damYr_'+d.cd+'"></div>';
  return h;
}
const damLevelLayer=L.layerGroup(DAMS.map(function(d){
  const m=L.marker([d.lat,d.lng],{icon:L.divIcon({className:'dam-div',html:'<span class="dam-badge">🏞️</span>',iconSize:null}),pane:'damPane'});
  m.bindPopup('<b>🏞️ '+pmEsc(d.lake)+'</b><br><span class="wl-loading">댐 저수위 조회 중…</span>',{minWidth:210});
  m.on('click',function(){
    _damGet(d).then(function(rec){
      m.setPopupContent(_damPopupHtml(d,rec));
      if(rec){
        _damSpark24M(d).then(function(html){ const el=document.getElementById('damSpark_'+d.cd); if(el&&html) el.innerHTML=html; });
        _damSpark24H(d).then(function(html){ const el=document.getElementById('damDay_'+d.cd); if(el&&html) el.innerHTML=html; });
        _damYear(d, parseFloat(rec.swl)).then(function(html){ const el=document.getElementById('damYr_'+d.cd); if(el&&html) el.innerHTML=html; });
      }
    }).catch(function(){ m.setPopupContent('<b>🏞️ '+pmEsc(d.lake)+'</b><br><span style="color:#999">댐 저수위 조회 실패</span>'); });
  });
  return m;
}));

// ---- 수위관측 CCTV 레이어(기본 OFF, 정적 지점 목록 + 공식 팝업 링크) ----
const cctvLayer=L.layerGroup();
let _cctvLoaded=false, _cctvLoading=false;
function _cctvViewUrl(x){
  const now=new Date(), m=Math.floor(now.getMinutes()/10)*10;
  const y=now.getFullYear()+('0'+(now.getMonth()+1)).slice(-2)+('0'+now.getDate()).slice(-2)+('0'+now.getHours()).slice(-2)+('0'+m).slice(-2);
  return 'https://n.flood.go.kr/main/cctvView.do?obscd='+encodeURIComponent(x.cd)+'&ymdhm='+encodeURIComponent(y)+'&fcodvcd='+encodeURIComponent(x.fcodvcd||'');
}
function loadCctv(){
  if(_cctvLoaded||_cctvLoading) return;
  _cctvLoading=true;
  (CCTVS||[]).forEach(function(x){
    const url=_cctvViewUrl(x);
    const h='<b>📹 '+pmEsc(x.nm)+'</b><br><small style="color:#889">홍수정보시스템 수위관측 CCTV</small>'
      +'<br><a href="'+url+'" target="_blank" rel="noopener">CCTV 보기</a>';
    L.marker([x.lat,x.lng],{icon:L.divIcon({className:'cctv-div',html:'<span class="cctv-badge">🎦</span>',iconSize:[30,30],iconAnchor:[15,15]}),pane:'cctvPane'})
      .bindPopup(h,{minWidth:180}).addTo(cctvLayer);
  });
  _cctvLoaded=true; _cctvLoading=false;
}
map.on('overlayadd', function(e){ if(e&&e.layer===cctvLayer) loadCctv(); });

// ---- 전국 다이소 지점(공식 매장검색 스냅샷, 기본 ON·줌≥10 지연 로드) ----
const DAISO_MARKER_SVG='<svg viewBox="0 0 52 52" aria-label="다이소"><circle cx="26" cy="26" r="23" fill="#fff" stroke="#e31b3d" stroke-width="4"/><circle cx="39" cy="12" r="7" fill="#e31b3d" stroke="#fff" stroke-width="2"/><path d="M18 17h14v5H23v9h9v5H18ZM35 15h5v7h5v5h-5v11h-5Z" fill="#e31b3d"/></svg>';
const daisoLayer=L.layerGroup().addTo(map);
let _daisoFeatures=null,_daisoMeta={},_daisoLoading=null;
const Z_DAISO=10,Z_DAISO_INDIVIDUAL=14;
function _daisoIcon(){return L.divIcon({className:'daiso-div',html:'<span class="daiso-pin">'+DAISO_MARKER_SVG+'</span>',iconSize:[34,34],iconAnchor:[17,17]});}
function _daisoClusterIcon(n){return L.divIcon({className:'daiso-div',html:'<span class="daiso-cluster">'+n+'</span>',iconSize:[38,38],iconAnchor:[19,19]});}
function _daisoPopup(f){
  const p=f.properties||{},c=f.geometry.coordinates,n='다이소 '+(p.name||'매장'),phone=p.phone?'<br><a href="tel:'+String(p.phone).replace(/[^0-9+]/g,'')+'">'+pmEsc(p.phone)+'</a>':'',hours=p.hours?'<br><small>영업시간 '+pmEsc(p.hours)+'</small>':'',asof=_daisoMeta.asOf?'<br><small style="color:#889">공식 매장검색 · '+pmEsc(_daisoMeta.asOf)+' 기준</small>':'';
  return '<b>'+pmEsc(n)+'</b><br>'+pmEsc(p.address||'')+phone+hours+asof+extLinks(c[1],c[0],n,false)+'<br><a href="https://www.daiso.co.kr/cs/shop" target="_blank" rel="noopener">공식 매장정보 확인</a>';
}
function _addDaisoMarker(f){
  const c=f.geometry.coordinates,p=f.properties||{},m=L.marker([c[1],c[0]],{icon:_daisoIcon(),pane:'markerPane'}).bindTooltip(pmEsc('다이소 '+(p.name||'매장')),{direction:'top',offset:[0,-16]});
  m.bindPopup(_daisoPopup(f),{minWidth:220,maxWidth:310}).addTo(daisoLayer);
}
function _renderDaiso(){
  daisoLayer.clearLayers();if(!_daisoFeatures||!map.hasLayer(daisoLayer)||map.getZoom()<Z_DAISO)return;
  const bounds=map.getBounds().pad(.08),visible=_daisoFeatures.filter(function(f){const c=f.geometry.coordinates;return bounds.contains([c[1],c[0]]);});
  if(map.getZoom()>=Z_DAISO_INDIVIDUAL){visible.forEach(_addDaisoMarker);return;}
  const cells={};visible.forEach(function(f){const c=f.geometry.coordinates,p=map.latLngToContainerPoint([c[1],c[0]]),key=Math.floor(p.x/140)+':'+Math.floor(p.y/140);(cells[key]||(cells[key]=[])).push(f);});
  Object.keys(cells).forEach(function(key){const fs=cells[key];if(fs.length===1){_addDaisoMarker(fs[0]);return;}const ll=fs.map(function(f){const c=f.geometry.coordinates;return[c[1],c[0]];}),center=L.latLngBounds(ll).getCenter(),m=L.marker(center,{icon:_daisoClusterIcon(fs.length),pane:'markerPane'}).bindTooltip('다이소 '+fs.length+'곳',{direction:'top'});m.on('click',function(){const b=L.latLngBounds(ll);if(b.getNorthEast().equals(b.getSouthWest()))map.setView(center,Math.min(15,map.getZoom()+2));else map.fitBounds(b.pad(.2),{maxZoom:14});});m.addTo(daisoLayer);});
}
function _loadDaiso(){
  if(_daisoFeatures)return Promise.resolve(_daisoFeatures);if(_daisoLoading)return _daisoLoading;
  _daisoLoading=fetch('./daiso_stores.geojson?v='+DATAVER.daiso).then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json();}).then(function(fc){_daisoFeatures=fc.features||[];_daisoMeta=fc.metadata||{};return _daisoFeatures;}).finally(function(){_daisoLoading=null;});return _daisoLoading;
}
function _daisoZoomGate(){if(!map.hasLayer(daisoLayer)||map.getZoom()<Z_DAISO){daisoLayer.clearLayers();return;}_loadDaiso().then(_renderDaiso).catch(function(){_offToast('다이소 지점 데이터를 불러오지 못했습니다');});}
map.on('overlayadd',function(e){if(e&&e.layer===daisoLayer)_daisoZoomGate();});
map.on('overlayremove',function(e){if(e&&e.layer===daisoLayer)daisoLayer.clearLayers();});
map.on('zoomend moveend',_daisoZoomGate);

// ---- 전국 농협하나로마트(공식 전국마트찾기 스냅샷, A안·기본 ON·줌≥10 지연 로드) ----
const HANARO_MARKER_SVG='<svg viewBox="0 0 52 52" aria-label="농협하나로마트"><circle cx="26" cy="26" r="23" fill="#168447" stroke="#fff" stroke-width="3"/><path d="M15 25h22l-3 15H18Z" fill="#fff"/><path d="M20 26c0-7 12-7 12 0" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/><circle cx="22" cy="24" r="4" fill="#ffd54f"/><circle cx="30" cy="23" r="4" fill="#8bc34a"/><path d="M30 18q4-5 8-2-3 4-8 4Z" fill="#d7f3dc"/></svg>';
const hanaroLayer=L.layerGroup().addTo(map);
let _hanaroFeatures=null,_hanaroMeta={},_hanaroLoading=null;
const Z_HANARO=10,Z_HANARO_INDIVIDUAL=14;
function _hanaroIcon(){return L.divIcon({className:'hanaro-div',html:'<span class="hanaro-pin">'+HANARO_MARKER_SVG+'</span>',iconSize:[34,34],iconAnchor:[17,17]});}
function _hanaroClusterIcon(n){return L.divIcon({className:'hanaro-div',html:'<span class="hanaro-cluster">'+n+'</span>',iconSize:[38,38],iconAnchor:[19,19]});}
function _hanaroPopup(f){
  const p=f.properties||{},c=f.geometry.coordinates,n=p.name||'하나로마트',address=p.address||[p.region,p.district].filter(Boolean).join(' '),phone=p.phone?'<br><a href="tel:'+String(p.phone).replace(/[^0-9+]/g,'')+'">'+pmEsc(p.phone)+'</a>':'',hours=p.hours?'<br><small>영업시간 '+pmEsc(p.hours)+'</small>':'',asof=_hanaroMeta.asOf?'<br><small style="color:#889">공식 전국마트찾기 · '+pmEsc(_hanaroMeta.asOf)+' 기준</small>':'';
  return '<b>'+pmEsc(n)+'</b><br>'+pmEsc(address)+phone+hours+asof+extLinks(c[1],c[0],n,false)+'<br><a href="https://www.nhhanaro.co.kr/nahh_70005.do?id=nahh001_010100000000" target="_blank" rel="noopener">공식 매장정보 확인</a>';
}
function _addHanaroMarker(f){const c=f.geometry.coordinates,p=f.properties||{},m=L.marker([c[1],c[0]],{icon:_hanaroIcon(),pane:'markerPane'}).bindTooltip(pmEsc(p.name||'하나로마트'),{direction:'top',offset:[0,-16]});m.bindPopup(_hanaroPopup(f),{minWidth:220,maxWidth:310}).addTo(hanaroLayer);}
function _renderHanaro(){
  hanaroLayer.clearLayers();if(!_hanaroFeatures||!map.hasLayer(hanaroLayer)||map.getZoom()<Z_HANARO)return;
  const bounds=map.getBounds().pad(.08),visible=_hanaroFeatures.filter(function(f){const c=f.geometry.coordinates;return bounds.contains([c[1],c[0]]);});
  if(map.getZoom()>=Z_HANARO_INDIVIDUAL){visible.forEach(_addHanaroMarker);return;}
  const cells={};visible.forEach(function(f){const c=f.geometry.coordinates,p=map.latLngToContainerPoint([c[1],c[0]]),key=Math.floor(p.x/140)+':'+Math.floor(p.y/140);(cells[key]||(cells[key]=[])).push(f);});
  Object.keys(cells).forEach(function(key){const fs=cells[key];if(fs.length===1){_addHanaroMarker(fs[0]);return;}const ll=fs.map(function(f){const c=f.geometry.coordinates;return[c[1],c[0]];}),center=L.latLngBounds(ll).getCenter(),m=L.marker(center,{icon:_hanaroClusterIcon(fs.length),pane:'markerPane'}).bindTooltip('하나로마트 '+fs.length+'곳',{direction:'top'});m.on('click',function(){const b=L.latLngBounds(ll);if(b.getNorthEast().equals(b.getSouthWest()))map.setView(center,Math.min(15,map.getZoom()+2));else map.fitBounds(b.pad(.2),{maxZoom:14});});m.addTo(hanaroLayer);});
}
function _loadHanaro(){if(_hanaroFeatures)return Promise.resolve(_hanaroFeatures);if(_hanaroLoading)return _hanaroLoading;_hanaroLoading=fetch('./hanaro_stores.geojson?v='+DATAVER.hanaro).then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json();}).then(function(fc){_hanaroFeatures=fc.features||[];_hanaroMeta=fc.metadata||{};return _hanaroFeatures;}).finally(function(){_hanaroLoading=null;});return _hanaroLoading;}
function _hanaroZoomGate(){if(!map.hasLayer(hanaroLayer)||map.getZoom()<Z_HANARO){hanaroLayer.clearLayers();return;}_loadHanaro().then(_renderHanaro).catch(function(){_offToast('하나로마트 지점 데이터를 불러오지 못했습니다');});}
map.on('overlayadd',function(e){if(e&&e.layer===hanaroLayer)_hanaroZoomGate();});
map.on('overlayremove',function(e){if(e&&e.layer===hanaroLayer)hanaroLayer.clearLayers();});
map.on('zoomend moveend',_hanaroZoomGate);

// ---- 레이어 + 범례 통합 패널 ----
function _sw(c){ return '<span class="sw" style="background:'+c+'"></span>'; }
const _ov = {};
// 상수원보호·수상레저금지: 외부 fetch 지연 로드 → 컨트롤엔 빈 placeholder 등록(체크박스용). 실제 면은 줌게이트가 add/remove.
const _protectPH = L.layerGroup(), _wlzPH = L.layerGroup(), _waterplayPH = L.layerGroup();
function _lcTag(group){return '<i class="lc-group-tag" data-lc-group="'+group+'"></i>';}
_ov[_lcTag('safety')+_sw('rgba(229,57,53,.45)')+'상수원보호'] = _protectPH;
_ov[_lcTag('safety')+_sw('rgba(255,152,0,.5)')+'수상레저금지'] = _wlzPH;
_ov[_lcTag('safety')+'물놀이관리지역<span class="wp-key-note">(<span class="wp-key-dot" aria-hidden="true"></span>일반 · <span class="wp-key-dot risk" aria-hidden="true"></span>위험)</span>'] = _waterplayPH;
_ov[_lcTag('canoe')+'<span class="sw sw-course"></span>🛶 카누잉 코스'] = allCoursesGroup;   // 코스 전체 단일 토글
_ov[_lcTag('canoe')+_sw('#ec407a')+'카누명소'] = famousLayer;
_ov[_lcTag('canoe')+_sw('#2196f3')+'런칭/랜딩'] = canoeLayer;
_ov[_lcTag('canoe')+'<span class="rv-sw">⚠️</span>지형지물·보'] = obstacleLayer;     // 기본 ON, 줌≥12 표시
_ov[_lcTag('canoe')+'<span class="rv-sw">🛣️</span>로드뷰 구간'] = roadviewLayer;   // 기본 OFF
_ov[_lcTag('water')+'<span class="rv-sw">💧</span>하천'] = waterLevelLayer;        // 수위 묶음, 기본 OFF, 줌≥12 표시
_ov[_lcTag('water')+'<span class="rv-sw">🏞️</span>호수·댐'] = damLevelLayer;      // 수위 묶음, 기본 OFF, 줌≥10 표시
_ov[_lcTag('water')+'<span class="rv-sw">📹</span>CCTV'] = cctvLayer;             // 수위 묶음, 기본 OFF, 줌≥12 표시
_ov[_lcTag('store')+'<span class="daiso-key">다</span>다이소'] = daisoLayer;       // 기본 ON, 줌≥10 표시·저줌 클러스터
_ov[_lcTag('store')+'<span class="hanaro-key">장</span>하나로마트'] = hanaroLayer; // 기본 ON, 줌≥10 표시·저줌 클러스터
const _layerControl=L.control.layers({'일반지도':baseOSM, '위성지도':baseSat, '오프라인 지도':offlineBase}, _ov, {collapsed:false, position:'bottomright'}).addTo(map);
const _legendPrefLayers={
  protect:_protectPH,wlz:_wlzPH,waterplay:_waterplayPH,courses:allCoursesGroup,
  famous:famousLayer,canoe:canoeLayer,obstacles:obstacleLayer,roadview:roadviewLayer,
  waterLevel:waterLevelLayer,damLevel:damLevelLayer,cctv:cctvLayer,daiso:daisoLayer,hanaro:hanaroLayer
};
let _legendPrefsReady=false,_legendPrefsApplying=false,_legendPrefsTouched=false,_legendPrefsTimer=null,_pendingServerLegendPrefs=null,_legendPrefsDesired={};
function _legendPrefsClean(value){const out={};Object.keys(_legendPrefLayers).forEach(function(key){if(value&&typeof value[key]==='boolean')out[key]=value[key];});return out;}
function _legendPrefsStorageKey(){const u=getUser();return u&&u.uid?'mc_legend_prefs_'+String(u.uid).slice(0,40):'';}
function _legendPrefsSnapshot(){const out={},courseRequired=new URLSearchParams(location.search).has('course');Object.keys(_legendPrefLayers).forEach(function(key){out[key]=((key==='courses'&&courseRequired)||(key==='obstacles'&&new URLSearchParams(location.search).has('trail')))&&typeof _legendPrefsDesired[key]==='boolean'?_legendPrefsDesired[key]:map.hasLayer(_legendPrefLayers[key]);});return out;}
function _legendPrefsWriteLocal(prefs){const key=_legendPrefsStorageKey();if(!key)return;try{localStorage.setItem(key,JSON.stringify(_legendPrefsClean(prefs)));}catch(e){}}
function _legendPrefsReadLocal(){const key=_legendPrefsStorageKey();if(!key)return {};try{return _legendPrefsClean(JSON.parse(localStorage.getItem(key)||'{}'));}catch(e){return {};}}
function _applyLegendPrefs(value){
  const prefs=_legendPrefsClean(value),courseRequired=new URLSearchParams(location.search).has('course');Object.assign(_legendPrefsDesired,prefs);_legendPrefsApplying=true;
  Object.keys(_legendPrefLayers).forEach(function(key){if(typeof prefs[key]!=='boolean')return;const layer=_legendPrefLayers[key],wanted=((key==='courses'&&courseRequired)||(key==='obstacles'&&new URLSearchParams(location.search).has('trail')))?true:prefs[key];if(wanted&&!map.hasLayer(layer))map.addLayer(layer);else if(!wanted&&map.hasLayer(layer))map.removeLayer(layer);});
  _legendPrefsApplying=false;if(_layerControl&&_layerControl._update)_layerControl._update();setTimeout(_applyCourseFocus,0);
}
function _sendLegendPrefs(){
  const u=getUser();if(!u||!u.uid)return;const prefs=_legendPrefsSnapshot();_legendPrefsWriteLocal(prefs);
  fetch(WORKER_URL.replace(/\/+$/,'')+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'legend-prefs',id:u.uid,tok:u.tok||'',legendPrefs:prefs})}).then(function(r){return r.ok?r.json():null;}).then(function(d){if(d&&d.profile)_appProfile=d.profile;}).catch(function(){});
}
function _queueLegendPrefsSave(){if(!_legendPrefsReady||_legendPrefsApplying)return;_legendPrefsTouched=true;_legendPrefsDesired=_legendPrefsSnapshot();_legendPrefsWriteLocal(_legendPrefsDesired);clearTimeout(_legendPrefsTimer);_legendPrefsTimer=setTimeout(_sendLegendPrefs,650);}
function _receiveServerLegendPrefs(value){
  const prefs=_legendPrefsClean(value);if(!_legendPrefsReady){_pendingServerLegendPrefs=prefs;return;}if(_legendPrefsTouched){_queueLegendPrefsSave();return;}
  if(Object.keys(prefs).length){_applyLegendPrefs(prefs);_legendPrefsWriteLocal(prefs);}else if(Object.keys(_legendPrefsReadLocal()).length){_queueLegendPrefsSave();}
}
function _organizeLayerLegend(){
  const c=_layerControl&&_layerControl.getContainer(),overlays=c&&c.querySelector('.leaflet-control-layers-overlays');if(!overlays)return;
  const labels=Array.from(overlays.querySelectorAll('label'));
  const definitions=[
    ['안전·규제','safety',''],
    ['카누 지도','canoe',''],
    ['수위','water','lc-water-row'],
    ['편의시설','store','lc-store-row']
  ];
  const used=new Set();overlays.replaceChildren();
  definitions.forEach(function(def){const matches=labels.filter(function(label){const tag=label.querySelector('.lc-group-tag');return tag&&tag.dataset.lcGroup===def[1];});if(!matches.length)return;const section=L.DomUtil.create('div','lc-section',overlays),title=L.DomUtil.create('div','lc-section-title',section),body=L.DomUtil.create('div','lc-section-body '+def[2],section);title.textContent=def[0];matches.forEach(function(label){used.add(label);if(label.querySelector('.wp-key-note'))label.classList.add('lc-waterplay-label');body.appendChild(label);});});
  const rest=labels.filter(function(label){return !used.has(label);});if(rest.length){const section=L.DomUtil.create('div','lc-section',overlays),title=L.DomUtil.create('div','lc-section-title',section),body=L.DomUtil.create('div','lc-section-body',section);title.textContent='관리자';rest.forEach(function(label){body.appendChild(label);});}
}
const _layerControlUpdate=_layerControl._update.bind(_layerControl);_layerControl._update=function(){const result=_layerControlUpdate();_organizeLayerLegend();return result;};
_organizeLayerLegend();
map.on('overlayadd',function(e){
  if(!e||e.layer!==roadviewLayer)return;_offToast('🛣️ 로드뷰 가능 장소를 불러오는 중…');
  Promise.resolve(_loadSecureBounds(true)).then(function(){const n=Object.keys(_roadviewPlaceIds).length;_offToast(n?('🛣️ 불러온 로드뷰 가능 장소 '+n+'곳 표시'):'현재 화면에 표시할 로드뷰 가능 장소가 없거나 자료를 불러오지 못했습니다');});
});
// 관리자 전용 전국 하천 중심선(OSM named river/stream, 기본 OFF, 최초 토글 시 지연 로드)
const _riverAdminGroup=L.layerGroup();
const _riverSearchFocus=L.layerGroup().addTo(map);
const _riverSearchPane=map.createPane('riverSearchPane');_riverSearchPane.style.zIndex='480';_riverSearchPane.style.pointerEvents='none';
const RIVER_SKY_COLOR='#bdeeff',_riverWaveMarks=L.layerGroup();_riverAdminGroup.addLayer(_riverWaveMarks);
let _riverMain=null,_riverStream=null,_riverLoading=null,_riverControlAdded=false,_riverFeatures=[],_riverPopup=null,_riverPopupSeq=0,_riverFocusCtl=null;
function _riverWaveMarker(ll,angle,pane){
  const svg='<span class="river-wave-mark" style="transform:rotate('+(angle-90).toFixed(1)+'deg)"><svg viewBox="0 0 20 12" aria-hidden="true"><path d="M1 7Q5.5 2 10 7T19 7" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/></svg></span>';
  return L.marker(ll,{pane:pane||'overlayPane',interactive:false,keyboard:false,icon:L.divIcon({className:'river-wave-icon',html:svg,iconSize:[20,12],iconAnchor:[10,6]})});
}
function riverWaveLayer(coords,pane,limit){
  const out=L.layerGroup();if(!coords||coords.length<2)return out;
  const seg=[],dist=[];let total=0;
  for(let i=1;i<coords.length;i++){const d=map.distance(coords[i-1],coords[i]);if(!isFinite(d)||d<=0)continue;seg.push([coords[i-1],coords[i],d]);total+=d;dist.push(total);}
  if(!seg.length||total<=0)return out;const count=Math.max(1,Math.min(limit||5,Math.round(total/9000)));
  for(let n=1;n<=count;n++){const target=total*n/(count+1);let i=0;while(i<dist.length-1&&dist[i]<target)i++;const prev=i?dist[i-1]:0,s=seg[i],f=Math.max(0,Math.min(1,(target-prev)/s[2])),ll=[s[0][0]+(s[1][0]-s[0][0])*f,s[0][1]+(s[1][1]-s[0][1])*f];_riverWaveMarker(ll,_courseBearing(s[0],s[1]),pane).addTo(out);}
  return out;
}
function _refreshRiverWaveMarks(){
  _riverWaveMarks.clearLayers();if(!_riverFeatures.length||!map.hasLayer(_riverAdminGroup)||map.getZoom()<9)return;
  const bounds=map.getBounds().pad(.08),seen={},limit=map.getZoom()>=11?120:70,ordered=_riverFeatures.filter(function(f){return (f.properties||{}).kind==='river';}).concat(map.getZoom()>=11?_riverFeatures.filter(function(f){return (f.properties||{}).kind==='stream';}):[]);let count=0;
  for(let n=0;n<ordered.length&&count<limit;n++){const cs=(ordered[n].geometry||{}).coordinates||[];if(cs.length<2)continue;const tries=Math.min(3,Math.max(1,Math.floor(cs.length/18)));for(let j=1;j<=tries&&count<limit;j++){const i=Math.max(1,Math.min(cs.length-1,Math.round((cs.length-1)*j/(tries+1)))),a=cs[i-1],b=cs[i],ll=[b[1],b[0]];if(!bounds.contains(ll))continue;const p=map.latLngToContainerPoint(ll),key=Math.floor(p.x/34)+':'+Math.floor(p.y/26);if(seen[key])continue;seen[key]=1;_riverWaveMarker(ll,_courseBearing([a[1],a[0]],ll)).addTo(_riverWaveMarks);count++;}}
}
function _showRiverFocusBar(name){
  if(!_riverFocusCtl){
    const C=L.Control.extend({options:{position:'topleft'},onAdd:function(){const d=L.DomUtil.create('div','river-focus-bar');d.id='riverFocusBar';d.innerHTML='<span aria-hidden="true">🌊</span><span class="river-focus-name"></span><button class="river-focus-x" type="button" title="물줄기 표시 해제" aria-label="물줄기 표시 해제">×</button>';L.DomEvent.disableClickPropagation(d);L.DomEvent.disableScrollPropagation(d);d.querySelector('button').onclick=function(){clearRiverSearch();};return d;}});_riverFocusCtl=new C();map.addControl(_riverFocusCtl);
  }
  const d=document.getElementById('riverFocusBar');if(!d)return;d.querySelector('.river-focus-name').textContent=name||'선택한 물줄기';d.classList.add('on');
}
function _riverZoomGate(){ if(!_riverStream||!map.hasLayer(_riverAdminGroup)) return; const show=map.getZoom()>=11; if(show&&!_riverAdminGroup.hasLayer(_riverStream))_riverAdminGroup.addLayer(_riverStream); else if(!show&&_riverAdminGroup.hasLayer(_riverStream))_riverAdminGroup.removeLayer(_riverStream);_refreshRiverWaveMarks(); }
function _loadAdminRivers(){
  if(_riverMain) return Promise.resolve(); if(_riverLoading)return _riverLoading;
  _riverLoading=fetch('rivers.geojson?v='+DATAVER.rivers).then(function(r){if(!r.ok)throw 0;return r.json();}).then(function(fc){
    _riverFeatures=fc.features||[];
    const opts=function(kind){return {filter:function(f){return (f.properties||{}).kind===kind;},style:kind==='river'?{color:RIVER_SKY_COLOR,weight:6.5,opacity:.96}:{color:RIVER_SKY_COLOR,weight:4.5,opacity:.88},onEachFeature:function(f,l){const n=(f.properties||{}).name;if(n)l.bindTooltip(pmEsc(n),{sticky:true,direction:'top'});}};};
    _riverMain=L.geoJSON(fc,opts('river')).on('add',_restoreBackgroundPathOrder); _riverStream=L.geoJSON(fc,opts('stream')).on('add',_restoreBackgroundPathOrder); _riverAdminGroup.addLayer(_riverMain); _riverZoomGate();
  }).catch(function(){alert('하천 데이터를 불러오지 못했습니다');}).finally(function(){_riverLoading=null;}); return _riverLoading;
}
function _syncAdminRiverLayer(on){
  if(!_layerControl)return;
  if(on&&!_riverControlAdded){_layerControl.addOverlay(_riverAdminGroup,_sw(RIVER_SKY_COLOR)+'주요 강·하천 '+_adminOnlyBadge());_riverControlAdded=true;}
  else if(!on&&_riverControlAdded){if(map.hasLayer(_riverAdminGroup))map.removeLayer(_riverAdminGroup);_layerControl.removeLayer(_riverAdminGroup);_riverControlAdded=false;}
}
map.on('overlayadd',function(e){if(e.layer===_riverAdminGroup){map.attributionControl.addAttribution('하천 &copy; OpenStreetMap 기여자');_loadAdminRivers().then(_riverZoomGate);}});
map.on('overlayremove',function(e){if(e.layer===_riverAdminGroup)map.attributionControl.removeAttribution('하천 &copy; OpenStreetMap 기여자');});
map.on('zoomend',_riverZoomGate);
map.on('moveend',_refreshRiverWaveMarks);
if(isAdmin())_syncAdminRiverLayer(true);
function _riverSearch(q){
  if(!isAdmin()||!_riverFeatures.length)return [];
  const nq=String(q||'').replace(/\s/g,'').toLowerCase(), groups={};
  _riverFeatures.forEach(function(f){const p=f.properties||{},n=String(p.name||'');if(!n||n.replace(/\s/g,'').toLowerCase().indexOf(nq)<0)return;(groups[n]||(groups[n]=[])).push(f);});
  const names=Object.keys(groups).sort(function(a,b){const ae=a.replace(/\s/g,'').toLowerCase()===nq,be=b.replace(/\s/g,'').toLowerCase()===nq;return ae===be?a.localeCompare(b,'ko'):(ae?-1:1);}),out=[];
  names.forEach(function(n){_riverComponents(groups[n],n).forEach(function(fs){if(out.length>=10)return;const f=fs[0],cs=f.geometry.coordinates,m=cs[Math.floor(cs.length/2)],region=_riverRegionLabel(m[1],m[0]);out.push({kind:'river',label:'🌊 '+n,sub:region+' · '+((f.properties||{}).kind==='river'?'강·하천':'지류 하천')+' · 전체 물줄기',lat:m[1],lng:m[0],name:n,features:fs});});});return out;
}
function _riverFeatureBox(f){const cs=(f&&f.geometry&&f.geometry.coordinates)||[];let s=90,w=180,n=-90,e=-180;cs.forEach(function(c){if(!c||!isFinite(c[0])||!isFinite(c[1]))return;w=Math.min(w,+c[0]);e=Math.max(e,+c[0]);s=Math.min(s,+c[1]);n=Math.max(n,+c[1]);});return {s:s,w:w,n:n,e:e};}
function _riverBoxGapKm(a,b){const dy=Math.max(0,a.s-b.n,b.s-a.n)*110.54,lat=(Math.max(a.s,b.s)+Math.min(a.n,b.n))/2,dx=Math.max(0,a.w-b.e,b.w-a.e)*111.32*Math.cos(lat*Math.PI/180);return Math.sqrt(dx*dx+dy*dy);}
function _riverFeaturesNear(a,b,limitKm){
  if(_riverBoxGapKm(_riverFeatureBox(a),_riverFeatureBox(b))>limitKm)return false;
  const ac=(a.geometry||{}).coordinates||[],bc=(b.geometry||{}).coordinates||[],as=Math.max(1,Math.floor(ac.length/120)),bs=Math.max(1,Math.floor(bc.length/120));
  for(let i=0;i<ac.length;i+=as)for(let j=0;j<bc.length;j+=bs)if(_haversineKm([ac[i][1],ac[i][0]],[bc[j][1],bc[j][0]])<=limitKm)return true;
  const ae=ac[ac.length-1],be=bc[bc.length-1];return !!(ae&&be&&([ac[0],ae].some(function(x){return [bc[0],be].some(function(y){return _haversineKm([x[1],x[0]],[y[1],y[0]])<=limitKm;});})));
}
function _riverComponents(features,name){
  const fs=(features||[]).slice(),parent=fs.map(function(_,i){return i;}),limit=/강$/.test(String(name||''))?12:2;
  function root(i){while(parent[i]!==i){parent[i]=parent[parent[i]];i=parent[i];}return i;}
  function join(a,b){a=root(a);b=root(b);if(a!==b)parent[b]=a;}
  for(let i=0;i<fs.length;i++)for(let j=i+1;j<fs.length;j++)if(_riverFeaturesNear(fs[i],fs[j],limit))join(i,j);
  const out={};fs.forEach(function(f,i){const k=root(i);(out[k]||(out[k]=[])).push(f);});
  return Object.keys(out).map(function(k){return out[k].sort(function(a,b){return b.geometry.coordinates.length-a.geometry.coordinates.length;});}).sort(function(a,b){return b.reduce(function(s,f){return s+f.geometry.coordinates.length;},0)-a.reduce(function(s,f){return s+f.geometry.coordinates.length;},0);});
}
const _riverRegionCache={};
function _riverAdminName(addr){
  const s=((addr&&addr.parcel)|| (addr&&addr.road)||''),matches=s.match(/[가-힣]+(?:시|군)/g)||[];
  return matches.filter(function(x){return !/(특별시|광역시|자치시)$/.test(x);}).pop()||matches.pop()||'';
}
async function _enrichRiverRegions(rows){
  await Promise.all((rows||[]).map(async function(x){
    const f=x.features&&x.features[0],cs=f&&f.geometry&&f.geometry.coordinates;if(!cs||!cs.length)return;
    const key=x.name+'|'+x.lat.toFixed(3)+','+x.lng.toFixed(3);if(_riverRegionCache[key]){x.region=_riverRegionCache[key];x.sub=x.region+' · '+((f.properties||{}).kind==='river'?'강·하천':'지류 하천')+' · 전체 물줄기';return;}
    const idx=[Math.floor((cs.length-1)*.12),Math.floor((cs.length-1)*.5),Math.floor((cs.length-1)*.88)],names=[];
    const found=await Promise.all(idx.map(function(i){const p=cs[i];return vworldReverse(p[1],p[0]).then(_riverAdminName).catch(function(){return '';});}));
    found.forEach(function(n){if(n&&names.indexOf(n)<0)names.push(n);});
    const region=names.join(' · ')||_riverRegionLabel(x.lat,x.lng);_riverRegionCache[key]=region;x.region=region;x.sub=region+' · '+((f.properties||{}).kind==='river'?'강·하천':'지류 하천')+' · 전체 물줄기';
  }));return rows;
}
function _riverRegionLabel(lat,lng){
  if(lat>=37.50&&lat<=37.72&&lng>=126.76&&lng<=127.20)return '서울';
  if(lat>=37.30&&lat<37.50&&lng>=126.80&&lng<=127.18)return '안양/과천';
  if(lat>=37.0&&lng>=126.55&&lng<=127.85)return '경기';
  if(lat>=37.0&&lng>127.65)return '강원';
  if(lat<35.8&&lng>=127.55&&lng<=129.6)return '경남';
  if(lat<36.4&&lng<127.55)return '전라';
  if(lat<37.2&&lng>=127.5)return '충청/경북';
  return '대한민국';
}
function clearRiverSearch(keepUrl){_riverPopupSeq++;_riverSearchFocus.clearLayers();if(_riverPopup){map.closePopup(_riverPopup);_riverPopup=null;}const d=document.getElementById('riverFocusBar');if(d)d.classList.remove('on');if(!keepUrl){const u=new URL(location.href);if(u.searchParams.has('river')||u.searchParams.has('riverAt')){u.searchParams.delete('river');u.searchParams.delete('riverAt');history.replaceState(null,'',u.pathname+(u.searchParams.toString()?'?'+u.searchParams.toString():'')+u.hash);}}}
function riverShareUrl(name,lat,lng){const u=new URL(location.href);u.searchParams.delete('course');u.searchParams.set('river',name);if(isFinite(lat)&&isFinite(lng))u.searchParams.set('riverAt',(+lat).toFixed(5)+','+(+lng).toFixed(5));return u.toString();}
let _riverShareSelection=null;
const _riverShareLinks={},_riverSharePending={};
function _drawRiverSharePreview(name,features,lat,lng){
  const paths=(features||[]).map(function(f){const cs=(f.geometry||{}).coordinates||[],stride=Math.max(1,Math.ceil(cs.length/1800));return cs.filter(function(_,i){return i%stride===0||i===cs.length-1;}).map(function(p){return [p[1],p[0]];});}).filter(function(p){return p.length>1;});
  const all=paths.flat();if(all.length<2||all.length>12000)return '';
  const canvas=document.createElement('canvas');canvas.width=1200;canvas.height=630;const ctx=canvas.getContext('2d');if(!ctx)return '';
  ctx.fillStyle='#eef3e8';ctx.fillRect(0,0,1200,630);
  const frame={x:500,y:34,w:650,h:562},project=_cpProjection(all,frame),lats=all.map(function(p){return p[0];}),lngs=all.map(function(p){return p[1];});
  const s=Math.min.apply(null,lats),n=Math.max.apply(null,lats),w=Math.min.apply(null,lngs),e=Math.max.apply(null,lngs),py=Math.max(.025,(n-s)*.25),px=Math.max(.025,(e-w)*.25);
  ctx.save();ctx.beginPath();ctx.rect(frame.x,frame.y,frame.w,frame.h);ctx.clip();
  let contextCount=0;for(const f of _riverFeatures){if(contextCount>=55)break;if((features||[]).includes(f))continue;const cs=(f.geometry||{}).coordinates||[];if(!cs.some(function(p){return p[0]>=w-px&&p[0]<=e+px&&p[1]>=s-py&&p[1]<=n+py;}))continue;
    const stride=Math.max(1,Math.ceil(cs.length/900));ctx.beginPath();cs.forEach(function(p,i){if(i%stride&&i!==cs.length-1)return;const q=project([p[1],p[0]]);if(i===0)ctx.moveTo(q[0],q[1]);else ctx.lineTo(q[0],q[1]);});ctx.strokeStyle='#bddfe5';ctx.lineWidth=2;ctx.globalAlpha=.75;ctx.stroke();contextCount++;}
  ctx.globalAlpha=1;paths.forEach(function(path){const ps=path.map(project);function stroke(color,width){ctx.beginPath();ps.forEach(function(p,i){if(i)ctx.lineTo(p[0],p[1]);else ctx.moveTo(p[0],p[1]);});ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineCap='round';ctx.lineJoin='round';ctx.stroke();}stroke('#fff',18);stroke('#078fa8',10);stroke('#3ad3e8',5);});
  const marker=project([lat,lng]);ctx.fillStyle='#fff';ctx.beginPath();ctx.arc(marker[0],marker[1],15,0,Math.PI*2);ctx.fill();ctx.fillStyle='#ef7041';ctx.beginPath();ctx.arc(marker[0],marker[1],9,0,Math.PI*2);ctx.fill();ctx.restore();
  ctx.save();ctx.shadowColor='rgba(21,45,37,.18)';ctx.shadowBlur=18;ctx.shadowOffsetY=5;ctx.fillStyle='#fff';_cpRound(ctx,48,42,438,546,26);ctx.fill();ctx.shadowColor='transparent';ctx.strokeStyle='#cbd8cf';ctx.lineWidth=1;ctx.stroke();ctx.restore();
  _cpText(ctx,'카누맵 · 물줄기 지도',82,103,370,21,'800','#60756c');_cpWrapText(ctx,name,82,160,370,39,'900','#14231e',2,46);
  ctx.strokeStyle='#d8e4dc';ctx.beginPath();ctx.moveTo(82,275);ctx.lineTo(452,275);ctx.stroke();
  _cpText(ctx,'전체 물줄기',82,320,370,24,'800','#087f94');_cpText(ctx,_riverRegionLabel(lat,lng),82,364,370,22,'700','#52695f');
  _cpText(ctx,'강·하천의 흐름을 지도에서 확인하세요',82,530,370,19,'800','#284a40');
  ctx.fillStyle='#fff';_cpRound(ctx,1006,550,116,40,20);ctx.fill();ctx.strokeStyle='#cbd8cf';ctx.stroke();ctx.textAlign='center';ctx.font='900 18px Apple SD Gothic Neo, Pretendard, sans-serif';ctx.fillStyle='#14231e';ctx.fillText('카누맵',1064,577);ctx.textAlign='left';
  return canvas.toDataURL('image/jpeg',.92);
}
function _prepareRiverShare(name,lat,lng){
  const key=name+'|'+(+lat).toFixed(5)+','+(+lng).toFixed(5);if(_riverShareLinks[key])return Promise.resolve(_riverShareLinks[key]);if(_riverSharePending[key])return _riverSharePending[key];
  const selection=_riverShareSelection;if(!selection||selection.key!==key)return Promise.resolve('');
  _riverSharePending[key]=(async function(){try{const img=_drawRiverSharePreview(name,selection.features,lat,lng);if(!img)return '';
    const u=getUser()||{},body={name:name,lat:lat,lng:lng,img:img,uid:u.uid||'',tok:u.tok||''};if(isAdmin())body.adminKey=adminKey();
    const r=await fetch(fapi('/river-share'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),d=await r.json();if(!r.ok||!d.url)return '';return _riverShareLinks[key]=d.url;
  }catch(e){return '';}finally{delete _riverSharePending[key];}})();return _riverSharePending[key];
}
async function shareRiver(name,lat,lng){
  const previewUrl=await _prepareRiverShare(name,lat,lng),u=previewUrl||riverShareUrl(name,lat,lng);gaEvent('river_share',{name:name,preview:!!previewUrl});
  if(navigator.share){try{await navigator.share({title:'카누맵 · '+name,url:u});return;}catch(e){if(e&&e.name==='AbortError')return;}}
  if(navigator.clipboard&&navigator.clipboard.writeText){try{await navigator.clipboard.writeText(u);alert((previewUrl?'물줄기 지도 미리보기 링크':'물줄기 링크')+'가 복사됐어요!\n'+u);return;}catch(e){}}
  prompt('아래 링크 복사',u);
}
function shareRiverEncoded(name,lat,lng){try{shareRiver(decodeURIComponent(name),lat,lng);}catch(e){}}
function focusRiverSearch(x,keepUrl){
  clearRiverSearch(!!keepUrl);_showRiverFocusBar(x.name);const seq=++_riverPopupSeq,bounds=L.latLngBounds([]);let anchor=null;
  (x.features||[]).forEach(function(f){const ll=f.geometry.coordinates.map(function(c){return [c[1],c[0]];});if(ll.length<2)return;if(!anchor)anchor=ll[Math.floor(ll.length/2)];L.polyline(ll,{pane:'riverSearchPane',color:'#55c9ef',weight:10,opacity:.82,interactive:false}).addTo(_riverSearchFocus);L.polyline(ll,{pane:'riverSearchPane',color:RIVER_SKY_COLOR,weight:7.5,opacity:1,interactive:false}).addTo(_riverSearchFocus);riverWaveLayer(ll,'riverSearchPane',5).addTo(_riverSearchFocus);bounds.extend(ll);});
  if(bounds.isValid()&&anchor){map.fitBounds(bounds.pad(.06),{maxZoom:13,animate:false});const c=L.latLng(anchor),enc=encodeURIComponent(x.name);_riverShareSelection={key:x.name+'|'+c.lat.toFixed(5)+','+c.lng.toFixed(5),features:x.features||[]};_riverPopup=L.popup({minWidth:190,autoPan:true,closeButton:true}).setLatLng(c).setContent('<b>🌊 '+pmEsc(x.name)+'</b><br><small>'+pmEsc(_riverRegionLabel(c.lat,c.lng))+' · 전체 물줄기 강조 표시</small><br><button class="addplace-btn" onclick="shareRiverEncoded(\''+enc+'\','+c.lat+','+c.lng+')">공유</button> <button class="addplace-btn" onclick="clearRiverSearch()">강조 해제</button>');setTimeout(function(){if(seq===_riverPopupSeq&&_riverPopup)_riverPopup.openOn(map);},80);}gaEvent('river_search',{name:x.name});
}
function focusRiverFromUrl(){
  const u=new URL(location.href),name=u.searchParams.get('river'),at=(u.searchParams.get('riverAt')||'').split(',').map(Number);if(!name)return;
  _loadAdminRivers().then(function(){const fs=_riverFeatures.filter(function(f){return String((f.properties||{}).name||'')===name;});if(!fs.length)return;let parts=_riverComponents(fs,name),chosen=parts[0];if(isFinite(at[0])&&isFinite(at[1])){function d(part){let best=Infinity;part.forEach(function(f){const cs=f.geometry.coordinates,step=Math.max(1,Math.floor(cs.length/150));for(let i=0;i<cs.length;i+=step)best=Math.min(best,_haversineKm(at,[cs[i][1],cs[i][0]]));});return best;}parts.sort(function(a,b){return d(a)-d(b);});chosen=parts[0];}focusRiverSearch({name:name,features:chosen},true);});
}
setTimeout(focusRiverFromUrl,900);
// ---- 관리자 전용 도로 노선(OSM, 검색/레이어 최초 사용 시 지연 로드) ----
const _roadAdminGroup=L.layerGroup();
const _roadSearchFocus=L.layerGroup().addTo(map);
let _roadData=null,_roadLoading=null,_roadControlAdded=false,_roadFeatures=[];
const _roadMeta={expressway:{label:'고속도로',color:'#3f454b',weight:3.8},national:{label:'국도',color:'#73787d',weight:2.8},local:{label:'지방도',color:'#a7abb0',weight:1.9}};
function _roadDisplay(p){const m=_roadMeta[p.kind]||_roadMeta.local,ref=String(p.ref||'').replace(/;/g,'·');return (p.name?p.name+' · ':'')+m.label+' '+ref+'호선';}
function _loadAdminRoads(){
  if(!isAdmin())return Promise.resolve();if(_roadData)return Promise.resolve();if(_roadLoading)return _roadLoading;
  _roadLoading=fetch('roads.geojson?v='+DATAVER.roads).then(function(r){if(!r.ok)throw 0;return r.json();}).then(function(fc){
    if(!isAdmin())return;_roadFeatures=fc.features||[];_roadData=L.geoJSON(fc,{style:function(f){const m=_roadMeta[(f.properties||{}).kind]||_roadMeta.local;return {color:m.color,weight:m.weight,opacity:.86};},onEachFeature:function(f,l){l.bindTooltip(pmEsc(_roadDisplay(f.properties||{})),{sticky:true,direction:'top'});}}).on('add',_restoreBackgroundPathOrder);_roadAdminGroup.addLayer(_roadData);
  }).catch(function(){alert('도로 데이터를 불러오지 못했습니다');}).finally(function(){_roadLoading=null;});return _roadLoading;
}
function _syncAdminRoadLayer(on){
  if(!_layerControl)return;if(on&&!_roadControlAdded){_layerControl.addOverlay(_roadAdminGroup,_sw('#73787d')+'도로 노선 '+_adminOnlyBadge());_roadControlAdded=true;}
  else if(!on&&_roadControlAdded){if(map.hasLayer(_roadAdminGroup))map.removeLayer(_roadAdminGroup);_layerControl.removeLayer(_roadAdminGroup);_roadControlAdded=false;_roadSearchFocus.clearLayers();_roadFeatures=[];_roadData=null;_roadAdminGroup.clearLayers();}
}
map.on('overlayadd',function(e){if(e.layer===_roadAdminGroup&&isAdmin()){map.attributionControl.addAttribution('도로 &copy; OpenStreetMap 기여자');_loadAdminRoads();}});
map.on('overlayremove',function(e){if(e.layer===_roadAdminGroup)map.attributionControl.removeAttribution('도로 &copy; OpenStreetMap 기여자');});
function _roadSearch(q){
  if(!isAdmin()||!_roadFeatures.length)return [];const nq=String(q||'').replace(/\s/g,'').toLowerCase(),digits=(nq.match(/\d+/)||[])[0]||'',out=[];
  _roadFeatures.forEach(function(f){const p=f.properties||{},disp=_roadDisplay(p),hay=(disp+' '+(p.name||'')+' '+((p.aliases||[]).join(' '))+' '+(p.ref||'')).replace(/\s/g,'').toLowerCase(),refs=String(p.ref||'').split(';');if(hay.indexOf(nq)<0&&(!digits||refs.indexOf(digits)<0))return;
    const lines=f.geometry.coordinates||[],line=lines[Math.floor(lines.length/2)]||[],m=line[Math.floor(line.length/2)];if(!m)return;const meta=_roadMeta[p.kind]||_roadMeta.local;out.push({kind:'road',label:'🛣️ '+disp,sub:meta.label+' · 전체 노선',lat:m[1],lng:m[0],name:disp,feature:f,roadKind:p.kind,exact:hay.indexOf(nq)===0||String(p.ref)===digits});
  });return out.sort(function(a,b){return (+b.exact)-(+a.exact)||a.label.localeCompare(b.label,'ko');}).slice(0,10);
}
function clearRoadSearch(){_roadSearchFocus.clearLayers();map.closePopup();}
function focusRoadSearch(x){
  if(!isAdmin())return;_roadSearchFocus.clearLayers();const bounds=L.latLngBounds([]),m=_roadMeta[x.roadKind]||_roadMeta.local,lines=(x.feature&&x.feature.geometry.coordinates)||[];
  lines.forEach(function(line){const ll=line.map(function(c){return [c[1],c[0]];});if(ll.length<2)return;L.polyline(ll,{color:'#fff',weight:m.weight+4,opacity:.85,interactive:false}).addTo(_roadSearchFocus);L.polyline(ll,{color:m.color,weight:m.weight+1.5,opacity:1,interactive:false}).addTo(_roadSearchFocus);bounds.extend(ll);});
  if(bounds.isValid()){map.fitBounds(bounds.pad(.04),{maxZoom:13});L.popup().setLatLng(bounds.getCenter()).setContent('<b>🛣️ '+pmEsc(x.name)+'</b><br><small>전체 노선 강조 표시</small><br><button class="addplace-btn" onclick="clearRoadSearch()">강조 해제</button>').openOn(map);}gaEvent('road_search',{name:x.name});
}
// ---- 상수원보호·수상레저금지 줌게이트(줌≥11에서만 외부 fetch+표시) ----
_protectPH.addTo(map); _wlzPH.addTo(map);   // 기본 ON. 물놀이 관리지역은 기본 OFF.
const Z_HEAVY = 11;
function _heavyZoomGate(){
  const show = map.getZoom() >= Z_HEAVY;
  if(show && _protectWanted){
    _lazyLoadProtect().then(function(l){ if(_protectWanted && map.getZoom()>=Z_HEAVY && !map.hasLayer(l)) l.addTo(map); }).catch(function(){});
  } else if(protectLayer && map.hasLayer(protectLayer)){ map.removeLayer(protectLayer); }
  if(show && _wlzWanted){
    _lazyLoadWlz().then(function(l){ if(_wlzWanted && map.getZoom()>=Z_HEAVY && !map.hasLayer(l)) l.addTo(map); }).catch(function(){});
  } else if(wlzLayer && map.hasLayer(wlzLayer)){ map.removeLayer(wlzLayer); }
  if(show && _waterplayWanted){
    _lazyLoadWaterplay().then(function(l){if(_waterplayWanted&&map.getZoom()>=Z_HEAVY&&!map.hasLayer(l)){l.addTo(map);map.attributionControl.addAttribution('물놀이 관리지역 &copy; 행정안전부 생활안전지도');}}).catch(function(){});
  } else if(waterplayLayer && map.hasLayer(waterplayLayer)){map.removeLayer(waterplayLayer);map.attributionControl.removeAttribution('물놀이 관리지역 &copy; 행정안전부 생활안전지도');}
}
map.on('zoomend', _heavyZoomGate);
map.on('overlayadd', function(e){
  if(e.layer===_protectPH){ _protectWanted=true; _heavyZoomGate(); }
  else if(e.layer===_wlzPH){ _wlzWanted=true; _heavyZoomGate(); }
  else if(e.layer===_waterplayPH){ _waterplayWanted=true; _heavyZoomGate(); }
});
map.on('overlayremove', function(e){
  if(e.layer===_protectPH){ _protectWanted=false; if(protectLayer && map.hasLayer(protectLayer)) map.removeLayer(protectLayer); }
  else if(e.layer===_wlzPH){ _wlzWanted=false; if(wlzLayer && map.hasLayer(wlzLayer)) map.removeLayer(wlzLayer); }
  else if(e.layer===_waterplayPH){ _waterplayWanted=false; if(waterplayLayer && map.hasLayer(waterplayLayer)) map.removeLayer(waterplayLayer); map.attributionControl.removeAttribution('물놀이 관리지역 &copy; 행정안전부 생활안전지도'); }
});
_heavyZoomGate();   // 초기 1회(줌7→no-op, 딥링크 줌≥11이면 즉시 로드)
// 회원별 범례 상태: 기기 사본으로 즉시 복원하고, 회원 프로필의 서버 설정으로 기기 간 동기화한다.
(function(){
  _legendPrefsReady=true;const local=_legendPrefsReadLocal();if(Object.keys(local).length)_applyLegendPrefs(local);
  map.on('overlayadd overlayremove',function(e){if(e&&Object.values(_legendPrefLayers).indexOf(e.layer)>=0)_queueLegendPrefsSave();});
  if(_pendingServerLegendPrefs!==null){const pending=_pendingServerLegendPrefs;_pendingServerLegendPrefs=null;_receiveServerLegendPrefs(pending);}
})();
// 모바일은 기본 닫힘 + 제목 탭으로 열고 닫기(화면 점유 최소화)
(function(){ const c=_layerControl.getContainer(); if(!c) return;
  const h=L.DomUtil.create('div','lc-title'); h.innerHTML='<span>🗺️ 레이어 · 범례</span><span class="lc-title-actions"><kbd class="lc-map-shortcut" title="M 키로 일반지도·위성지도 전환">M 지도 전환</kbd><span class="lc-arrow">▾</span></span>';h.setAttribute('role','button');h.setAttribute('tabindex','0');h.setAttribute('aria-expanded','true');c.insertBefore(h, c.firstChild);
  L.DomEvent.disableScrollPropagation(c);
  function setLegendOpen(open){if(open)syncLegendClearance();c.classList.toggle('lc-collapsed',!open);h.setAttribute('aria-expanded',open?'true':'false');document.body.classList.toggle('legend-open',open);if(open){c.scrollTop=0;closeSearchPreview(true);}}
  function toggleLegend(e){L.DomEvent.stop(e);setLegendOpen(c.classList.contains('lc-collapsed'));}
  L.DomEvent.on(h,'click',toggleLegend);L.DomEvent.on(h,'keydown',function(e){if(e.key==='Enter'||e.key===' '){L.DomEvent.preventDefault(e);toggleLegend(e);}});
  setLegendOpen(false);
  map.on('click',function(){if(document.body.classList.contains('legend-open'))setLegendOpen(false);});
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&document.body.classList.contains('legend-open'))setLegendOpen(false);});
  function syncLegendClearance(){
    const top=document.querySelector('.leaflet-top.leaflet-right'),bar=document.getElementById('tripbar');
    document.documentElement.style.setProperty('--legend-top-clearance',Math.ceil(top?top.getBoundingClientRect().bottom+12:190)+'px');
    if(bar)document.documentElement.style.setProperty('--tour-bar-clearance',Math.ceil(bar.offsetHeight+(parseFloat(getComputedStyle(bar).bottom)||0)+12)+'px');
  }
  syncLegendClearance();window.addEventListener('resize',syncLegendClearance);
  if(window.visualViewport)window.visualViewport.addEventListener('resize',syncLegendClearance);
  if(window.ResizeObserver){const ro=new ResizeObserver(syncLegendClearance);const top=document.querySelector('.leaflet-top.leaflet-right'),bar=document.getElementById('tripbar');if(top)ro.observe(top);if(bar)ro.observe(bar);}
})();
// 오프라인 지도 생성은 별도 플로팅 버튼 대신 해당 베이스맵 행에서 시작한다.
function _mountOfflineMaker(){
  const c=_layerControl&&_layerControl.getContainer();if(!c)return;const base=c.querySelector('.leaflet-control-layers-base');if(!base)return;
  const row=Array.from(base.querySelectorAll('label')).find(function(x){return (x.textContent||'').indexOf('오프라인 지도')>=0;});if(!row||row.querySelector('#offlineCtl'))return;
  row.classList.add('offline-base-row');const b=L.DomUtil.create('button','offline-make',row);b.id='offlineCtl';b.type='button';b.textContent='📥 만들기';b.title='오프라인 지도 만들기';b.setAttribute('aria-label','오프라인 지도 만들기');
  L.DomEvent.on(b,'mousedown click',function(e){L.DomEvent.stop(e);if(e.type==='click'){openOfflineModal();gaEvent('offline_builder_open');}return false;});
}
(function(){const c=_layerControl&&_layerControl.getContainer(),base=c&&c.querySelector('.leaflet-control-layers-base');if(!base)return;_mountOfflineMaker();new MutationObserver(_mountOfflineMaker).observe(base,{childList:true,subtree:true});})();
// ---- 위성 출처 서브토글(안 B): 위성지도 활성 시에만 Esri↔VWorld 노출 ----
function _syncSatToggle(){
  const el=document.getElementById('satSrcToggle'); if(!el) return;
  el.style.display = map.hasLayer(baseSat) ? 'flex' : 'none';
  el.querySelectorAll('[data-src]').forEach(function(b){ b.classList.toggle('on', b.getAttribute('data-src')===_satSrc); });
}
(function(){
  const c=_layerControl && _layerControl.getContainer(); if(!c) return;
  const base=c.querySelector('.leaflet-control-layers-base'); if(!base) return;
  const t=L.DomUtil.create('div','sat-src'); t.id='satSrcToggle';
  t.innerHTML='<span class="sat-seg"><button type="button" data-src="esri">Esri</button>'
    +'<button type="button" data-src="vworld">VWorld</button></span>';
  base.insertAdjacentElement('afterend', t);
  L.DomEvent.disableClickPropagation(t);
  t.querySelectorAll('[data-src]').forEach(function(b){
    L.DomEvent.on(b,'click',function(ev){ L.DomEvent.stop(ev); setSatSource(b.getAttribute('data-src')); gaEvent('sat_src_'+b.getAttribute('data-src')); });
  });
})();
// 과거 영상은 범례의 위성지도 행에서 현재 지도 중심을 기준으로 연다.
function _mountWaybackOpen(){
  const c=_layerControl&&_layerControl.getContainer(); if(!c) return;
  const base=c.querySelector('.leaflet-control-layers-base'); if(!base) return;
  const satLabel=Array.from(base.querySelectorAll('label')).find(function(x){return (x.textContent||'').indexOf('위성지도')>=0;});
  if(!satLabel||satLabel.querySelector('.wayback-open'))return;
  satLabel.classList.add('sat-base-row');
  const open=L.DomUtil.create('button','wayback-open',satLabel);open.type='button';open.innerHTML='🕘 과거';open.title='현재 지도 중심의 과거 위성사진 보기';open.setAttribute('aria-label',open.title);
  open.onclick=function(e){e.preventDefault();e.stopPropagation();_openWaybackAtMapCenter();return false;};
}
(function(){
  const c=_layerControl&&_layerControl.getContainer(); if(!c) return;
  const base=c.querySelector('.leaflet-control-layers-base'); if(!base) return;
  _mountWaybackOpen();
  new MutationObserver(_mountWaybackOpen).observe(base,{childList:true,subtree:true});
  const p=L.DomUtil.create('div','wayback-ctl'); p.id='waybackCtl';
  p.innerHTML='<div class="wayback-head"><span>과거 위성 · <span id="waybackName"></span></span><button id="waybackClose" type="button" title="과거 영상 닫기">×</button></div>'
    +'<select id="waybackDate" aria-label="과거 위성영상 배포일"></select>'
    +'<div class="wayback-mode" id="waybackMode" aria-label="과거 위성영상 표시 방식"><button type="button" data-mode="full" class="on">과거 전체</button><button type="button" data-mode="split">현재와 비교</button></div>'
    +'<small class="wayback-note" id="waybackNote">현재 화면 5개 지점의 실제 픽셀 변화를 확인해 과거 영상을 선별합니다. 날짜는 촬영일이 아닌 ESRI 배포일입니다.</small>';
  const src=document.getElementById('satSrcToggle');
  if(src) src.insertAdjacentElement('afterend',p); else base.insertAdjacentElement('afterend',p);
  L.DomEvent.disableClickPropagation(p); L.DomEvent.disableScrollPropagation(p);
  const sel=document.getElementById('waybackDate');
  L.DomEvent.on(sel,'change',function(){ _wbDraw(); gaEvent('wayback_date'); });
  p.querySelectorAll('#waybackMode [data-mode]').forEach(function(b){L.DomEvent.on(b,'click',function(e){L.DomEvent.stop(e);_wbSetMode(b.dataset.mode);gaEvent('wayback_mode_'+b.dataset.mode);});});
  L.DomEvent.on(document.getElementById('waybackClose'),'click',function(e){ L.DomEvent.stop(e); _closeWayback(); });
})();
// 위성지도 최대 줌(출처별) + 선택 저장 + 서브토글 동기화
map.on('baselayerchange', function(e){
  if(e.name==='위성지도'){ const mz=(_satSrc==='vworld')?SAT_MAXZOOM_V:SAT_MAXZOOM_E; map.setMaxZoom(mz); if(map.getZoom()>mz) map.setZoom(mz); }
  else { map.setMaxZoom(19); _closeWayback(); }
  if(e.name==='오프라인 지도')map.attributionControl.addAttribution('간이 지도 &copy; OpenStreetMap 기여자');else map.attributionControl.removeAttribution('간이 지도 &copy; OpenStreetMap 기여자');
  if(e.name==='오프라인 지도'&&!_offlinePack&&_offlineReady){_offToast('먼저 오프라인 지도를 저장하세요');setTimeout(function(){if(!_offlinePack){if(map.hasLayer(offlineBase))map.removeLayer(offlineBase);baseOSM.addTo(map);}},0);}
  _syncSatToggle(); _renderJapanLakeLabels();
  try{ localStorage.setItem('mc_basemap', e.name); }catch(err){} });
// 저장된 베이스맵으로 시작(기본 일반지도)
(function(){ let saved='일반지도'; try{ saved=localStorage.getItem('mc_basemap')||'일반지도'; }catch(e){}
  if(saved==='위성지도'){ baseSat.addTo(map); const mz=(_satSrc==='vworld')?SAT_MAXZOOM_V:SAT_MAXZOOM_E; map.setMaxZoom(mz); if(map.getZoom()>mz) map.setZoom(mz); }
  else if(saved==='오프라인 지도') {}   // IndexedDB 저장본을 읽은 뒤 _offlineInit에서 추가
  else baseOSM.addTo(map);
  _syncSatToggle(); _renderJapanLakeLabels(); })();
// PC 단축키 M: 일반 ↔ 위성, E/V: Esri/VWorld 위성. 검색·입력·대화상자에서는 가로채지 않는다.
function _toggleBasemapShortcut(){
  const next=map.hasLayer(baseSat)?baseOSM:baseSat;
  [baseOSM,baseSat,offlineBase].forEach(function(layer){if(map.hasLayer(layer))map.removeLayer(layer);});
  next.addTo(map);
  if(_layerControl&&_layerControl._update)_layerControl._update();
  gaEvent('basemap_shortcut',{map:next===baseSat?'satellite':'standard'});
}
function _selectSatelliteShortcut(src){
  if(src==='vworld'&&!satImgV)return;
  if(_satSrc!==src)setSatSource(src);
  if(!map.hasLayer(baseSat)){
    [baseOSM,baseSat,offlineBase].forEach(function(layer){if(map.hasLayer(layer))map.removeLayer(layer);});
    baseSat.addTo(map);
    if(_layerControl&&_layerControl._update)_layerControl._update();
  }
  gaEvent('basemap_shortcut',{map:'satellite',source:src});
}
document.addEventListener('keydown',function(e){
  if(!['KeyM','KeyE','KeyV'].includes(e.code)||e.repeat||e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;
  const target=e.target instanceof Element?e.target:null;
  if(target&&target.closest('input,textarea,select,button,a,[contenteditable],[role="textbox"],[role="dialog"]'))return;
  const gate=document.getElementById('gate');if(gate&&getComputedStyle(gate).display!=='none')return;
  if(e.code==='KeyV'&&!satImgV)return;
  e.preventDefault();
  if(e.code==='KeyM')_toggleBasemapShortcut();
  else _selectSatelliteShortcut(e.code==='KeyV'?'vworld':'esri');
});

// ---- 등록 코스(KV) 로드/렌더 ----
let _pcDockFilter='all',_pcDockSelected='',_pcDockTimer=0;
const _pcDockOriginal=[];
const _kvCourseGrp=L.layerGroup();
const _kvCourses={};   // id -> 코스(KV 등록 코스, 수정용)
const _kvCourseLayers={};   // id -> {grp,ls} (라이브 삭제용)
let _courseFocusId=(function(){ const m=(location.search||'').match(/[?&]course=([^&]+)/); return m ? decodeURIComponent(m[1]) : ''; })();   // 공유 URL에서 요청된 코스만 표시
let _courseFocusFound=false;
function renderKVCourse(c){
  if(!c||!c.coords||c.coords.length<2) return;
  c.name=normalizeExpedition(c,'k'+c.id).name;
  const expeditionRound=expeditionNumber(c,'k'+c.id);
  const oldSelected=_pcDockSelected,oldCourse=oldSelected.charAt(0)==='k'?_kvCourses[oldSelected.slice(1)]:null;
  if(_pcDockIsActive()&&expeditionRound&&(oldSelected==='c'+expeditionRound||(oldCourse&&expeditionNumber(oldCourse,oldSelected)===expeditionRound)))_pcDockSelected='k'+c.id;
  const focusId=String(_courseFocusId||'').trim();
  if(focusId && focusId === ('k'+c.id)) _courseFocusFound=true;
  _kvCourses[c.id]=c;
  if(_isCourseOwner(c)||(isAdmin()&&String(c.owner||'')==='admin'))_ownedCourseTargets.add('course_k'+c.id);
  const sc=courseSubcat(c.name), col=subcatColor(sc), coords=c.coords;
  const lineCol=validCourseColor(c.color)||courseLineColor(sc, c.id);
  const casing=L.polyline(coords,{color:'#2a0a4a',weight:8,opacity:.55,interactive:false});
  const line=L.polyline(coords,{color:lineCol,weight:5,opacity:.95,interactive:false});
  const directions=courseDirectionLayer(coords);
  const hit=L.polyline(coords,{color:lineCol,weight:22,opacity:0}); hit.on('click',function(e){ _courseLineClicked(e,'k',c.id); }); if(!isTouch) hit.bindTooltip(courseHoverHtml(c),{sticky:true,direction:'auto',className:'course-hover-tooltip',pane:'courseTooltipPane'});
  let grp=courseLayers[sc];
  if(!grp){ grp=L.layerGroup(); courseLayers[sc]=grp; allCoursesGroup.addLayer(grp); }
  casing.addTo(grp); line.addTo(grp); directions.addTo(grp); hit.addTo(grp);
  _kvCourseLayers[c.id]={grp:grp,ls:[casing,line,directions,hit]};
  _favReg('course_k'+c.id,casing,grp); _favReg('course_k'+c.id,line,grp); _favReg('course_k'+c.id,hit,grp);
  _favReg('course_k'+c.id,directions,grp);
  if(_favOnly) applyFavFilter();
  _applyCourseFocus();
  _maybeSyncAdminCourseFavs();
  _pcDockScheduleRender();
}
function _clearKVCourses(){Object.keys(_kvCourseLayers).forEach(function(id){const e=_kvCourseLayers[id];if(e)e.ls.forEach(function(l){e.grp.removeLayer(l);});_ownedCourseTargets.delete('course_k'+id);delete _kvCourseLayers[id];delete _kvCourses[id];});_scheduleCourseStripes();_pcDockScheduleRender();}
function _ownedCourseRequest(){
  const u=getUser();
  if(!u||!u.uid) return Promise.resolve(null);
  if(isAdmin())return fetch(fapi('/course'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'listmine',adminKey:adminKey(),id:u.uid,tok:u.tok||''})});
  return fetch(courseReadUrl('/courses?featured=1&uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||'')));
}
let _courseReloadSeq=0;
function _resetCourseViewerState(){_courseReloadSeq++;_courseHiddenIds.clear();_pcDockSelected='';_clearKVCourses();_applyCourseFocus();}
function reloadCoursesForViewer(){
  if(_courseFocusId)return;
  const seq=++_courseReloadSeq,viewerUid=_curUid();
  _clearKVCourses();
  const u=getUser(),featured=_ownedCourseRequest();
  const mine=u&&u.uid&&!isAdmin()?fetch(courseReadUrl('/courses?mine=1&uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''))):Promise.resolve(null);
  Promise.all([featured,mine].map(function(p){return p.then(function(r){return r&&r.ok?r.json():[];}).catch(function(){return [];});})).then(function(lists){if(seq!==_courseReloadSeq||viewerUid!==_curUid())return;const seen=new Set();lists.forEach(function(list){(Array.isArray(list)?list:[]).forEach(function(c){if(!c||seen.has(String(c.id)))return;seen.add(String(c.id));renderKVCourse(c);});});_courseKvReady=true;_applyCourseFocus();_maybeSyncAdminCourseFavs();}).catch(function(){if(seq!==_courseReloadSeq)return;_courseKvReady=true;_applyCourseFocus();});
}
function loadCourses(){if(_courseFocusId){_courseKvReady=true;return;}reloadCoursesForViewer();}
// 정적 코스 숨김(관리자 삭제분) 적용
fetch(courseReadUrl('/course?hidden=1')).then(function(r){return r.json();}).then(function(a){ (a||[]).forEach(function(cid){ _hiddenStaticCids.add(String(cid)); _hideStaticCourse(cid); }); }).catch(function(){});
loadCourses();
// ---- 코스 URL 공유 ----
function courseShareUrl(idStr){const id=String(idStr||''),c=(id.charAt(0)==='k'?_kvCourses[id.slice(1)]:_courseByCid[id])||{};return WORKER_URL.replace(/\/+$/,'')+'/c/'+encodeURIComponent(id)+'?v='+_shareMapVersion([c.name,c.km,c.color,c.coords]);}
function _courseShareInfo(idStr,name,km){
  const key=String(idStr||''),saved=key.charAt(0)==='k'?_kvCourses[key.slice(1)]:_courseByCid[key],c=saved||_courseInfoCourse||{};
  const n=Number(km!=null?km:c.km),dist=isFinite(n)&&n>0?String(Math.round(n*100)/100):'';
  return {name:String(name||c.name||'카누맵 코스').trim()||'카누맵 코스',dist:dist,course:c};
}
const _coursePreviewDone={};
let _coursePreviewRiverPromise=null;
function _cpRound(ctx,x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath();}
function _cpText(ctx,text,x,y,maxWidth,size,weight,color){
  const family='Apple SD Gothic Neo, Pretendard, Noto Sans KR, sans-serif';let s=size,t=String(text||'');ctx.font=weight+' '+s+'px '+family;
  while(s>15&&ctx.measureText(t).width>maxWidth){s--;ctx.font=weight+' '+s+'px '+family;}
  if(ctx.measureText(t).width>maxWidth){while(t.length>1&&ctx.measureText(t+'…').width>maxWidth)t=t.slice(0,-1);t+='…';}
  ctx.fillStyle=color;ctx.fillText(t,x,y);return t;
}
function _cpWrapText(ctx,text,x,y,maxWidth,size,weight,color,maxLines,lineHeight){
  const family='Apple SD Gothic Neo, Pretendard, Noto Sans KR, sans-serif',raw=String(text||'').trim(),words=raw?raw.split(/\s+/):[''];let s=size,lines=[];
  function layout(){ctx.font=weight+' '+s+'px '+family;const out=[];let line='';words.forEach(function(word){const next=line?line+' '+word:word;if(!line||ctx.measureText(next).width<=maxWidth)line=next;else{out.push(line);line=word;}});if(line)out.push(line);return out;}
  lines=layout();while(s>17&&lines.length>maxLines){s--;lines=layout();}
  if(lines.length>maxLines){lines=lines.slice(0,maxLines);let last=lines[maxLines-1];while(last.length>1&&ctx.measureText(last+'…').width>maxWidth)last=last.slice(0,-1);lines[maxLines-1]=last+'…';}
  lines=lines.map(function(line){let out=line;while(out.length>1&&ctx.measureText(out).width>maxWidth)out=out.slice(0,-1);return out===line?out:out.slice(0,-1)+'…';});
  ctx.fillStyle=color;lines.forEach(function(line,i){ctx.fillText(line,x,y+i*lineHeight);});return lines;
}
function _cpLabels(name){
  const raw=String(name||'카누맵 코스').trim(),dash=raw.indexOf(' - ');let title=dash>0?raw.slice(0,dash):raw,route=dash>0?raw.slice(dash+3):'';
  const ends=route.split(/\s+(?:~|→)\s+/);return {title:title,start:ends[0]||'코스 출발점',end:ends[1]||'코스 도착점'};
}
function _cpProjection(coords,frame){
  const merc=function(p){const lat=Math.max(-85,Math.min(85,+p[0]))*Math.PI/180;return [(+p[1])*Math.PI/180,Math.log(Math.tan(Math.PI/4+lat/2))];};
  const ps=coords.map(merc),xs=ps.map(function(p){return p[0];}),ys=ps.map(function(p){return p[1];}),minX=Math.min.apply(null,xs),maxX=Math.max.apply(null,xs),minY=Math.min.apply(null,ys),maxY=Math.max.apply(null,ys),dx=Math.max(1e-7,maxX-minX),dy=Math.max(1e-7,maxY-minY),scale=Math.min((frame.w-68)/dx,(frame.h-48)/dy),cx=(minX+maxX)/2,cy=(minY+maxY)/2;
  return function(p){const m=merc(p);return [frame.x+frame.w/2+(m[0]-cx)*scale,frame.y+frame.h/2-(m[1]-cy)*scale];};
}
function _cpRouteContext(coords){
  if(!_coursePreviewRiverPromise)_coursePreviewRiverPromise=fetch('rivers.geojson?v='+DATAVER.rivers).then(function(r){return r.ok?r.json():{features:[]};}).catch(function(){return {features:[]};});
  return _coursePreviewRiverPromise.then(function(fc){
    const lats=coords.map(function(p){return +p[0];}),lngs=coords.map(function(p){return +p[1];}),s=Math.min.apply(null,lats),n=Math.max.apply(null,lats),w=Math.min.apply(null,lngs),e=Math.max.apply(null,lngs),py=Math.max(.025,(n-s)*.35),px=Math.max(.025,(e-w)*.35);
    return (fc.features||[]).filter(function(f){const cs=(f.geometry&&f.geometry.coordinates)||[];return cs.some(function(p){return p[0]>=w-px&&p[0]<=e+px&&p[1]>=s-py&&p[1]<=n+py;});}).slice(0,45).map(function(f){return {kind:(f.properties||{}).kind||'',coords:(f.geometry.coordinates||[]).map(function(p){return [p[1],p[0]];})};});
  });
}
function _drawCoursePreview(course,context){
  const coords=(course&&course.coords||[]).filter(function(p){return p&&isFinite(p[0])&&isFinite(p[1]);});if(coords.length<2)return '';
  const canvas=document.createElement('canvas');canvas.width=1200;canvas.height=630;const ctx=canvas.getContext('2d');if(!ctx)return '';
  ctx.fillStyle='#edf2e6';ctx.fillRect(0,0,1200,630);ctx.save();ctx.strokeStyle='#e1ead8';ctx.lineWidth=1;ctx.globalAlpha=.42;for(let x=-600;x<1400;x+=64){ctx.beginPath();ctx.moveTo(x,630);ctx.lineTo(x+364,0);ctx.stroke();}ctx.restore();
  const frame={x:520,y:38,w:590,h:554},project=_cpProjection(coords,frame);ctx.save();ctx.beginPath();ctx.rect(frame.x,frame.y,frame.w,frame.h);ctx.clip();
  (context||[]).forEach(function(line,i){const ps=line.coords.map(project);if(ps.length<2)return;ctx.beginPath();ps.forEach(function(p,j){if(j)ctx.lineTo(p[0],p[1]);else ctx.moveTo(p[0],p[1]);});ctx.strokeStyle=RIVER_SKY_COLOR;ctx.globalAlpha=line.kind==='river'?.84:.58;ctx.lineWidth=line.kind==='river'?6:2.5;ctx.lineJoin='round';ctx.lineCap='round';ctx.stroke();});
  const route=coords.map(project);function stroke(color,width){ctx.beginPath();route.forEach(function(p,i){if(i)ctx.lineTo(p[0],p[1]);else ctx.moveTo(p[0],p[1]);});ctx.strokeStyle=color;ctx.globalAlpha=1;ctx.lineWidth=width;ctx.lineCap='round';ctx.lineJoin='round';ctx.stroke();}
  stroke('#ffffff',16);stroke(validCourseColor(course.color)||'#d500f9',10);ctx.restore();
  function marker(p,color,label,side){ctx.save();ctx.shadowColor='rgba(21,45,37,.22)';ctx.shadowBlur=10;ctx.shadowOffsetY=3;ctx.fillStyle='#fff';ctx.beginPath();ctx.arc(p[0],p[1],17,0,Math.PI*2);ctx.fill();ctx.shadowColor='transparent';ctx.fillStyle=color;ctx.beginPath();ctx.arc(p[0],p[1],11,0,Math.PI*2);ctx.fill();ctx.font='800 19px Apple SD Gothic Neo, Pretendard, sans-serif';ctx.textAlign=side==='right'?'left':'right';ctx.lineWidth=5;ctx.strokeStyle='#fff';ctx.strokeText(label,p[0]+(side==='right'?25:-25),p[1]+6);ctx.fillStyle='#14231e';ctx.fillText(label,p[0]+(side==='right'?25:-25),p[1]+6);ctx.restore();}
  const midX=frame.x+frame.w/2;marker(route[0],'#13a26f','출발',route[0][0]<midX?'right':'left');marker(route[route.length-1],'#ef5b5b','도착',route[route.length-1][0]<midX?'right':'left');
  ctx.save();ctx.shadowColor='rgba(21,45,37,.2)';ctx.shadowBlur=18;ctx.shadowOffsetY=5;ctx.fillStyle='#fff';_cpRound(ctx,96,42,414,546,26);ctx.fill();ctx.shadowColor='transparent';ctx.strokeStyle='#cbd8cf';ctx.lineWidth=1;ctx.stroke();ctx.restore();
  const labels=_cpLabels(course.name),tx=130,tw=346;_cpText(ctx,'카누맵 · 추천 코스',tx,98,tw,20,'800','#5d6d65');_cpWrapText(ctx,labels.title,tx,145,tw,36,'900','#14231e',2,40);ctx.strokeStyle='#cbd8cf';ctx.beginPath();ctx.moveTo(tx,203);ctx.lineTo(tx+tw,203);ctx.stroke();
  _cpText(ctx,'출발',tx,232,tw,17,'700','#5d6d65');_cpWrapText(ctx,labels.start,tx,262,tw,23,'850','#14231e',2,29);_cpText(ctx,'도착',tx,326,tw,17,'700','#5d6d65');_cpWrapText(ctx,labels.end,tx,356,tw,23,'850','#14231e',2,29);
  ctx.fillStyle='#e1ead8';_cpRound(ctx,tx,414,tw,88,18);ctx.fill();_cpText(ctx,'전체 거리',tx+24,447,tw-48,17,'750','#5d6d65');_cpText(ctx,(Number(course.km)||0).toFixed(2).replace(/\.00$/,'')+' km',tx+24,483,tw-48,33,'900','#14231e');_cpText(ctx,'전체 코스를 지도에서 확인하세요 →',tx,552,tw,18,'850',validCourseColor(course.color)||'#d500f9');
  ctx.fillStyle='#fff';_cpRound(ctx,980,548,116,42,21);ctx.fill();ctx.strokeStyle='#cbd8cf';ctx.stroke();ctx.textAlign='center';ctx.font='900 18px Apple SD Gothic Neo, Pretendard, sans-serif';ctx.fillStyle='#14231e';ctx.fillText('카누맵',1038,576);ctx.textAlign='left';
  return canvas.toDataURL('image/jpeg',.95);
}
async function _prepareCoursePreview(idStr,course){
  const id=String(idStr||''),c=course||{};if(!/^(?:k[0-9]{8,24}|[0-9]{1,12})$/.test(id)||!c.coords||c.coords.length<2||!_canEditCourse(c,id))return false;
  const sig=[c.name,c.km,c.color,c.coords.length,c.coords[0],c.coords[c.coords.length-1]].join('|');if(_coursePreviewDone[id]===sig)return true;
  try{const context=await _cpRouteContext(c.coords),img=_drawCoursePreview(c,context);if(!img)return false;const u=getUser()||{},body={id:id,img:img};if(isAdmin())body.adminKey=adminKey();else{body.uid=u.uid||'';body.tok=u.tok||'';}const r=await fetch(fapi('/course-preview'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)return false;_coursePreviewDone[id]=sig;return true;}catch(e){return false;}
}
function _copyCourseLink(url){
  function fallback(){
    const active=document.activeElement,box=document.createElement('textarea');let copied=false;
    box.value=url;box.readOnly=true;box.setAttribute('aria-hidden','true');
    box.style.cssText='position:fixed;left:-9999px;top:0;opacity:0';
    try{
      document.body.appendChild(box);box.focus({preventScroll:true});box.select();box.setSelectionRange(0,url.length);
      copied=!!document.execCommand('copy');
    }catch(e){}finally{
      box.remove();try{if(active&&active.focus)active.focus({preventScroll:true});}catch(e){}
    }
    if(!copied)prompt('아래 코스 링크를 복사하세요',url);
    return copied;
  }
  // Invoke clipboard access directly in the click gesture, before preview/network work.
  try{if(navigator.clipboard&&navigator.clipboard.writeText)return Promise.resolve(navigator.clipboard.writeText(url)).then(function(){return true;},fallback);}catch(e){}
  return Promise.resolve(fallback());
}
function shareCourse(idStr,name,km){
  const u=courseShareUrl(idStr),info=_courseShareInfo(idStr,name,km);
  const copying=_copyCourseLink(u).then(function(copied){if(copied)alert('코스 링크가 복사됐어요!\n\n'+u);return copied;});
  gaEvent('course_share');_prepareCoursePreview(idStr,info.course);
  return copying;
}
let _courseFocusCtl=null;
function _showCourseFocusBar(name){
  if(!_courseFocusCtl){
    const C=L.Control.extend({options:{position:'topleft'},onAdd:function(){const d=L.DomUtil.create('div','course-focus-bar');d.id='courseFocusBar';d.innerHTML='<span aria-hidden="true">🛶</span><span class="course-focus-name"></span><button class="course-focus-off" type="button" title="공유 코스 보기 종료" aria-label="공유 코스 보기 종료">코스 OFF</button>';L.DomEvent.disableClickPropagation(d);L.DomEvent.disableScrollPropagation(d);d.querySelector('button').onclick=clearCourseFocus;return d;}});_courseFocusCtl=new C();map.addControl(_courseFocusCtl);
  }
  const d=document.getElementById('courseFocusBar');if(!d)return;d.querySelector('.course-focus-name').textContent=name||'공유 코스';d.classList.add('on');
}
function clearCourseFocus(){
  _courseFocusId='';_courseFocusFound=false;map.closePopup();const d=document.getElementById('courseFocusBar');if(d)d.classList.remove('on');
  const u=new URL(location.href);u.searchParams.delete('course');u.searchParams.delete('detail');history.replaceState(null,'',u.pathname+(u.searchParams.toString()?'?'+u.searchParams.toString():'')+u.hash);
  _clearKVCourses();_applyCourseFocus();
  const viewer=getUser();if(viewer&&viewer.uid){hideGate();reloadCoursesForViewer();}else showGate();
  gaEvent('course_share_off');
}
function _fitAndPop(ll, name, km){ if(!ll||ll.length<2) return; try{ map.fitBounds(L.latLngBounds(ll).pad(0.2)); }catch(e){ return; }
  L.popup().setLatLng(ll[Math.floor(ll.length/2)]).setContent('<b>'+pmEsc(name||'코스')+'</b>'+(km?'<br>약 '+km+'km':'')).openOn(map); }
function _findSharedKvCourse(list,kid){
  const exact=(list||[]).find(function(x){return String(x.id)===String(kid);}); if(exact) return exact;
  const n=Number(kid); if(!isFinite(n)) return null;
  let best=null, gap=Infinity; (list||[]).forEach(function(x){ const d=Math.abs(Number(x.id)-n); if(d<gap){gap=d;best=x;} });
  return gap<=5000?best:null;   // 구버전은 등록 직후 브라우저/서버 ID가 수 ms 어긋날 수 있음
}
function focusCourseFromUrl(){
  if(combinedRouteRefs().length)return;
  let id=null; const m=(location.search||'').match(/[?&]course=([^&]+)/); if(m) id=decodeURIComponent(m[1]);
  if(!id) return;
  const showDetail=new URLSearchParams(location.search).get('detail')==='1';
  _courseFocusId=id;
  _applyCourseFocus();
  if(id.charAt(0)==='k'){ const kid=id.slice(1);   // KV 코스: 별도 조회
    fetch(courseReadUrl('/courses?shared='+encodeURIComponent(kid))).then(function(r){return r.json();}).then(function(list){ const c=_findSharedKvCourse(list,kid); if(c){
      renderKVCourse(c);   // 공유 조회는 일반 코스 로드를 건너뛰므로 응답 코스를 직접 그린다.
      hideGate();   // 공개 단건 조회에서 현재 존재하는 코스로 확인된 공유 화면은 로그인 없이 열람한다.
      _showCourseFocusBar(c.name); _courseFocusId='k'+c.id; _courseFocusFound=true; _applyCourseFocus(); _fitAndPop(c.coords, c.name, c.km);
      if(showDetail){map.closePopup();openCourseComments('course_k'+c.id,c,'k'+c.id);}
      if(String(c.id)!==String(kid)){ const u=new URL(location.href); u.searchParams.set('course','k'+c.id); history.replaceState(null,'',u.pathname+u.search+u.hash); }
    } }).catch(function(){});
    return; }
  const f=COURSES.features.find(function(x){ return String((x.properties||{}).cid)===String(id); });
  if(f&&!_hiddenStaticCids.has(String(id))){ hideGate();_showCourseFocusBar(f.properties.name);_courseFocusFound=true; _applyCourseFocus(); _fitAndPop(f.geometry.coordinates.map(function(c){return [c[1],c[0]];}), f.properties.name, f.properties.km);
    if(showDetail){map.closePopup();const c=_courseByCid[String(id)];if(c)openCourseComments('course_c'+id,c,id);} } }
setTimeout(focusCourseFromUrl, 0);
async function deleteCourse(id){ const c=_kvCourses[id]; if(!c && !isAdmin()) return; if(!confirm('이 등록 코스를 삭제할까요?')) return;
  try{ const body=isAdmin()
    ?{action:'delete',adminKey:adminKey(),courseId:id}
    :{action:'deleteuser',id:_curUid(),tok:(getUser()||{}).tok||'',courseId:id};
    const r=await fetch(WORKER_URL.replace(/\/+$/,'')+'/course',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.ok){ const e=_kvCourseLayers[id]; if(e){ e.ls.forEach(function(l){ e.grp.removeLayer(l); }); delete _kvCourseLayers[id]; } delete _kvCourses[id]; _scheduleCourseStripes();_pcDockScheduleRender(); closePlaceModal(); map.closePopup(); gaEvent('course_del'); }
    else alert('실패(권한 확인)'); }catch(e){ alert('오류'); } }
async function deleteStaticCourse(cid){ if(!isAdmin()) return; if(!confirm('이 코스를 지도에서 숨길까요? (되돌릴 수 있음)')) return;
  try{ const r=await fetch(fapi('/course'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'hidestatic',adminKey:adminKey(),cid:String(cid)})});
    if(r.ok){ _hideStaticCourse(cid); closePlaceModal(); map.closePopup(); gaEvent('course_hide'); } else alert('실패(권한 확인)'); }catch(e){ alert('오류'); } }
function _hideStaticCourse(cid){ _hiddenStaticCids.add(String(cid)); const arr=_staticCidLayers[String(cid)]; if(arr) arr.forEach(function(e){ e.grp.removeLayer(e.l); }); _scheduleCourseStripes();_pcDockScheduleRender(); }
function _applyCourseFocus(){
  if(combinedRouteRefs().length){
    Object.values(_staticCidLayers).forEach(function(entries){entries.forEach(function(e){e.grp.removeLayer(e.l);});});
    Object.values(_kvCourseLayers).forEach(function(e){e.ls.forEach(function(line){e.grp.removeLayer(line);});});
    if(typeof _scheduleCourseStripes==='function')_scheduleCourseStripes();return;
  }
  const id=String(_courseFocusId||'').trim();
  const isFocused=!!id;
  const isKv=isFocused && id.charAt(0)==='k';
  const kvId=isKv?id.slice(1):'';
  const staticId=isFocused && !isKv?id:'';
  const dockSelected=_pcDockIsActive()?String(_pcDockSelected||''):'';
  const preferredExpeditions=_pcDockIsActive()?_pcDockExpeditionChoices():null;
  const member=getUser(), showMemberCourses=!isFocused&&!!(member&&member.uid);
  Object.keys(_staticCidLayers).forEach(function(cid){
    const arr=_staticCidLayers[cid]; if(!arr) return;
    const target='course_c'+cid;
    const defaultVisible=showMemberCourses;
    const canonical=!preferredExpeditions||!_staticExpeditionCids.has(String(cid))||preferredExpeditions.get(Number(cid))==='c'+cid;
    const keep=!_hiddenStaticCids.has(String(cid)) && ((defaultVisible&&canonical&&(!_favOnly||_favSet.has(target))) || (!isKv&&String(cid)===staticId) || dockSelected==='c'+cid);
    arr.forEach(function(e){ if(keep) e.grp.addLayer(e.l); else e.grp.removeLayer(e.l); });
  });
  Object.keys(_kvCourseLayers).forEach(function(cid){
    const e=_kvCourseLayers[cid]; if(!e) return;
    const c=_kvCourses[cid]||{}, target='course_k'+cid;
    const mine=_isCourseOwner(c),defaultVisible=showMemberCourses&&(mine||String(c.owner||'')==='admin')&&(!mine||!_courseHiddenIds.has(String(cid)));
    const round=expeditionNumber(c,'k'+cid),canonical=!preferredExpeditions||!round||preferredExpeditions.get(round)==='k'+cid;
    const keep=(defaultVisible&&canonical&&(!_favOnly||_favSet.has(target))) || (isKv&&String(cid)===kvId) || dockSelected==='k'+cid;
    e.ls.forEach(function(l){ if(keep) e.grp.addLayer(l); else e.grp.removeLayer(l); });
  });
  _scheduleCourseStripes();
}

__COMBINED_ROUTES__

// ---- 장소 검색 (Nominatim) ----
const SearchCtl = L.Control.extend({ options:{position:'topleft'},
  onAdd:function(){
    const d=L.DomUtil.create('div','legend search');
    d.innerHTML='<form id="srchForm"><input id="srchQ" placeholder="장소·주소·행정구역 검색" autocomplete="off"><button type="submit">검색</button></form><div id="srchRes"></div>';
    L.DomEvent.disableClickPropagation(d); L.DomEvent.disableScrollPropagation(d);
    return d;
  }
});
map.addControl(new SearchCtl());
let _res=[], _searchSeq=0;
function closeSearchPreview(cancel){ if(cancel) _searchSeq++; const box=document.getElementById('srchRes'); if(box) box.innerHTML=''; _res=[]; }
let _searchMarker=null;
function showSearchPin(lat,lng,label){
  if(_searchMarker) map.removeLayer(_searchMarker);
  _searchMarker=L.marker([lat,lng],{icon:L.divIcon({className:'search-pin',html:'📍',iconSize:[30,30],iconAnchor:[15,30]}),zIndexOffset:1200})
    .addTo(map).bindPopup('<b>'+pmEsc(label||'검색 위치')+'</b>');
  return _searchMarker;
}
const _adminAreaPane=map.createPane('adminAreaPane');_adminAreaPane.style.zIndex='470';_adminAreaPane.style.pointerEvents='none';
let _adminAreaLayer=null,_adminFocusCtl=null;
function clearAdministrativeArea(){
  if(_adminAreaLayer){try{map.removeLayer(_adminAreaLayer);}catch(e){}_adminAreaLayer=null;}
  const d=document.getElementById('adminFocusBar');if(d)d.classList.remove('on');
}
function _showAdminFocusBar(name,showSource){
  if(!_adminFocusCtl){
    const C=L.Control.extend({options:{position:'topleft'},onAdd:function(){const d=L.DomUtil.create('div','admin-focus-bar');d.id='adminFocusBar';d.innerHTML='<span aria-hidden="true">🗺️</span><span class="admin-focus-name"></span><a class="admin-focus-source" href="/admin_dong/ATTRIBUTION.md" target="_blank" rel="noopener" aria-label="행정동 경계 자료 출처와 라이선스" hidden>ⓘ 출처</a><button class="admin-focus-x" type="button" title="행정구역 강조 해제" aria-label="행정구역 강조 해제">×</button>';L.DomEvent.disableClickPropagation(d);L.DomEvent.disableScrollPropagation(d);d.querySelector('button').onclick=clearAdministrativeArea;return d;}});_adminFocusCtl=new C();map.addControl(_adminFocusCtl);
  }
  const d=document.getElementById('adminFocusBar');if(!d)return;d.querySelector('.admin-focus-name').textContent=name;d.querySelector('.admin-focus-source').hidden=!showSource;d.classList.add('on');
}
async function highlightAdministrativeArea(x){
  const data=x.adminLevel==='L1'?'LT_C_ADSIDO_INFO':((x.adminLevel==='L2'||x.adminLevel==='L2GROUP')?'LT_C_ADSIGG_INFO':(x.adminLevel==='L3'?'LT_C_ADEMD_INFO':'LT_C_ADRI_INFO'));
  _offToast('🗺️ '+x.disp+' 경계를 불러오는 중…');
  try{
    const features=[];
    if(x.adminLevel==='HJD')features.push(await _loadHjdFeature(x));
    else{
      const points=x.adminPoints||[[x.lng,x.lat]],responses=await Promise.all(points.map(function(p){return vworldJsonp('/req/data',{service:'data',version:'2.0',request:'getfeature',format:'json',size:'1',page:'1',geometry:'true',attribute:'true',crs:'EPSG:4326',data:data,geomfilter:'POINT('+Number(p[0])+' '+Number(p[1])+')'},15000);}));
      responses.forEach(function(d){const fc=d&&d.response&&d.response.result&&d.response.result.featureCollection,f=fc&&fc.features&&fc.features[0];if(f&&f.geometry&&!features.some(function(old){return old.id&&f.id&&old.id===f.id;}))features.push(f);});
    }
    if(!features.length)throw new Error('not-found');
    clearAdministrativeArea();if(_searchMarker){map.removeLayer(_searchMarker);_searchMarker=null;}
    const boundary={type:'FeatureCollection',features:features.map(function(f){return _adminDisplayFeature(f,x.disp);})};
    _adminAreaLayer=L.featureGroup().addTo(map);
    L.geoJSON(boundary,{pane:'adminAreaPane',interactive:false,style:{color:'#fff',weight:10,opacity:.92,fill:false,lineJoin:'round',lineCap:'round',smoothFactor:1.5}}).addTo(_adminAreaLayer);
    L.geoJSON(boundary,{pane:'adminAreaPane',interactive:false,style:{color:'#00a8b5',weight:4,opacity:1,fill:false,lineJoin:'round',lineCap:'round',smoothFactor:1.5}}).addTo(_adminAreaLayer);
    const b=_adminAreaLayer.getBounds(),maxZoom=x.adminLevel==='L1'?8:((x.adminLevel==='L2'||x.adminLevel==='L2GROUP')?11:((x.adminLevel==='L3'||x.adminLevel==='HJD')?13:14));if(b&&b.isValid())map.fitBounds(b,{padding:[32,32],maxZoom:maxZoom});
    _showAdminFocusBar(x.disp,x.adminLevel==='HJD');gaEvent('admin_area_highlight',{level:x.adminLevel,name:String(x.disp||'').slice(0,50)});
  }catch(e){_offToast('행정구역 경계를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.');}
}
map.on('click', function(){ closeSearchPreview(true); });
setTimeout(function(){
  const q=document.getElementById('srchQ');
  if(!q) return;
  q.addEventListener('input', function(){ if(!q.value.trim()) closeSearchPreview(true); });
  q.addEventListener('keydown', function(e){ if(e.key==='Escape'){ closeSearchPreview(true); q.blur(); } });
  q.addEventListener('blur', function(){ setTimeout(function(){ const root=document.querySelector('.search'), a=document.activeElement; if(root&&a&&root.contains(a)) return; closeSearchPreview(true); }, 220); });
}, 0);
// 우리 데이터(장소·코스) 이름 검색 — 외부 지오코더보다 먼저
function _localSearch(q){
  const nq=q.replace(/\s/g,'').toLowerCase(); const out=[];
  POINTS.features.forEach(function(f){ const p=f.properties||{}; const o=_placeOver[p.id]||{}; if(o.del) return; const pl=featPlace(f); if(!_visiblePlaceCat(pl.cat)) return; const nm=pl.name||'';
    if(nm.replace(/\s/g,'').toLowerCase().indexOf(nq)>=0){ const c=f.geometry.coordinates;
      out.push({kind:'place', label:(isSpot(nm)?'📍 ':'🛶 ')+nm, lat:c[1], lng:c[0], feat:f}); } });
  if(isAdmin()){
    COURSES.features.forEach(function(f){ const p=f.properties||{}; const nm=p.name||'';
      if(nm.replace(/\s/g,'').toLowerCase().indexOf(nq)>=0){ const cs=f.geometry.coordinates; const m=cs[Math.floor(cs.length/2)];
        out.push({kind:'course', label:'〰️ '+nm, lat:m[1], lng:m[0], feat:f}); } });
  }
  // 관리자 KV 등록분: 등록 장소 + 지형지물(여울/유명지 이름) + KV 코스
  (_kvPlaces||[]).forEach(function(pl){ const nm=pl.name||'';
    if(!_visiblePlaceCat(pl.cat)) return;
    if(nm.replace(/\s/g,'').toLowerCase().indexOf(nq)>=0)
      out.push({kind:'kvplace', label:(pl.cat==='명소'?'📍 ':'🛶 ')+nm, lat:pl.lat, lng:pl.lng, pl:pl}); });
  Object.keys(_obstacles||{}).forEach(function(k){ const o=_obstacles[k]; const nm=o.name||'';
    if(_obAdminOnly(o)&&!isAdmin())return;
    if((nm && nm.replace(/\s/g,'').toLowerCase().indexOf(nq)>=0)||(o.type==='육로'&&nq==='육로')){ const t=OBS_TYPES[o.type]||OBS_TYPES['보'];
      out.push({kind:'obs', label:t.e+' '+nm+(_obAdminOnly(o)?' 🔒 관리자 전용':''), lat:o.lat, lng:o.lng, o:o}); } });
  if(isAdmin()){
    Object.keys(_kvCourses||{}).forEach(function(k){ const c=_kvCourses[k]; const nm=c.name||'';
      if(nm.replace(/\s/g,'').toLowerCase().indexOf(nq)>=0 && c.coords&&c.coords.length){ const m=c.coords[Math.floor(c.coords.length/2)];
        out.push({kind:'kvcourse', label:'〰️ '+nm, lat:m[0], lng:m[1], c:c}); } });
  }
  // 직접 등록한 장소·코스·지형지물이 항상 먼저, 공용 호수 색인은 그 다음에 둔다.
  LAKES.forEach(function(l){
    const names=[l.name].concat(l.aliases||[]), matched=names.find(function(n){ return n.replace(/\s/g,'').toLowerCase().indexOf(nq)>=0; });
    if(matched){
      const alias=matched!==l.name?' · '+matched+'로도 검색됨':'';
      out.push({kind:'lake',label:'🏞️ '+l.name,sub:l.area+' · 호수/저수지'+alias,lat:l.lat,lng:l.lng,lake:l});
    }
  });
  return out.slice(0,12);
}
function _orderedLocalSearch(q,riverLocal,roadLocal){
  return _localSearch(q).concat(riverLocal||[],roadLocal||[]);
}
document.getElementById('srchForm').addEventListener('submit', async (ev)=>{
  ev.preventDefault();
  const q=document.getElementById('srchQ').value.trim(); const box=document.getElementById('srchRes');
  if(!q){ closeSearchPreview(true); return; } const seq=++_searchSeq; box.textContent='검색 중…'; gaEvent('search',{q:q.slice(0,40)});
  // 1) 내 지도 결과 먼저. 관리자는 하천·도로 인덱스를 최초 검색 시 지연 로드한다.
  if(isAdmin()){const loads=[];if(!_riverFeatures.length)loads.push(_loadAdminRivers());if(!_roadFeatures.length)loads.push(_loadAdminRoads());try{await Promise.all(loads);}catch(e){}}
  await _securePlaceSearch(q);
  const riverLocal=_riverSearch(q);await _enrichRiverRegions(riverLocal);
  const roadLocal=_roadSearch(q);
  const local=_orderedLocalSearch(q,riverLocal,roadLocal);   // 직접 등록한 장소·코스 → 호수 → 하천·도로
  // 2) 외부 지오코더 — V-World(도로명·지번·장소) 우선, 없으면 Nominatim 폴백
  let geo=[],admin=await _hjdSearch(q);
  if(VKEY){
    const riQuery=/리$/.test(q.replace(/\s/g,''));
    const rs=await Promise.all([vworldSearch(q,'address','road'), vworldSearch(q,'address','parcel',riQuery?30:8), vworldSearch(q,'place','',riQuery?50:8),vworldDistrictSearch(q)]);
    const rawGeo=[].concat(rs[0],rs[1],rs[2]);admin=rs[3].concat(admin,riQuery?_riCandidates(q,rawGeo):[]);
    const adminSeen={};admin=admin.filter(function(x){const k=x.adminLevel+':'+x.adminId;if(adminSeen[k])return false;adminSeen[k]=true;return true;}).slice(0,20);
    const seen={}; geo=rawGeo.filter(function(x){ const k=x.lat.toFixed(5)+','+x.lng.toFixed(5); if(seen[k])return false; seen[k]=true; return true; }).slice(0,8);
  }
  if(!geo.length){ try{ const r=await fetch('https://nominatim.openstreetmap.org/search?format=json&countrycodes=kr&accept-language=ko&limit=6&q='+encodeURIComponent(q)); const nj=await r.json(); geo=nj.map(function(x){ const disp=x.display_name||''; return {lat:+x.lat, lng:+x.lon, title:(x.name||disp.split(',')[0]||disp), addr:disp, region:_regionText(disp), disp:disp}; }); }catch(e){} }
  await _enrichGeoRegions(geo);
  if(seq!==_searchSeq) return;
  const geoRows=geo.map(function(x){ return {kind:'geo', label:'🔎 '+_cleanSearchText(x.title||x.disp||'검색 결과'), sub:x.region||x.addr||'', lat:x.lat, lng:x.lng, disp:x.disp||x.addr||x.title}; });
  _res=local.concat(admin,geoRows);
  if(!_res.length){ box.textContent='결과 없음'; setTimeout(function(){ if(seq===_searchSeq) closeSearchPreview(false); }, 1400); return; }
  let offset=0,html='';if(local.length){html+='<div class="sr-head">내 지도</div>'+local.map(function(x,i){return _srHtml(x,offset+i);}).join('');offset+=local.length;}
  if(admin.length){html+='<div class="sr-head">행정구역</div>'+admin.map(function(x,i){return _srHtml(x,offset+i);}).join('');offset+=admin.length;}
  if(geoRows.length)html+='<div class="sr-head">일반 검색</div>'+geoRows.map(function(x,i){return _srHtml(x,offset+i);}).join('');
  box.innerHTML=html;
  box.querySelectorAll('a').forEach(function(a){ a.addEventListener('click',function(ze){
    ze.preventDefault(); const x=_res[a.dataset.i];
    closeSearchPreview(false); const _si=document.getElementById('srchQ'); if(_si) _si.blur();   // 선택 후 미리보기 리스트 닫기
    if(x.kind==='river'){ clearAdministrativeArea();focusRiverSearch(x); return; }
    if(x.kind==='road'){ clearAdministrativeArea();focusRoadSearch(x); return; }
    if(x.kind==='admin'){ highlightAdministrativeArea(x); return; }
    clearRiverSearch();
    clearAdministrativeArea();
    _roadSearchFocus.clearLayers();
    const pin=showSearchPin(x.lat,x.lng,(x.disp||x.label||q).replace(/^[^가-힣A-Za-z0-9]+/,''));
    if(x.kind==='lake'){ if(x.lake.bounds) map.fitBounds(x.lake.bounds,{padding:[24,24],maxZoom:12}); else map.setView([x.lat,x.lng],11); pin.setPopupContent('<b>'+pmEsc(x.lake.name)+'</b><br><small>'+pmEsc(x.lake.area)+'</small>').openPopup(); }
    else if(x.kind==='place'){ map.setView([x.lat,x.lng],15); openPlaceModal(featPlace(x.feat)); }
    else if(x.kind==='course'){ const cid=(x.feat.properties||{}).cid,cs=x.feat.geometry.coordinates.map(function(c){return [c[1],c[0]];}); if(_pcDockIsActive()&&cid!=null)_pcDockSelect('c'+cid,true);else _fitAndPop(cs, x.feat.properties.name, x.feat.properties.km); }
    else if(x.kind==='kvplace'){ map.setView([x.lat,x.lng],15); openPlaceModal(x.pl); }
    else if(x.kind==='obs'&&x.o.type==='육로'){focusWalkingTrail(x.o.id);}
    else if(x.kind==='obs'){ map.setView([x.lat,x.lng],16); L.popup().setLatLng([x.lat,x.lng]).setContent(obsPopup(x.o)).openOn(map); }
    else if(x.kind==='kvcourse'){ if(_pcDockIsActive())_pcDockSelect('k'+x.c.id,true);else _fitAndPop(x.c.coords, x.c.name, x.c.km); }
    else { map.setView([x.lat,x.lng],14); pin.setPopupContent('<b>'+(x.disp||q).slice(0,50)+'</b>'+extLinks(x.lat,x.lng,q)).openPopup(); }
  }); });
});

// ---- 물길 거리측정 (두 점 클릭 → 강 따라 거리) ----
// 출발→경유…→완료. 완료한 측정은 유지(호버 거리표시 + ✕닫기), 여러 개 동시.
let measPts=[], measSegs=[];
let measMode='water'; try{ measMode=localStorage.getItem('mc_measmode')||'water'; }catch(e){}   // water=물길따라 / straight=직선
const measDraft=L.layerGroup().addTo(map);   // 측정 중 임시 표시
const measDone=L.layerGroup().addTo(map);    // 완료된 측정(영구)
const MeasureCtl = L.Control.extend({ options:{position:'topleft'},
  onAdd:function(){
    const d=L.DomUtil.create('div','measbtn'); d.id='measBtnBox'; d.innerHTML='📏 코스만들기<br><span class="meas-sub">(거리측정)</span>';
    L.DomEvent.disableClickPropagation(d); L.DomEvent.disableScrollPropagation(d);
    L.DomEvent.on(d,'click',function(e){ L.DomEvent.preventDefault(e); measureMode?finishMeasure():startMeasure(); });
    return d;
  }
});
map.addControl(new MeasureCtl());
// 코스 연결 방식 선택(물길/직선)
const MeasModeCtl=L.Control.extend({ options:{position:'topleft'},
  onAdd:function(){ const d=L.DomUtil.create('div','measmode'); d.id='measModeBtn';
    d.innerHTML='<span class="meas-mode-label">코스 연결 방식</span><div class="meas-mode-options" role="group" aria-label="코스 연결 방식"><button type="button" data-mode="water">🌊 물길 따라</button><button type="button" data-mode="straight">📏 직선 연결</button></div>';
    L.DomEvent.disableClickPropagation(d); L.DomEvent.disableScrollPropagation(d);
    L.DomEvent.on(d,'click',function(e){ const button=e.target.closest('button[data-mode]');if(!button)return;L.DomEvent.preventDefault(e);
      measMode=button.dataset.mode; try{localStorage.setItem('mc_measmode',measMode);}catch(e){} updateMeasModeBtn();
      if(measureMode) measHint('이후 구간은 '+(measMode==='water'?'🌊물길(실선)':'📏직선(점선)')+'으로 측정 — 모드 섞어 써도 됩니다');
    });
    updateMeasModeBtn(d); return d; } });
map.addControl(new MeasModeCtl());
function updateMeasModeBtn(d){ d=d||document.getElementById('measModeBtn'); if(!d) return; d.querySelectorAll('button[data-mode]').forEach(function(button){const selected=button.dataset.mode===measMode;button.setAttribute('aria-pressed',String(selected));button.textContent=(selected?'✓ ':'')+(button.dataset.mode==='water'?'🌊 물길 따라':'📏 직선 연결');}); }
function updateMeasBtn(){
  const b=document.getElementById('measBtnBox'); if(!b) return;
  b.classList.toggle('on', measureMode);
  if(!measureMode){ b.innerHTML='📏 코스만들기<br><span class="meas-sub">(거리측정)</span>'; return; }
  const km=measSegs.reduce(function(s,x){return s+x.km;},0);
  b.innerHTML = (measPts.length<1) ? '📍 출발점 클릭'
    : '🏁 완료 ('+km.toFixed(1)+'km)'
      +(measSegs.length?'<span class="mx" id="measUndo">한구간취소</span>':'')
      +'<span class="mx" id="measCancel">취소</span>';
  const u=document.getElementById('measUndo');
  if(u) L.DomEvent.on(u,'click',function(e){ L.DomEvent.stop(e); undoLastMeasureSegment(); });
  const c=document.getElementById('measCancel');
  if(c) L.DomEvent.on(c,'click',function(e){ L.DomEvent.stop(e); cancelMeasure(); });
}
function positionHint(){
  const h=document.getElementById('hint');if(!h)return;
  const bar=document.getElementById('tripbar');if(!document.documentElement.classList.contains('tour-mode')||!bar||getComputedStyle(bar).display==='none'){h.style.bottom='';return;}
  const barBottom=parseFloat(getComputedStyle(bar).bottom)||0;
  h.style.bottom=Math.min(bar.offsetHeight+barBottom+12,Math.max(10,document.body.getBoundingClientRect().height-h.offsetHeight-8))+'px';
}
window.addEventListener('resize',positionHint);
if(window.visualViewport)window.visualViewport.addEventListener('resize',positionHint);
function measHint(s){ const h=document.getElementById('hint'); if(!h) return; if(s){ h.textContent=s; h.style.opacity='1'; positionHint();clearTimeout(window._mhid); } else { h.style.opacity='0'; } }
function _showMeasMode(on){ const m=document.getElementById('measModeBtn'); if(m) m.style.display=on?'block':'none'; }
function startMeasure(){ measureMode=true; measPts=[]; measSegs=[]; _measQueue=[]; measDraft.clearLayers(); map.getContainer().style.cursor='crosshair'; updateMeasBtn(); _showMeasMode(true);
  measHint('🗺️ 지도를 탭해 출발점을 찍으세요 ('+(measMode==='water'?'🌊물길 따라':'📏직선')+' 모드 · 좌상단에서 전환)'); }
function cancelMeasure(){ measureMode=false; measPts=[]; measSegs=[]; _measQueue=[]; measDraft.clearLayers(); map.getContainer().style.cursor=''; updateMeasBtn(); _showMeasMode(false); measHint(false); }
let _measQueue=[], _measRunning=false;
function _segName(i,totalPts){
  if(totalPts<=2) return '출발~도착';
  const lastSeg=totalPts-2;
  if(i===0) return '출발~경유1';
  if(i===lastSeg) return '경유'+i+'~도착';
  return '경유'+i+'~경유'+(i+1);
}
function _fmtMeasKm(km){ return Number(km||0).toFixed(2).replace(/0$/,'').replace(/\.0$/,''); }
function _segmentDistanceCardHtml(n,km,cumulativeKm,approx,waypointName){
  return '<div class="meas-seg-card">'+(waypointName?'<div class="course-segment-name">'+pmEsc(waypointName)+'</div>':'')+'<div class="meas-seg-net"><span class="meas-seg-num">'+n+'</span>구간 '+_fmtMeasKm(km)+' km</div><div class="meas-seg-cum">Σ 누적 '+_fmtMeasKm(cumulativeKm)+' km</div>'+(approx?'<div class="course-segment-estimate">위치 추정</div>':'')+'</div>';
}
function _addSegLabel(grp, coords, i, km, cumulativeKm){
  if(!coords||!coords.length) return;
  const end=coords[coords.length-1], n=i+1;
  const html=_segmentDistanceCardHtml(n,km,cumulativeKm);
  L.marker(end,{icon:L.divIcon({className:'meas-seg-label',html:html,iconSize:[112,52],iconAnchor:[56,66]}),interactive:false,zIndexOffset:700+i}).addTo(grp);
}
function _drawMeasAccess(grp, access){
  (access||[]).forEach(function(a){
    if(!a||a.length<2||map.distance(a[0],a[1])<12) return;
    L.polyline(a,{color:'#607d8b',weight:2.5,opacity:.8,dashArray:'3,6',interactive:false}).addTo(grp);
  });
}
function _redrawMeasDraft(){
  measDraft.clearLayers();
  let cumulativeKm=0;
  measSegs.forEach(function(sg,i){
    cumulativeKm+=sg.km;
    _drawMeasAccess(measDraft,sg.access);
    L.polyline(sg.waterCoords||sg.coords,{color:'#ff7043',weight:4,opacity:.85,dashArray:sg.straight?'6,8':null}).addTo(measDraft);
    _addSegLabel(measDraft,sg.coords,i,sg.km,cumulativeKm);
  });
  measPts.forEach(function(p){ L.circleMarker(p,{radius:5,color:'#bf360c',fillColor:'#ff7043',fillOpacity:1}).addTo(measDraft); });
}
function undoLastMeasureSegment(){
  if(!measureMode || !measSegs.length) return;
  if(_measRunning || _measQueue.length){ measHint('계산 중인 구간이 끝난 뒤 한 구간 취소할 수 있어요'); return; }
  measSegs.pop();
  measPts.pop();
  _redrawMeasDraft();
  updateMeasBtn();
  measHint(measSegs.length?'마지막 구간을 취소했습니다':'출발점만 남았습니다');
}
map.on('click', function(e){
  if(!measureMode) return;
  _measPickPoint(e.latlng);
});
async function _runMeasQueue(){
  if(_measRunning) return; _measRunning=true;
  while(_measQueue.length){
    const item=_measQueue.shift(), pt=item.pt, segMode=item.mode||measMode;
    if(measPts.length===0){ measPts.push(pt); _redrawMeasDraft(); updateMeasBtn(); continue; }
    const last=measPts[measPts.length-1];
    let seg=null;
    if(segMode==='straight'){   // 직선 모드: 즉시 직선 구간
      seg={coords:[[last.lat,last.lng],[pt.lat,pt.lng]], km:map.distance([last.lat,last.lng],[pt.lat,pt.lng])/1000, straight:true};
    } else {
      const b=document.getElementById('measBtnBox'); if(b) b.innerHTML='⏳ 물길 계산 중…';
      try{ seg=await waterRoute(last, pt); }catch(err){ seg={err:'overpass'}; }
    }
    if(!seg || seg.err){
      const why=seg&&seg.err==='overpass'?'서버 혼잡 — 잠시 후 다시 클릭':seg&&seg.err==='farwater'?'연결할 물길을 찾지 못했습니다':seg&&seg.err==='detour'?'비정상적으로 우회하는 물길입니다<br><small>경유지를 추가해 구간을 나눠주세요</small>':seg&&seg.err==='landcross'?'육지를 가로지르는 경로여서 표시하지 않았습니다<br><small>물 위에 경유지를 추가해 주세요</small>':'이 구간 물길 못 찾음<br><small>더 가까운 점/경유지를 찍어보세요</small>';
      L.popup({closeButton:false}).setLatLng(pt).setContent(why).openOn(map);
      _redrawMeasDraft();
      updateMeasBtn(); continue;   // 이 점은 건너뛰고 다음 점은 마지막 성공점에서 이어감
    }
    measSegs.push(seg); measPts.push(pt); _redrawMeasDraft(); updateMeasBtn();
    measHint(seg.access&&seg.access.length?'회색 점선은 물길과 선택 지점을 잇는 직선 구간입니다':'지점 '+measPts.length+'개 · 계속 탭하거나, 좌상단 "🏁 완료"를 누르면 거리가 나와요');
  }
  _measRunning=false;
}
let _lastMeasureShare=null,_lastMeasureShortUrl='';
function _encMeasure(coords){let out='',la=0,ln=0;function one(v){v=v<0?~(v<<1):(v<<1);while(v>=32){out+=String.fromCharCode((32|(v&31))+63);v>>=5;}out+=String.fromCharCode(v+63);}coords.forEach(function(p){const a=Math.round(+p[0]*1e5),b=Math.round(+p[1]*1e5);one(a-la);one(b-ln);la=a;ln=b;});return out;}
function _decMeasure(s){let i=0,la=0,ln=0,out=[];function one(){let r=0,sh=0,c;do{if(i>=s.length)throw 0;c=s.charCodeAt(i++)-63;r|=(c&31)<<sh;sh+=5;}while(c>=32);return (r&1)?~(r>>1):(r>>1);}try{while(i<s.length&&out.length<6000){la+=one();ln+=one();out.push([la/1e5,ln/1e5]);}}catch(e){return [];}return out;}
function measureShareUrl(data){const u=new URL(location.origin+location.pathname);u.searchParams.set('measure',_encMeasure(data.coords));u.searchParams.set('km',Number(data.km||0).toFixed(2));return u.toString();}
async function _prepareMeasureShare(data){const ref=data;_lastMeasureShortUrl='';const u=getUser(),body={path:_encMeasure(data.coords),km:Number(data.km||0)};if(u&&u.uid){body.id=u.uid;body.tok=u.tok||'';}if(isAdmin())body.adminKey=adminKey();if(!body.id&&!body.adminKey)return;try{const r=await fetch(fapi('/measure-share'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),d=await r.json();if(r.ok&&d&&/^m[0-9a-f]{20}$/.test(d.id||'')&&_lastMeasureShare===ref){const out=new URL(location.origin+location.pathname);out.searchParams.set('measure',d.id);_lastMeasureShortUrl=out.toString();}}catch(e){}}
function shareMeasureResult(){if(!_lastMeasureShare)return;const u=_lastMeasureShortUrl||measureShareUrl(_lastMeasureShare);gaEvent('measure_share',{km:Math.round(_lastMeasureShare.km*10)/10,short:!!_lastMeasureShortUrl});if(navigator.share){navigator.share({title:'카누맵 거리측정 '+_lastMeasureShare.km.toFixed(2)+'km',url:u}).catch(function(){});}else if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(u).then(function(){alert('거리측정 링크가 복사됐어요!');}).catch(function(){prompt('아래 링크 복사',u);});}else prompt('아래 링크 복사',u);}
function _renderSharedMeasure(coords,km){if(coords.length<2)return;const grp=L.layerGroup().addTo(measDone),line=L.polyline(coords,{color:'#ff7043',weight:5,opacity:.95,lineCap:'round'}).addTo(grp);L.circleMarker(coords[0],{radius:5,color:'#fff',weight:2,fillColor:'#2e7d32',fillOpacity:1}).addTo(grp);L.circleMarker(coords[coords.length-1],{radius:5,color:'#fff',weight:2,fillColor:'#c62828',fillOpacity:1}).addTo(grp);try{map.fitBounds(line.getBounds().pad(.15));}catch(e){}L.popup({closeButton:true}).setLatLng(coords[Math.floor(coords.length/2)]).setContent('<b>공유된 거리측정</b>'+(isFinite(km)?'<br>'+km.toFixed(2)+'km':'')).openOn(map);gaEvent('measure_share_open');}
async function showSharedMeasure(){const q=new URLSearchParams(location.search),s=q.get('measure');if(!s)return;let encoded=s,km=parseFloat(q.get('km'));if(/^m[0-9a-f]{20}$/.test(s)){try{const r=await fetch(fapi('/measure-share?id='+encodeURIComponent(s)+'&rev=2'),{cache:'force-cache'}),d=await r.json();if(!r.ok||!d||!d.ok)return;encoded=d.path||'';km=Number(d.km);}catch(e){return;}}_renderSharedMeasure(_decMeasure(encoded),km);}
function finishMeasure(){
  if(measPts.length<2){ cancelMeasure(); return; }
  const km=measSegs.reduce(function(s,x){return s+x.km;},0);
  measDraft.clearLayers();
  const grp=L.layerGroup().addTo(measDone);
  const totalPts=measPts.length;
  let cumulativeKm=0;
  measSegs.forEach(function(sg,i){
    cumulativeKm+=sg.km;
    const label=_segName(i,totalPts)+' · '+sg.km.toFixed(2)+'km';
    _drawMeasAccess(grp,sg.access);
    L.polyline(sg.waterCoords||sg.coords,{color:'#ff7043',weight:5,opacity:.95,lineCap:'round',dashArray:sg.straight?'6,8':null})
      .bindTooltip(label,{sticky:true,opacity:.95}).addTo(grp);
    _addSegLabel(grp,sg.coords,i,sg.km,cumulativeKm);
  });
  measPts.forEach(function(p){ L.circleMarker(p,{radius:4,color:'#bf360c',fillColor:'#ff7043',fillOpacity:1}).addTo(grp); });
  const end=measPts[measPts.length-1];
  const pill=L.marker(end,{icon:L.divIcon({className:'meas-pill',html:km.toFixed(1)+'km&nbsp;✕',iconSize:[64,22],iconAnchor:[32,-12]}),riseOnHover:true}).addTo(grp);
  pill.on('click', function(){ measDone.removeLayer(grp); });
  pill.bindTooltip('클릭하면 이 측정 삭제',{direction:'top'});
  gaEvent('measure_done',{km:Math.round(km*10)/10, points:measPts.length});
  let cc=[]; measSegs.forEach(function(sg,i){ cc=cc.concat(i?sg.coords.slice(1):sg.coords); });
  cc=cc.map(function(p){return [+(+p[0]).toFixed(6),+(+p[1]).toFixed(6)];});
  _lastMeasureShare={coords:cc,km:Math.round(km*100)/100}; _prepareMeasureShare(_lastMeasureShare);
  let resultBtns='<button class="addplace-btn" onclick="shareMeasureResult()">🔗 거리 공유</button>';
  if(isAdmin() || _curUid()){   // 로그인 사용자도 이 경로를 자기 코스로 등록
    const riverCounts={};measSegs.forEach(function(sg){if(sg.riverName)riverCounts[sg.riverName]=(riverCounts[sg.riverName]||0)+1;});
    const riverName=Object.keys(riverCounts).sort(function(a,b){return riverCounts[b]-riverCounts[a];})[0]||'';
    const first=measPts[0],lastPt=measPts[measPts.length-1];
    _lastCourse={coords:cc, km:Math.round(km*100)/100, riverName:riverName,
      start:{lat:first.lat,lng:first.lng,label:first._measLabel||''},end:{lat:lastPt.lat,lng:lastPt.lng,label:lastPt._measLabel||''},
      segments:measSegs.map(function(sg,i){ return {name:_segName(i,totalPts), km:Math.round(sg.km*100)/100, mode:sg.straight?'straight':'water', end:[measPts[i+1].lat,measPts[i+1].lng]}; })};
    resultBtns+=' <button class="addplace-btn" onclick="saveCoursePrompt()">💾 코스로 등록</button>';
  }
  L.popup({closeButton:true}).setLatLng(end).setContent('<b>측정 '+km.toFixed(2)+'km</b><br>'+resultBtns).openOn(map);
  measureMode=false; measPts=[]; measSegs=[]; map.getContainer().style.cursor=''; updateMeasBtn(); _showMeasMode(false); measHint(false);
}
setTimeout(showSharedMeasure,0);
let _lastCourse=null, _cmMode='add', _cmCourse=null;
let _cmNameTouched=false;
let _courseAnalysisSeq=0;
const COURSE_CATS=['초심자코스','엑스페디션','번버리Pick','기타'];
function _deg2rad(n){ return n*Math.PI/180; }
function _haversineKm(a,b){
  if(!a||!b) return Infinity;
  const R=6371;
  const dLat=_deg2rad((b[0]-a[0]||0));
  const dLng=_deg2rad((b[1]-a[1]||0));
  const la1=_deg2rad(a[0]), la2=_deg2rad(b[0]);
  const h=Math.sin(dLat/2)*Math.sin(dLat/2)+Math.cos(la1)*Math.cos(la2)*Math.sin(dLng/2)*Math.sin(dLng/2);
  return 2*R*Math.asin(Math.sqrt(h));
}
function _courseCenter(coords){
  if(!coords||!coords.length) return null;
  let lat=0,lng=0,n=0;
  coords.forEach(function(p){ if(p&&isFinite(p[0])&&isFinite(p[1])){ lat+=+p[0]; lng+=+p[1]; n++; } });
  return n?{lat:lat/n,lng:lng/n}:null;
}
function _coursePointMinKm(pt, coords){
  let best=Infinity;
  coords.forEach(function(p){ const d=_haversineKm(pt,p); if(d<best) best=d; });
  return best;
}
function _courseStationRank(course, limit){
  if(!_routeRiverPromise)_routeRiverPromise=fetch('rivers.geojson?v='+DATAVER.rivers).then(function(r){if(!r.ok)throw 0;return r.json();}).catch(function(){return {features:[]};});
  return Promise.all([import('/assets/course-stations.mjs?v=20261014'),_routeRiverPromise]).then(function(parts){
    return parts[0].rankCourseStations(course,WLSTN,parts[1].features,{maxResults:limit});
  }).catch(function(){return [];});
}
function _stageRank(label){ return label==='심각'?4:label==='경계'?3:label==='주의'?2:label==='관심'?1:0; }
function _trendClass(d){ return d>0.03?'up':(d<-0.03?'down':'flat'); }
function _fmtDelta(d){ if(!isFinite(d)) return '변화 없음'; if(Math.abs(d)<0.01) return '보합'; return (d>0?'▲ +':'▼ ')+Math.abs(d).toFixed(2)+'m/24h'; }
function _fmtMm(v){ return isFinite(v)?(v<10?v.toFixed(1):Math.round(v)):'-'; }
function _wlRecentTrend(cd){
  if(!HRFCO_KEY) return Promise.resolve(null);
  const now=new Date(), from=new Date(now.getTime()-24*3600*1000);
  return fetch('https://api.hrfco.go.kr/'+HRFCO_KEY+'/waterlevel/list/1H/'+cd+'/'+_hrfcoYmdh(from)+'/'+_hrfcoYmdh(now)+'.json')
    .then(function(r){return r.json();})
    .then(function(j){
      const vals=(j.content||[]).map(function(x){return parseFloat(x.wl);}).filter(isFinite).reverse();
      if(vals.length<2) return null;
      const first=vals[0], last=vals[vals.length-1];
      return {start:first,end:last,delta:last-first,min:Math.min.apply(null,vals),max:Math.max.apply(null,vals)};
    })
    .catch(function(){ return null; });
}
function _courseVerdict(risk,wx){
  if(risk>=3) return {label:'비추천', cls:'cm-ana-bad', note:'경보 수위 또는 그에 준하는 상태입니다.'};
  if(risk===2 || (wx&&(wx.rain24>=15 || wx.wind24>=8))) return {label:'주의', cls:'', note:'수위 또는 날씨 조건을 함께 봐야 합니다.'};
  return {label:'적합', cls:'', note:'현재 기준으로는 큰 문제 없어 보입니다.'};
}
function _dayRisk(wxDay){
  if(!wxDay) return 0;
  if((+wxDay.rain||0)>=30 || (+wxDay.wmax||0)>=12) return 2;
  if((+wxDay.rain||0)>=15 || (+wxDay.wmax||0)>=8) return 1;
  return 0;
}
function _riskLabel(v){ return v>=2?'위험':(v===1?'⚠️ 주의':'안정'); }
async function renderCourseAnalysis(course,targetId){
  const box=document.getElementById(targetId||'cmAnalysis');
  if(!box) return;
  const coords=(course&&course.coords)||[];
  if(coords.length<2){ box.innerHTML=''; return; }
  const seq=++_courseAnalysisSeq;
  const center=_courseCenter(coords);
  box.innerHTML='<div class="cm-analysis-h"><span>코스 분석 <span class="beta-tag">BETA</span></span><button type="button" class="cm-analysis-close" onclick="toggleCourseAnalysis()" title="닫기">×</button></div><div class="cm-ana-line">분석 중…</div>';
  const stationP=_courseStationRank(course, 6);
  const wxP=center?fetchWeatherData(center.lat, center.lng):Promise.resolve(null);
  const stations=await stationP;
  const wlPs=stations.map(function(x){ return Promise.all([_wlGet(x.station), _wlRecentTrend(x.station.cd)]).then(function(arr){
    return {station:x.station,relation:x.relation,dist:x.distanceKm,rec:arr[0],tr:arr[1]};
  }); });
  const [wx, rows]=await Promise.all([wxP, Promise.all(wlPs)]);
  if(seq!==_courseAnalysisSeq) return;
  let risk=0, wxRisk=0, dailyCards='';
  if(wx){
    const rain24=wx.hours.slice(0,8).reduce(function(s,h){ return s+(+h.rain||0); },0);
    const wind24=Math.max.apply(null, wx.hours.slice(0,8).map(function(h){ return +h.wind||0; }).concat([0]));
    wx.rain24=rain24; wx.wind24=wind24;
    if(rain24>=30 || wind24>=12) wxRisk=2; else if(rain24>=15 || wind24>=8) wxRisk=1;
    dailyCards=wx.days.slice(0,7).map(function(d){
      const dr=_dayRisk(d), lbl=_riskLabel(dr);
      return '<div class="cm-ana-card cm-day-card"><div class="cm-ana-title">'+pmEsc(d.label||'')+'</div>'
        +'<div class="cm-ana-line">'+_wxEmoji(d.code)+' 최고 '+Math.round(d.tmax)+'° · 비 '+_fmtMm(d.rain)+'㎜ · 바람 '+d.wmax.toFixed(1)+'㎧</div>'
        +'<div class="cm-ana-line"><b>'+lbl+'</b> · '+(dr===2?'강수/풍속이 높은 편':dr===1?'비·바람 영향 가능':'현재 조건상 안정적')+'</div></div>';
    }).join('');
  }
  const cards=rows.map(function(x,i){
    const s=x.station, rec=x.rec||{}, tr=x.tr||null;
    const level=(rec&&isFinite(parseFloat(rec.wl)))?parseFloat(rec.wl):NaN;
    const st=_wlStage(level, s); risk=Math.max(risk,_stageRank(st[0]));
    const extra=tr&&isFinite(tr.delta)?(' · '+_fmtDelta(tr.delta)):'';
    return '<div class="cm-ana-card cm-station-card"><div class="cm-ana-title"><span class="cm-station-relation">'+pmEsc(x.relation)+'</span> '+pmEsc(s.nm||'수위관측소')+'</div>'
      +'<div class="cm-ana-line">'+(x.relation==='코스 내'?'코스와 '+x.dist.toFixed(1)+'km':x.relation+' 쪽 물길 '+x.dist.toFixed(1)+'km')+'</div>'
      +'<div class="cm-ana-line"><b style="color:'+st[1]+'">'+st[0]+'</b> '
      +(isFinite(level)?level.toFixed(2)+'m':'값 없음')+extra
      +(st[0]!=='정상'?' · 기준 '+(s.att||'-')+' / '+(s.wrn||'-')+' / '+(s.alm||'-')+' / '+(s.srs||'-'):'')
      +'</div>'
      +(rec&&rec.t?'<div class="cm-ana-line">'+pmEsc(_wlTime(rec.t))+' 관측</div>':'')
      +(tr&&isFinite(tr.delta)?'<div class="cm-ana-line" style="color:#778">24시간 범위 '+tr.min.toFixed(2)+'~'+tr.max.toFixed(2)+'m</div>':'')
      +'<div class="cm-ana-line" data-course-year="'+i+'">최근 12개월 수위 불러오는 중…</div>'
      +'</div>';
  }).join('');
  const verdict=_courseVerdict(Math.max(risk,wxRisk), wx);
  const wxLine=wx?('<div class="cm-ana-card"><div class="cm-ana-title">날씨</div><div class="cm-ana-line">'
    +'현재 '+_wxEmoji(wx.code)+' '+wx.temp.toFixed(0)+'° · 바람 '+wx.wind.toFixed(1)+'㎧ · 강수 '+_fmtMm(wx.rain)+'㎜'
    +'</div><div class="cm-ana-line">향후 24시간 강수 '+(wx.rain24||0).toFixed(1)+'㎜ · 최대풍속 '+(wx.wind24||0).toFixed(1)+'㎧</div></div>'):'';
  box.innerHTML='<div class="cm-analysis-h"><span>코스 분석 <span class="beta-tag">BETA</span></span><button type="button" class="cm-analysis-close" onclick="toggleCourseAnalysis()" title="닫기">×</button></div>'
    +(wxLine||'')
    +'<div class="cm-ana-card"><div class="cm-ana-title">판정</div><div class="cm-ana-line"><b>'+(verdict.label)+'</b> · '+verdict.note+'</div></div>'
    +(dailyCards?'<div class="cm-row-hint"><span>7일 예보</span><span>← 좌우로 스크롤 →</span></div><div class="cm-row">'+dailyCards+'</div>':'')
    +'<div class="cm-row-hint"><span>코스 물길 수위관측소</span><span>← 좌우로 스크롤 →</span></div>'
    +(cards?'<div class="cm-row">'+cards+'</div><div class="cm-ana-line">상·하류는 코스 출발→도착 방향 기준 추정입니다. 12개월 위치는 안전 기준이 아니며 실제 유향·현장 상황을 확인하세요.</div>':'<div class="cm-ana-line">같은 물길로 확인되는 수위관측소가 없습니다.</div>');
  rows.forEach(function(x,i){
    const level=parseFloat(x.rec&&x.rec.wl),cd=(x.rec&&x.rec.cd)||x.station.cd;
    _wlYear(cd,level).then(function(html){
      if(seq!==_courseAnalysisSeq)return;
      const el=box.querySelector('[data-course-year="'+i+'"]');
      if(el)el.innerHTML=html||'최근 12개월 수위 자료 부족';
    });
  });
}
function closeCourseModal(){ document.getElementById('courseModal').classList.remove('open');_wpEditor=null;if(_wpPicking)_wpEndPick(); }
function _splitCourse(name){   // 이름 -> {cat, no, desc}
  name=canonicalCourseName(name).replace(/^마이카누\s+(?=엑스페디션)/,'');
  for(let i=0;i<COURSE_CATS.length-1;i++){
    const c=COURSE_CATS[i];
    if((name||'').indexOf(c)===0&&(c!=='번버리Pick'||/^번버리Pick(?:\s|$)/.test(name||''))){
      let rest=name.slice(c.length).trim(), no='';
      if(rest.charAt(0)==='#'){
        rest=rest.slice(1).trim();
        const m=rest.match(/^(\S+)(?:\s+(.*))?$/);
        if(m){ no=m[1]||''; rest=m[2]||''; }
      }
      return {cat:c, no:no, desc:rest.trim()};
    }
  }
  return {cat:'기타', no:'', desc:(name||'').trim()};
}
function _courseNo(v){ return (v||'').trim().replace(/^#+/,'').trim().replace(/\s+/g,''); }
function _joinCourse(cat,no,desc){
  desc=(desc||'').trim();
  if(cat==='기타') return desc;
  if(cat==='번버리Pick') return cat+(desc?' '+desc:'');
  no=_courseNo(no);
  return (cat==='엑스페디션'?'마이카누 엑스페디션':cat)+(no?(cat==='엑스페디션'?' #':'#')+no:'')+(desc?' '+desc:'');
}
function _cmCat(){ const e=document.querySelector('#cmBody .seg-b.on'); return e?e.getAttribute('data-cat'):'초심자코스'; }
function _cmNo(){ const e=document.getElementById('cmNo'); return e?_courseNo(e.value):''; }
function _cmColor(){ const e=document.querySelector('#cmPalette .cm-color.on'); return e?validCourseColor(e.getAttribute('data-color')):''; }
function _cmCharacter(kind){const e=document.querySelector('#cmBody [data-character="'+kind+'"][aria-pressed="true"]');return e?e.dataset.value:'';}
function cmPickCharacter(el){el.parentElement.querySelectorAll('[data-character]').forEach(function(x){x.setAttribute('aria-pressed',String(x===el));});}
function _cmCharacterButtons(kind,values,selected){return '<div class="course-character-row" role="group" aria-label="'+(kind==='water'?'수면 환경':'진행 방식')+'">'+values.map(function(x){return '<button type="button" data-character="'+kind+'" data-value="'+x[0]+'" aria-pressed="'+String(x[0]===selected)+'" onclick="cmPickCharacter(this)">'+x[1]+'</button>';}).join('')+'</div>';}
function cmPickColor(el){ document.querySelectorAll('#cmPalette .cm-color').forEach(function(x){x.classList.remove('on');x.setAttribute('aria-pressed','false');});el.classList.add('on');el.setAttribute('aria-pressed','true'); }
function _cmUpdateNoRow(){ const row=document.getElementById('cmNoRow'); if(row) row.style.display=(['기타','번버리Pick'].includes(_cmCat())?'none':'block'); }
function cmPickCat(el){ const bs=document.querySelectorAll('#cmBody .seg-b'); for(let i=0;i<bs.length;i++) bs[i].classList.remove('on'); el.classList.add('on'); _cmUpdateNoRow(); cmPreview(); }
function cmPreview(){ const p=document.getElementById('cmPrev'); if(!p) return; p.textContent=_joinCourse(_cmCat(),_cmNo(),(document.getElementById('cmName').value||''))||'—'; }
function _shortCoursePlace(label,addr){
  label=(label||'').trim();
  function localAddress(value){let p=(value||'').trim().split(/\s+/).filter(Boolean),province=-1;for(let j=0;j<p.length;j++)if(/(특별자치도|도)$/.test(p[j]))province=j;if(province>=0)p=p.slice(province+1);else{const i=p.findIndex(function(x){return /(특별시|광역시|특별자치시|시|군|구)$/.test(x);});if(i>=0)p=p.slice(i);}p=p.filter(function(x,i){return !i||x!==p[i-1];});return p.join(' ');}
  function regionText(value){const p=localAddress(value).split(/\s+/).filter(Boolean);if(!p.length)return '';const r=[p[0]];if(/시$/.test(p[0])&&p[1]&&/구$/.test(p[1]))r.push(p[1]);return r.join(' ');}
  if(label){const halves=label.split(/\s+-\s+/),raw=(halves[0]||'').replace(/\([^)]*\)/g,'').trim(),region=regionText(raw),place=(halves.length>1?halves.slice(1).join(' - '):label).replace(/^(춘천|양구|곡성|구례|연천|홍천|인제|화천)\s*[()]/,'').trim();if(/(?:특별자치도|도|특별시|광역시|특별자치시|\S+[시군구])\s/.test(place))return localAddress(place);return (region&&place.indexOf(region)!==0?region+' ':'')+place;}
  return localAddress(addr);
}
async function _coursePointName(x){
  if(!x)return '';
  if(x.label)return _shortCoursePlace(x.label,'');
  let r=null;try{r=await vworldReverse(x.lat,x.lng);}catch(e){}
  let addr=(r&&(r.parcel||r.road))||'';if(!addr)try{addr=await nominatimReverse(x.lat,x.lng);}catch(e){}
  return _shortCoursePlace('',addr);
}
function _courseLocalityName(address){
  const words=String(address||'').split(/[\s,]+/).map(function(word){return word.replace(/[()]/g,'');});
  return words.filter(function(word){return /^[가-힣0-9·-]+[동리]$/.test(word);}).slice(-1)[0]||'';
}
async function _courseWaypointName(point){
  if(!Array.isArray(point)||point.length!==2)return '';
  let address='';try{const result=await vworldReverse(point[0],point[1]);address=result&&(result.parcel||result.road)||'';}catch(e){}
  let name=_courseLocalityName(address);
  if(!name){try{name=_courseLocalityName(await Promise.race([nominatimReverse(point[0],point[1]),new Promise(function(resolve){setTimeout(function(){resolve('');},5000);})]));}catch(e){}}
  return name;
}
function _courseSegmentName(index,segments){
  const start=index?(segments[index-1].waypointName||'경유'+index):'출발';
  const end=index===segments.length-1?'도착':(segments[index].waypointName||'경유'+(index+1));
  return start+'~'+end;
}
let _courseWaypointPromise=null;
async function _fillCourseWaypointNames(course){
  if(!course||!Array.isArray(course.segments))return;
  await Promise.all(course.segments.slice(0,-1).map(async function(segment,index){
    if(segment.waypointName)return;
    const name=await _courseWaypointName(segment.end);
    if(!name||_lastCourse!==course)return;
    const input=document.querySelector('#cmBody [data-course-waypoint="'+index+'"]');
    if(input&&input.dataset.edited==='1')return;
    segment.waypointName=name;
    if(input)input.value=name;
  }));
  document.querySelectorAll('#cmBody [data-course-waypoint]').forEach(function(input){if(!input.value)input.placeholder='동·리 이름을 입력하세요';});
}
function _cmWaypointName(input){
  const course=_lastCourse,index=Number(input.dataset.courseWaypoint);
  if(!course||!course.segments||!course.segments[index])return;
  input.dataset.edited='1';course.segments[index].waypointName=input.value.trim().slice(0,40);
}
async function _suggestCourseName(){
  const c=_lastCourse;if(!c||!c.start||!c.end)return;
  const names=await Promise.all([_coursePointName(c.start),_coursePointName(c.end)]);if(_cmMode!=='add'||_lastCourse!==c||_cmNameTouched)return;
  const input=document.getElementById('cmName');if(!input||input.value.trim())return;
  const ends=[names[0]||'출발지',names[1]||'도착지'].join(' ~ '),suggested=(c.riverName?c.riverName+' - ':'')+ends;
  input.value=suggested;cmPreview();
}
function openCourseModal(mode, course){
  const canAdd=!!_curUid();
  if(mode==='add' && !canAdd && !isAdmin()) return;
  if((mode==='edit' || mode==='editstatic') && !(_canEditCourse(course, course&&course.id!=null?('k'+course.id):''))) return;
  _cmMode=mode; _cmCourse=course||null;
  let cat='초심자코스', no='', desc='', km=0, npts=0, color='',waterType='',travelMode='';
  if((mode==='edit'||mode==='editstatic')&&course){ const s=_splitCourse(course.name); cat=s.cat; no=s.no; desc=s.desc; km=course.km||0; npts=(course.coords||[]).length; color=validCourseColor(course.color); waterType=course.waterType||''; travelMode=course.travelMode||''; }
  else { if(!_lastCourse) return; km=_lastCourse.km; npts=_lastCourse.coords.length; }
  if(!color) color=subcatColor(cat);
  const segs=((mode==='add'&&_lastCourse&&_lastCourse.segments)?_lastCourse.segments:((course&&course.segments)||[]));
  const segHtml=segs&&segs.length?'<div class="cm-note">'+segs.map(function(s){return pmEsc(s.name||'구간')+' '+Number(s.km||0).toFixed(2)+'km';}).join(' · ')+'</div>':'';
  const waypointHtml=mode==='add'&&segs&&segs.length>1?'<div class="sg-label">경유지명</div><div class="cm-waypoint-list">'+segs.slice(0,-1).map(function(s,i){return '<label class="cm-waypoint-row"><span>경유지 '+(i+1)+'</span><input type="text" data-course-waypoint="'+i+'" maxlength="40" placeholder="동·리 이름을 찾는 중" oninput="_cmWaypointName(this)"></label>';}).join('')+'</div>':'';
  let seg=''; for(let i=0;i<COURSE_CATS.length;i++){ const c=COURSE_CATS[i]; if(c==='번버리Pick'&&!isAdmin())continue; seg+='<button class="seg-b'+(c===cat?' on':'')+'" data-cat="'+c+'" onclick="cmPickCat(this)">'+(c==='엑스페디션'?'마이카누 엑스페디션':c)+'</button>'; }
  const palette=COURSE_PALETTE.map(function(x){const on=x[0]===color;return '<button type="button" class="cm-color'+(on?' on':'')+'" data-color="'+x[0]+'" style="background:'+x[0]+'" title="'+x[1]+'" aria-label="'+x[1]+'" aria-pressed="'+(on?'true':'false')+'" onclick="cmPickColor(this)"></button>';}).join('');
  document.getElementById('cmBody').innerHTML=
    '<h3>'+((mode==='edit'||mode==='editstatic')?'✏️ 코스 수정':'💾 코스 등록')+'</h3>'
    +(km?'<div class="cm-stat"><b>'+km.toFixed(2)+'</b> km · '+npts+'개 점</div>':'')
    +segHtml+waypointHtml
    +'<div class="sg-label">카테고리 (색상 분류)</div><div class="seg">'+seg+'</div>'
    +'<div class="sg-label">코스 색상</div><div class="cm-palette" id="cmPalette">'+palette+'</div>'
    +'<div class="sg-label">수면 환경 · 코스명 앞 아이콘</div>'+_cmCharacterButtons('water',[['','? 미확인'],['flat','≋ 평수'],['flowing','〰 유수'],['rapid','≈ 급류']],waterType)
    +'<div class="sg-label">진행 방식 · 보조 표시</div>'+_cmCharacterButtons('travel',[['','미분류'],['roundtrip','↔ 왕복'],['downriver','↘ 다운리버'],['traverse','↗ 종주·횡단']],travelMode)
    +'<div class="cm-note">수면 환경은 일반적인 분류이며, 실제 유속·위험도는 수위와 날씨에 따라 달라집니다.</div>'
    +'<div id="cmNoRow" style="display:'+(['기타','번버리Pick'].includes(cat)?'none':'block')+'"><div class="sg-label"># 번호</div>'
    +'<input id="cmNo" placeholder="예: 2" maxlength="12" oninput="cmPreview()"></div>'
    +'<div class="sg-label">코스 설명/이름</div>'
    +'<input id="cmName" placeholder="예: 섬진강 - 곡성 두가리 ~ 구례 죽마리" maxlength="80" oninput="_cmNameTouched=true;cmPreview()">'
    +'<div class="cm-note">최종 이름: <b id="cmPrev">—</b></div>'
    +'<button class="sg-submit" id="cmSave">'+((mode==='edit'||mode==='editstatic')?'수정 완료':'코스 등록')+'</button><div id="cmMsg"></div>';
  const noEl=document.getElementById('cmNo'); if(noEl) noEl.value=no;
  _cmNameTouched=false;
  document.getElementById('cmName').value=desc;
  document.getElementById('courseModal').classList.add('open');
  document.getElementById('cmSave').onclick=doSaveCourse;
  document.querySelectorAll('#cmBody [data-course-waypoint]').forEach(function(input){input.value=(segs[Number(input.dataset.courseWaypoint)]||{}).waypointName||'';});
  _courseWaypointPromise=mode==='add'?_fillCourseWaypointNames(_lastCourse):null;
  cmPreview();
  if(mode==='add')_suggestCourseName();
  setTimeout(function(){ const i=document.getElementById('cmName'); if(i) i.focus(); }, 60);
}
function saveCoursePrompt(){ openCourseModal('add'); }
function editCourse(id){ const c=_kvCourses[id]; if(c && _canEditCourse(c, 'k'+id)) openCourseModal('edit', c); }
function editStaticCourse(cid){ const c=_courseByCid[String(cid)]; if(c && isAdmin()) openCourseModal('editstatic', c); }
let _wpEditor=null, _wpPicking=false;
function _wpCoordsKm(coords){let m=0;for(let i=1;i<coords.length;i++)m+=map.distance(coords[i-1],coords[i]);return m/1000;}
function _wpStoredName(segment){
  if(segment.waypointName)return String(segment.waypointName).slice(0,40);
  const tail=String(segment.name||'').split('~').pop().trim();
  return tail&&!/^(?:경유\s*\d+|도착)$/.test(tail)?tail.slice(0,40):'';
}
function _wpLegs(course){
  const coords=course.coords,segments=Array.isArray(course.segments)?course.segments:[];
  if(!segments.length)return [{coords:coords.slice(),km:Number(course.km)||_wpCoordsKm(coords),mode:'water'}];
  const legs=[];let from=0,previous=coords[0],cumulative=0,total=segments.reduce(function(n,s){return n+(Number(s.km)||0);},0);
  segments.forEach(function(s,i){
    cumulative+=Number(s.km)||0;
    const last=i===segments.length-1;
    const end=last?coords[coords.length-1]:(Array.isArray(s.end)&&s.end.length===2?s.end:_coursePointAtFraction(coords,total?cumulative/total:(i+1)/segments.length));
    if(!end)return;
    let to=coords.length-1;
    if(!last){to=from;let best=Infinity;for(let j=from+1;j<coords.length-1;j++){const d=map.distance(coords[j],end);if(d<best){best=d;to=j;}}}
    const part=[previous].concat(coords.slice(from+1,to+1));
    if(map.distance(part[part.length-1],end)>1)part.push(end);
    if(part.length<2)part.push(end);
    legs.push({coords:part,km:Number(s.km)||_wpCoordsKm(part),mode:s.mode==='straight'?'straight':'water',waypointName:last?'':_wpStoredName(s)});
    from=to;previous=end;
  });
  return legs.length?legs:[{coords:coords.slice(),km:Number(course.km)||_wpCoordsKm(coords),mode:'water'}];
}
function _wpRender(message){
  const state=_wpEditor;if(!state)return;
  const legs=state.legs,body=document.getElementById('cmBody');
  const rows=legs.map(function(leg,i){
    return '<div class="wp-row"><div class="wp-row-label"><b>'+(i===0?'출발지':'경유지 '+i)+'</b>'+(i?'<button type="button" class="course-btn ghost" onclick="_wpRemove('+i+')">삭제</button>':'')+'</div>'
      +(i?'<input class="wp-name" type="text" data-wp-index="'+i+'" maxlength="40" placeholder="경유지명" aria-label="경유지 '+i+' 이름" oninput="_wpNameChange(this)">':'')
      +'<div class="wp-leg"><span>구간 '+(i+1)+' · '+Number(leg.km).toFixed(2)+' km</span><button type="button" class="course-btn ghost" onclick="_wpPick('+i+')">이 구간에 경유지 추가</button></div></div>';
  }).join('');
  body.innerHTML='<h3>경유지 편집</h3><div class="cm-note">지도의 위치를 선택해 경유지를 추가하거나, 기존 경유지를 삭제할 수 있습니다.</div>'
    +'<div class="wp-list">'+rows+'<div class="wp-row-label"><b>도착지</b></div></div>'
    +'<div class="cm-stat">전체 '+legs.reduce(function(n,s){return n+Number(s.km);},0).toFixed(2)+' km · 경유지 '+(legs.length-1)+'개</div>'
    +'<div class="wp-actions"><button type="button" class="course-btn ghost" onclick="closeCourseModal()">취소</button><button type="button" class="sg-submit" onclick="_wpSave()">변경 저장</button></div>'
    +'<div id="cmMsg" role="status">'+pmEsc(message||'')+'</div>';
  body.querySelectorAll('.wp-name').forEach(function(input){input.value=legs[Number(input.dataset.wpIndex)-1].waypointName||'';});
}
function _wpNameChange(input){
  const state=_wpEditor,index=Number(input.dataset.wpIndex)-1;
  if(!state||!state.legs[index])return;
  input.dataset.edited='1';state.legs[index].waypointName=input.value.trim().slice(0,40);
}
async function _wpAutoName(state,leg){
  const name=await _courseWaypointName(leg.coords[leg.coords.length-1]);
  if(!name||state!==_wpEditor||leg.waypointName)return;
  const index=state.legs.indexOf(leg);
  if(index<0||index>=state.legs.length-1)return;
  const input=document.querySelector('#cmBody .wp-name[data-wp-index="'+(index+1)+'"]');
  if(input&&input.dataset.edited==='1')return;
  leg.waypointName=name;if(input)input.value=name;
}
function openWaypointEditor(shareId){
  const id=String(shareId),course=id.charAt(0)==='k'?_kvCourses[id.slice(1)]:_courseByCid[id];
  if(!course||!_canEditCourse(course,id)||!Array.isArray(course.coords)||course.coords.length<2)return;
  if(measureMode)cancelMeasure();
  _wpEditor={id:id,course:course,legs:_wpLegs(course),busy:false};
  closePlaceModal();_wpRender();document.getElementById('courseModal').classList.add('open');
}
async function _wpRoute(a,b,mode){
  if(mode==='straight'){const coords=[a,b];return {coords:coords,km:_wpCoordsKm(coords),mode:mode};}
  const result=await waterRoute({lat:a[0],lng:a[1]},{lat:b[0],lng:b[1]});
  if(!result||result.err||!Array.isArray(result.coords)||result.coords.length<2)throw Error('물길을 연결하지 못했습니다. 다른 위치를 선택해 주세요.');
  return {coords:result.coords,km:Number(result.km)||_wpCoordsKm(result.coords),mode:'water'};
}
function _wpEndPick(){
  _wpPicking=false;map.getContainer().style.cursor='';measHint(false);
  const button=document.getElementById('wpPickCancel');if(button)button.remove();
  map.getContainer().removeEventListener('click',_wpMapClickCapture,true);
  document.removeEventListener('keydown',_wpPickKey);
}
function _wpPickKey(e){if(e.key==='Escape'){_wpEndPick();_wpRender();document.getElementById('courseModal').classList.add('open');}}
let _wpPickIndex=-1;
function _wpPick(index){
  if(!_wpEditor||_wpEditor.busy||_wpPicking)return;
  _wpPickIndex=index;_wpPicking=true;document.getElementById('courseModal').classList.remove('open');
  map.getContainer().style.cursor='crosshair';measHint('지도에서 새 경유지를 선택하세요');
  const button=document.createElement('button');button.id='wpPickCancel';button.type='button';button.textContent='경유지 선택 취소';
  button.style.cssText='position:fixed;bottom:calc(24px + env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);z-index:4000;padding:12px 18px;border:1px solid #b9d3ce;border-radius:12px;background:white;color:#173e37;font-weight:700;box-shadow:0 3px 15px #0003';
  button.onclick=function(){_wpEndPick();_wpRender();document.getElementById('courseModal').classList.add('open');};document.body.appendChild(button);
  document.addEventListener('keydown',_wpPickKey);
  map.getContainer().addEventListener('click',_wpMapClickCapture,true);
}
function _wpMapClickCapture(event){
  if(!_wpPicking||event.target.closest('.leaflet-control,#wpPickCancel'))return;
  // 코스 선·마커가 Leaflet 클릭 전파를 멈추더라도 편집 중인 지도 탭을 먼저 받는다.
  event.preventDefault();event.stopImmediatePropagation();
  const rect=map.getContainer().getBoundingClientRect();
  const point=map.containerPointToLatLng([event.clientX-rect.left,event.clientY-rect.top]);
  _wpMapClick({latlng:point});
}
function _wpSplitExisting(leg,clicked){
  const target=map.latLngToContainerPoint(clicked);let nearest=null;
  for(let i=1;i<leg.coords.length;i++){
    const a=map.latLngToContainerPoint(leg.coords[i-1]),b=map.latLngToContainerPoint(leg.coords[i]);
    const dx=b.x-a.x,dy=b.y-a.y,length2=dx*dx+dy*dy;
    if(!length2)continue;
    const t=Math.max(0,Math.min(1,((target.x-a.x)*dx+(target.y-a.y)*dy)/length2));
    const x=a.x+t*dx,y=a.y+t*dy,distance=Math.hypot(target.x-x,target.y-y);
    if(!nearest||distance<nearest.distance)nearest={index:i,x:x,y:y,distance:distance};
  }
  if(!nearest||nearest.distance>30)return null;
  const latlng=map.containerPointToLatLng([nearest.x,nearest.y]),point=[latlng.lat,latlng.lng];
  if(map.distance(point,leg.coords[0])<3||map.distance(point,leg.coords[leg.coords.length-1])<3)return null;
  const left=leg.coords.slice(0,nearest.index).concat([point]),right=[point].concat(leg.coords.slice(nearest.index));
  return [{coords:left,km:_wpCoordsKm(left),mode:leg.mode,waypointName:''},{coords:right,km:_wpCoordsKm(right),mode:leg.mode,waypointName:leg.waypointName||''}];
}
async function _wpMapClick(e){
  if(!_wpPicking||!_wpEditor)return;
  const index=_wpPickIndex,state=_wpEditor,old=state.legs[index],point=[e.latlng.lat,e.latlng.lng];_wpEndPick();
  document.getElementById('courseModal').classList.add('open');
  const onExisting=_wpSplitExisting(old,point);
  if(onExisting){state.legs.splice(index,1,onExisting[0],onExisting[1]);_wpRender();_wpAutoName(state,onExisting[0]);return;}
  state.busy=true;_wpRender('인접 구간의 물길 계산 중…');
  try{
    const parts=await Promise.all([_wpRoute(old.coords[0],point,old.mode),_wpRoute(point,old.coords[old.coords.length-1],old.mode)]);
    if(_wpEditor!==state)return;parts[0].waypointName='';parts[1].waypointName=old.waypointName||'';
    state.legs.splice(index,1,parts[0],parts[1]);state.busy=false;_wpRender();_wpAutoName(state,parts[0]);
  }catch(err){if(_wpEditor===state){state.busy=false;_wpRender(err.message||'경유지를 추가하지 못했습니다.');}}
}
async function _wpRemove(index){
  const state=_wpEditor;if(!state||state.busy||index<1||index>=state.legs.length)return;
  const a=state.legs[index-1],b=state.legs[index],mode=a.mode==='straight'&&b.mode==='straight'?'straight':'water';
  state.busy=true;_wpRender('인접 구간의 물길 계산 중…');
  try{const merged=await _wpRoute(a.coords[0],b.coords[b.coords.length-1],mode);
    if(_wpEditor!==state)return;merged.waypointName=b.waypointName||'';
    state.legs.splice(index-1,2,merged);state.busy=false;_wpRender();
  }catch(err){if(_wpEditor===state){state.busy=false;_wpRender(err.message||'경유지를 삭제하지 못했습니다.');}}
}
async function _wpSave(){
  const state=_wpEditor,u=getUser();if(!state||state.busy||!_canEditCourse(state.course,state.id))return;
  const legs=state.legs,coords=legs.reduce(function(out,leg,i){out.push.apply(out,i?leg.coords.slice(1):leg.coords);return out;},[]);
  if(coords.length>5000||legs.length>40){_wpRender('경로가 너무 깁니다. 구간 수 또는 경로 점을 줄여 주세요.');return;}
  const km=Math.round(legs.reduce(function(n,leg){return n+Number(leg.km);},0)*100)/100;
  const segments=legs.map(function(leg,i){return {name:_courseSegmentName(i,legs),waypointName:i<legs.length-1?(leg.waypointName||''):'',km:Math.round(Number(leg.km)*100)/100,mode:leg.mode,end:leg.coords[leg.coords.length-1]};});
  const body=state.id.charAt(0)==='k'?(isAdmin()?{action:'edit',adminKey:adminKey(),courseId:state.course.id}:{action:'edituser',id:u.uid,tok:u.tok||'',courseId:state.course.id}):{action:'editstatic',adminKey:adminKey(),cid:state.id};
  Object.assign(body,{name:state.course.name,km:km,coords:coords,segments:segments});
  state.busy=true;_wpRender('저장 중…');
  try{const response=await fetch(WORKER_URL.replace(/\/+$/,'')+'/course',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!response.ok)throw Error(response.status===403?'수정 권한을 확인해 주세요.':'저장에 실패했습니다.');
    state.course.coords=coords;state.course.km=km;state.course.segments=segments;
    bumpCourseVersion();await _prepareCoursePreview(state.id,state.course);location.reload();
  }catch(err){if(_wpEditor===state){state.busy=false;_wpRender(err.message||'저장에 실패했습니다.');}}
}
async function doSaveCourse(){
  const u=getUser();
  if(!isAdmin() && (!u||!u.uid)) return;
  const desc=(document.getElementById('cmName').value||'').trim();
  const msg=document.getElementById('cmMsg');
  const cat=_cmCat(), no=_cmNo(), color=_cmColor()||subcatColor(cat),waterType=_cmCharacter('water'),travelMode=_cmCharacter('travel');
  if(['기타','번버리Pick'].includes(cat) && !desc){ msg.style.color='#c0392b'; msg.textContent='코스 이름을 입력하세요'; return; }
  if(!['기타','번버리Pick'].includes(cat) && !no && !desc){ msg.style.color='#c0392b'; msg.textContent='번호 또는 코스 설명을 입력하세요'; return; }
  const name=_joinCourse(cat, no, desc);
  msg.style.color='#888'; msg.textContent='저장 중…';
  const base=WORKER_URL.replace(/\/+$/,'')+'/course';
  try{
    if(_cmMode==='add'&&_lastCourse){
      msg.textContent='경유지명 확인 중…';
      if(_courseWaypointPromise)await _courseWaypointPromise;
      const segments=_lastCourse.segments||[];
      segments.forEach(function(segment,index){
        const input=document.querySelector('#cmBody [data-course-waypoint="'+index+'"]');
        segment.waypointName=index<segments.length-1?String(input?input.value:(segment.waypointName||'')).trim().slice(0,40):'';
        segment.name=_courseSegmentName(index,segments);
      });
      msg.textContent='저장 중…';
    }
    let body;
    if(_cmMode==='editstatic'&&_cmCourse){ body={action:'editstatic',adminKey:adminKey(),cid:String(_cmCourse.id),name:name,km:_cmCourse.km,color:color,waterType:waterType,travelMode:travelMode}; }
    else if(_cmMode==='edit'&&_cmCourse){
      if(isAdmin()) body={action:'edit',adminKey:adminKey(),courseId:_cmCourse.id,name:name,km:_cmCourse.km,color:color,waterType:waterType,travelMode:travelMode};
      else body={action:'edituser',id:u.uid,tok:u.tok||'',courseId:_cmCourse.id,name:name,km:_cmCourse.km,color:color,waterType:waterType,travelMode:travelMode};
    }
    else {
      if(!_lastCourse) return;
      if(isAdmin()) body={action:'add',adminKey:adminKey(),name:name,color:color,waterType:waterType,travelMode:travelMode,coords:_lastCourse.coords,km:_lastCourse.km,segments:_lastCourse.segments||[]};
      else body={action:'adduser',id:u.uid,tok:u.tok||'',nick:u.nick||'',name:name,color:color,waterType:waterType,travelMode:travelMode,coords:_lastCourse.coords,km:_lastCourse.km,segments:_lastCourse.segments||[]};
    }
    const r=await fetch(base,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    let saved={}; try{ saved=await r.json(); }catch(e){}
    if(r.ok){
      const editing=(_cmMode==='edit'||_cmMode==='editstatic');let previewId='',previewCourse=null;
      if(_cmMode==='editstatic'&&_cmCourse){_cmCourse.name=name;_cmCourse.color=color;_cmCourse.waterType=waterType;_cmCourse.travelMode=travelMode;previewId=String(_cmCourse.id);previewCourse=_cmCourse;}
      else if(_cmMode==='edit'&&_cmCourse){_cmCourse.name=name;_cmCourse.color=color;_cmCourse.waterType=waterType;_cmCourse.travelMode=travelMode;previewId='k'+_cmCourse.id;previewCourse=_cmCourse;}
      else {previewCourse=saved.course||{id:Date.now(),name:name,color:color,waterType:waterType,travelMode:travelMode,coords:_lastCourse.coords,km:_lastCourse.km,segments:_lastCourse.segments||[],owner:isAdmin()?'admin':u.uid};previewId='k'+previewCourse.id;}
      msg.textContent='공유 미리보기 생성 중…';await _prepareCoursePreview(previewId,previewCourse);
      gaEvent(editing?'course_edit':'course_add'); bumpCourseVersion(); closeCourseModal(); map.closePopup();
      if(editing){ location.reload(); }
      else { renderKVCourse(previewCourse); _lastCourse=null; }
    } else { msg.style.color='#c0392b'; msg.textContent=(r.status===401?'로그인 필요':(r.status===403?'권한 확인 필요':(r.status===404?'코스를 찾을 수 없음':'저장 실패'))); }
  }catch(e){ msg.style.color='#c0392b'; msg.textContent='오류'; }
}
// Overpass 미러 + 재시도 (서버 혼잡 대응)
function overpassOne(url,q,ms){
  return new Promise(function(resolve){
    const ctrl=new AbortController(); const tid=setTimeout(function(){ctrl.abort();}, ms);
    fetch(url,{method:'POST',signal:ctrl.signal,headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'data='+encodeURIComponent(q)})
      .then(function(r){ clearTimeout(tid); if(!r.ok) return null; return r.text(); })
      .then(function(t){ if(t==null){ resolve(null); return; } try{ resolve(JSON.parse(t)); }catch(e){ resolve(null); } })
      .catch(function(){ clearTimeout(tid); resolve(null); });
  });
}
const _opCache={};   // 세션 캐시(같은 영역 재측정 즉시)
const _opPending={}; // 동일 영역 동시 계산 시 Overpass 요청 공유
const _opAreaCache=[];   // 더 큰 기존 bbox가 새 요청 bbox를 포함하면 재사용
let _routeRiverPromise=null;
let _owolWaterwaysPromise=null;
let _soyangWaterwaysPromise=null;
let _chungjuWaterwaysPromise=null;
function owolWaterways(){
  if(!_owolWaterwaysPromise)_owolWaterwaysPromise=fetch('owol_waterways_v2.json?v='+DATAVER.owol).then(function(r){if(!r.ok)throw 0;return r.json();}).catch(function(){return null;});
  return _owolWaterwaysPromise;
}
function soyangWaterways(){
  if(!_soyangWaterwaysPromise)_soyangWaterwaysPromise=Promise.all([
    fetch('soyang_water.geojson?v='+DATAVER.soyang).then(function(r){if(!r.ok)throw 0;return r.json();}),
    _routeRiverPromise||fetch('rivers.geojson?v='+DATAVER.rivers).then(function(r){if(!r.ok)throw 0;return r.json();})
  ]).then(function(data){
    const feature=data[0].features&&data[0].features[0],geometry=feature&&feature.geometry;
    const river=(data[1].features||[]).find(function(f){return f.properties&&f.properties.name==='소양강'&&f.geometry&&f.geometry.type==='LineString';});
    if(!geometry||geometry.type!=='Polygon'||!river)return null;
    const members=geometry.coordinates.map(function(ring,i){return {role:i?'inner':'outer',geometry:ring.map(function(p){return {lat:p[1],lon:p[0]};})};});
    return {elements:[
      {type:'relation',id:48582,tags:{natural:'water'},members:members},
      {type:'way',id:-48582,tags:{waterway:'river',name:'소양강'},geometry:river.geometry.coordinates.map(function(p){return {lat:p[1],lon:p[0]};})}
    ]};
  }).catch(function(){return null;});
  return _soyangWaterwaysPromise;
}
function chungjuWaterways(){
  if(!_chungjuWaterwaysPromise)_chungjuWaterwaysPromise=fetch('chungju_water.geojson?v='+DATAVER.chungju).then(function(r){if(!r.ok)throw 0;return r.json();}).then(function(data){
    const feature=data.features&&data.features[0],geometry=feature&&feature.geometry;
    const river=(data.features||[]).find(function(f){return f.properties&&f.properties.osm_way===810284748&&f.geometry&&f.geometry.type==='LineString';});
    if(!geometry||geometry.type!=='Polygon'||!river)return null;
    const members=geometry.coordinates.map(function(ring,i){return {role:i?'inner':'outer',geometry:ring.map(function(p){return {lat:p[1],lon:p[0]};})};});
    const extra=(data.features||[]).filter(function(f){return f.properties&&[366899635,366899733].includes(f.properties.osm_way)&&f.geometry&&f.geometry.type==='Polygon';}).map(function(f){
      return {type:'way',id:f.properties.osm_way,tags:{natural:'water',water:'river'},geometry:f.geometry.coordinates[0].map(function(p){return {lat:p[1],lon:p[0]};})};
    });
    return {elements:[
      {type:'relation',id:1226664,tags:{natural:'water'},members:members},
      {type:'way',id:810284748,tags:{waterway:'river',name:'남한강'},geometry:river.geometry.coordinates.map(function(p){return {lat:p[1],lon:p[0]};})}
    ].concat(extra)};
  }).catch(function(){return null;});
  return _chungjuWaterwaysPromise;
}
let _waterTileManifestPromise=null;
const _waterTilePromises={};
const _waterTileOrder=[];
async function waterTileData(p1,p2){
  if(!_waterTileManifestPromise)_waterTileManifestPromise=fetch('water_tiles/manifest.json',{cache:'no-cache'}).then(function(r){if(!r.ok)throw 0;return r.json();}).catch(function(){return null;});
  const manifest=await _waterTileManifestPromise;
  if(!manifest||manifest.schema!==1||manifest.step!==0.25||!manifest.version)return null;
  const selected=new Set(),step=manifest.step;
  function add(la,ln){const y=Math.floor(la/step),x=Math.floor(ln/step);for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){const id=(y+dy)+'_'+(x+dx);if(manifest.tiles[id])selected.add(id);}}
  const span=Math.max(Math.abs(p1.lat-p2.lat),Math.abs(p1.lng-p2.lng)),samples=Math.max(1,Math.ceil(span/(step/2)));
  for(let i=0;i<=samples;i++){const t=i/samples;add(p1.lat+(p2.lat-p1.lat)*t,p1.lng+(p2.lng-p1.lng)*t);}
  const y0=Math.floor(Math.min(p1.lat,p2.lat)/step)-1,y1=Math.floor(Math.max(p1.lat,p2.lat)/step)+1;
  const x0=Math.floor(Math.min(p1.lng,p2.lng)/step)-1,x1=Math.floor(Math.max(p1.lng,p2.lng)/step)+1;
  if((y1-y0+1)*(x1-x0+1)<=48)for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){
    const id=y+'_'+x;if(manifest.tiles[id])selected.add(id);
  }
  if(!selected.size||selected.size>64)return null;
  const chunks=await Promise.all(Array.from(selected,function(id){
    if(!_waterTilePromises[id]){
      _waterTilePromises[id]=fetch('water_tiles/'+id+'.json?v='+manifest.version).then(function(r){if(!r.ok)throw 0;return r.json();}).catch(function(){
        delete _waterTilePromises[id];const at=_waterTileOrder.indexOf(id);if(at>=0)_waterTileOrder.splice(at,1);return null;
      });
      _waterTileOrder.push(id);
      if(_waterTileOrder.length>32)delete _waterTilePromises[_waterTileOrder.shift()];
    }
    return _waterTilePromises[id];
  }));
  if(chunks.some(function(x){return !x;}))return null;
  const seenWays=new Set(),seenPolygons=new Set(),elements=[],polygons=[];
  for(const chunk of chunks){
    for(const way of (chunk.elements||[])){if(seenWays.has(way.id))continue;seenWays.add(way.id);elements.push({type:'way',id:way.id,tags:way.tags,geometry:way.geometry.map(function(p){return {lat:p[0],lon:p[1]};})});}
    for(const poly of (chunk.polygons||[])){if(seenPolygons.has(poly.id))continue;seenPolygons.add(poly.id);polygons.push(poly);}
  }
  return elements.length?{elements:elements,polygons:polygons}:null;
}
function staticWaterRoute(p1,p2){
  if(!_routeRiverPromise)_routeRiverPromise=fetch('rivers.geojson?v='+DATAVER.rivers).then(function(r){if(!r.ok)throw 0;return r.json();}).catch(function(){return {features:[]};});
  return _routeRiverPromise.then(function(fc){
    const toR=Math.PI/180;
    function hav(a,b){const R=6371000,dla=(b[0]-a[0])*toR,dlo=(b[1]-a[1])*toR,la1=a[0]*toR,la2=b[0]*toR,h=Math.sin(dla/2)**2+Math.cos(la1)*Math.cos(la2)*Math.sin(dlo/2)**2;return 2*R*Math.asin(Math.sqrt(h));}
    function project(pt,line){let best=null,bd=1e18;const c=Math.cos(pt[0]*toR);for(let i=1;i<line.length;i++){const a=line[i-1],b=line[i],ax=(a[1]-pt[1])*111320*c,ay=(a[0]-pt[0])*110540,bx=(b[1]-pt[1])*111320*c,by=(b[0]-pt[0])*110540,dx=bx-ax,dy=by-ay,t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),x=ax+t*dx,y=ay+t*dy,d=Math.sqrt(x*x+y*y);if(d<bd){bd=d;best={seg:i-1,t:t,p:[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t],dist:d};}}return best;}
    let chosen=null;
    for(const f of (fc.features||[])){
      if(!f.geometry||f.geometry.type!=='LineString')continue;
      const line=f.geometry.coordinates.map(function(c){return [c[1],c[0]];});if(line.length<2)continue;
      const a=project([p1.lat,p1.lng],line),b=project([p2.lat,p2.lng],line);if(!a||!b||a.dist>1500||b.dist>1500)continue;
      const score=a.dist+b.dist;if(!chosen||score<chosen.score)chosen={line:line,a:a,b:b,score:score,name:String((f.properties||{}).name||'')};
    }
    if(!chosen)return null;
    const x=chosen.a,y=chosen.b,line=chosen.line;let core;
    if(x.seg<=y.seg)core=[x.p].concat(line.slice(x.seg+1,y.seg+1),[y.p]);
    else core=[x.p].concat(line.slice(y.seg+1,x.seg+1).reverse(),[y.p]);
    const coords=[[p1.lat,p1.lng]].concat(core,[[p2.lat,p2.lng]]);let m=0;for(let i=1;i<coords.length;i++)m+=hav(coords[i-1],coords[i]);
    const direct=hav(coords[0],coords[coords.length-1]);if(direct>=10000&&m>direct*3)return null;
    return {coords:coords,km:m/1000,access:[],snap:[x.dist,y.dist],source:'static-river',riverName:chosen.name,_core:core};
  });
}
function overpassFetch(q){
  if(_opCache[q]) return Promise.resolve(_opCache[q]);
  if(_opPending[q]) return _opPending[q];
  _opPending[q]=(async function(){
  try{
  // 미러 동시 요청 → 데이터가 있는(elements>0) 응답을 우선 채택(빈 응답이 이기지 않게)
  const mirrors=['https://overpass.kumi.systems/api/interpreter','https://overpass-api.de/api/interpreter','https://overpass.private.coffee/api/interpreter','https://overpass.osm.ch/api/interpreter'];
  let fallback=null;
  for(let round=0; round<3; round++){
    const got=await new Promise(function(resolve){
      let pending=mirrors.length, settled=false;
      mirrors.forEach(function(m){ overpassOne(m,q,11000).then(function(j){
        if(settled) return;
        if(j && j.elements && j.elements.length>0){ settled=true; resolve(j); }   // 실제 물길 데이터
        else { if(j) fallback=j; if(--pending===0) resolve(null); }
      }); });
    });
    if(got){ _opCache[q]=got; return got; }
    await new Promise(function(res){ setTimeout(res,400); });
  }
  if(fallback){ _opCache[q]=fallback; return fallback; }   // 정말 물길이 없는 영역일 때만(→직선)
  return null;
  }finally{ delete _opPending[q]; }
  })();
  return _opPending[q];
}
async function waterRoute(p1,p2){
  const staticRoutePromise=staticWaterRoute(p1,p2);
  const pad=Math.max(0.035, Math.abs(p1.lat-p2.lat)*0.35, Math.abs(p1.lng-p2.lng)*0.35);  // 강 굽이 포함되게 충분히
  const r3=function(x){return Math.round(x*1000)/1000;};   // bbox 100m 라운딩(캐시 적중↑)
  const s=r3(Math.min(p1.lat,p2.lat)-pad), w=r3(Math.min(p1.lng,p2.lng)-pad), n=r3(Math.max(p1.lat,p2.lat)+pad), e=r3(Math.max(p1.lng,p2.lng)+pad);
  const cached=_opAreaCache.find(function(x){return x.s<=s&&x.w<=w&&x.n>=n&&x.e>=e;});
  const q='[out:json][timeout:25];way["waterway"~"river|stream|canal"]('+s+','+w+','+n+','+e+')->.ww;( .ww;way["natural"="water"]('+s+','+w+','+n+','+e+');relation["natural"="water"]('+s+','+w+','+n+','+e+');way["waterway"~"weir|dam|lock_gate"]('+s+','+w+','+n+','+e+');way["man_made"="dam"]('+s+','+w+','+n+','+e+'););out geom;';
  // 오월교 아래 수로는 검증된 OSM 중심선을 로컬에 보관한다. 외부 Overpass가 비거나 느려도 수로를 잃지 않는다.
  const inOwolChannel=function(p){return p.lat>=37.974&&p.lat<=37.985&&p.lng>=127.635&&p.lng<=127.652;};
  const inOwolReach=function(p){return p.lat>=37.965&&p.lat<=37.998&&p.lng>=127.63&&p.lng<=127.685;};
  const localOwol=(inOwolChannel(p1)&&inOwolReach(p2))||(inOwolChannel(p2)&&inOwolReach(p1));
  // 소양호의 실제 물가 경계를 로컬에 보관해 Overpass 장애 시에도 반도와 만입부를 검증한다.
  const inSoyangReach=function(p){return p.lat>=37.88&&p.lat<=38.11&&p.lng>=127.79&&p.lng<=128.21;};
  const soyangCandidate=!localOwol&&inSoyangReach(p1)&&inSoyangReach(p2);
  const inChungjuReach=function(p){return p.lat>=36.90&&p.lat<=37.09&&p.lng>=127.97&&p.lng<=128.38;};
  const chungjuCandidate=!localOwol&&!soyangCandidate&&inChungjuReach(p1)&&inChungjuReach(p2);
  const localPromise=localOwol?owolWaterways():soyangCandidate?soyangWaterways():chungjuCandidate?chungjuWaterways():Promise.resolve(null);
  const tileWays=await waterTileData(p1,p2);
  const [baseStaticRoute,candidateWays,remoteWays]=await Promise.all([
    staticRoutePromise,localPromise,
    tileWays||localOwol||soyangCandidate||chungjuCandidate?Promise.resolve(null):(cached?Promise.resolve(cached.j):overpassFetch(q))
  ]);
  // 전국용 간략화 중심선은 충주호 반도를 가로지를 수 있어 이 구간의 항로로 재사용하지 않는다.
  const staticRoute=chungjuCandidate?null:baseStaticRoute;
  const localSoyang=soyangCandidate&&staticRoute&&staticRoute.riverName==='소양강';
  const localChungju=chungjuCandidate&&baseStaticRoute&&baseStaticRoute.riverName==='남한강';
  const localWays=(localOwol||localSoyang||localChungju)?candidateWays:null;
  const j=localWays&&localWays.elements&&localWays.elements.length?localWays:(tileWays||((localOwol||soyangCandidate||chungjuCandidate)?await overpassFetch(q):remoteWays));
  if(!j) return {err:'overpass'};
  // 구간별 설명 문구를 출처 영역에 늘리지 않고 OSM 공통 출처 한 번만 표시한다.
  if((localWays||tileWays)&&!window._localWaterAttributionShown){map.attributionControl.addAttribution(OSM_ATTR);window._localWaterAttributionShown=true;}
  if(!tileWays&&!localWays&&!cached&&!_opAreaCache.some(function(x){return x.s===s&&x.w===w&&x.n===n&&x.e===e;})){
    _opAreaCache.push({s:s,w:w,n:n,e:e,j:j});if(_opAreaCache.length>8)_opAreaCache.shift();
  }
  const nodes={}, adj={}, nodeNames={}, graphEdges=[], edgeWayIds=[], wayEnds=[], toR=Math.PI/180;
  function key(la,ln){ const k=la.toFixed(4)+','+ln.toFixed(4); if(!(k in nodes)) nodes[k]=[la,ln]; return k; }  // 11m 병합(합류부 연결)
  function hav(a,b){ const R=6371000, dla=(b[0]-a[0])*toR, dlo=(b[1]-a[1])*toR, la1=a[0]*toR, la2=b[0]*toR;
    const h=Math.sin(dla/2)*Math.sin(dla/2)+Math.cos(la1)*Math.cos(la2)*Math.sin(dlo/2)*Math.sin(dlo/2); return 2*R*Math.asin(Math.sqrt(h)); }
  // 춘천호 오월1교 일대의 넓은 수면 폴리곤이 둑을 물로 오인하므로 임의 직선 단축만 막는다.
  // OSM waterway 중심선은 오월교 아래 실제 수로를 따르므로 그래프 간선에는 이 경계를 적용하지 않는다.
  const navigationBarriers=[[[37.9905,127.6428],[37.9765,127.6575]]];
  function _orient(a,b,c){return (b[1]-a[1])*(c[0]-a[0])-(b[0]-a[0])*(c[1]-a[1]);}
  function _segCross(a,b,c,d){const ab1=_orient(a,b,c),ab2=_orient(a,b,d),cd1=_orient(c,d,a),cd2=_orient(c,d,b);return ((ab1<=0&&ab2>=0)||(ab1>=0&&ab2<=0))&&((cd1<=0&&cd2>=0)||(cd1>=0&&cd2<=0));}
  function crossesNavigationBarrier(a,b){return navigationBarriers.some(function(line){for(let i=1;i<line.length;i++)if(_segCross(a,b,line[i-1],line[i]))return true;return false;});}
  const waterOuter=[],waterInner=[],passLines=[];
  function addWater(list,pts){let s=90,w=180,n=-90,e=-180;pts.forEach(function(p){s=Math.min(s,p[0]);w=Math.min(w,p[1]);n=Math.max(n,p[0]);e=Math.max(e,p[1]);});list.push({p:pts,b:[s,w,n,e]});}
  function addPass(pts){addWater(passLines,pts);}
  function samePt(a,b){return a&&b&&Math.abs(a[0]-b[0])<1e-6&&Math.abs(a[1]-b[1])<1e-6;}
  function addClosed(list,pts){if(pts.length>3&&samePt(pts[0],pts[pts.length-1]))addWater(list,pts);}
  function addRelationRings(el,role,list){
    const pieces=(el.members||[]).filter(function(m){return (m.role||'outer')===role&&m.geometry&&m.geometry.length>1;}).map(function(m){return m.geometry.map(function(p){return [p.lat,p.lon];});});
    while(pieces.length){let ring=pieces.pop(),joined=true;while(joined&&!samePt(ring[0],ring[ring.length-1])){joined=false;for(let i=pieces.length-1;i>=0;i--){let p=pieces[i];if(samePt(ring[ring.length-1],p[0]))ring=ring.concat(p.slice(1));else if(samePt(ring[ring.length-1],p[p.length-1]))ring=ring.concat(p.slice(0,-1).reverse());else if(samePt(ring[0],p[p.length-1]))ring=p.slice(0,-1).concat(ring);else if(samePt(ring[0],p[0]))ring=p.slice(1).reverse().concat(ring);else continue;pieces.splice(i,1);joined=true;break;}}addClosed(list,ring);}
  }
  for(const poly of (j.polygons||[])){addClosed(waterOuter,poly.outer);for(const ring of (poly.inner||[]))addClosed(waterInner,ring);}
  for(const el of (j.elements||[])){
    if(el.type==='way'&&el.tags&&el.tags.natural==='water'&&el.geometry&&el.geometry.length>2) addClosed(waterOuter,el.geometry.map(function(p){return [p.lat,p.lon];}));
    if(el.type==='relation'&&el.tags&&el.tags.natural==='water'){addRelationRings(el,'outer',waterOuter);addRelationRings(el,'inner',waterInner);}
    if(el.type==='way'&&el.tags&&el.geometry&&(el.tags.bridge||/^(weir|dam|lock_gate)$/.test(el.tags.waterway||'')||el.tags.man_made==='dam')) addPass(el.geometry.map(function(p){return [p.lat,p.lon];}));
    if(el.type!=='way'||!el.tags||!/^(river|stream|canal)$/.test(el.tags.waterway||'')||!el.geometry) continue; let prev=null,first=null;const wayName=String(el.tags.name||'');
    for(const p of el.geometry){ const k=key(p.lat,p.lon);if(first===null)first=k; if(wayName)(nodeNames[k]||(nodeNames[k]={}))[wayName]=((nodeNames[k]||{})[wayName]||0)+1;if(prev&&prev!==k){ const d=hav(nodes[prev],nodes[k]);
      (adj[prev]=adj[prev]||[]).push([k,d]); (adj[k]=adj[k]||[]).push([prev,d]); graphEdges.push([prev,k]);edgeWayIds.push(el.id); } prev=k; }
    if(first&&prev){wayEnds.push({key:first,id:el.id},{key:prev,id:el.id});} }
  function inPoly(pt,poly){let inside=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if(((a[0]>pt[0])!==(b[0]>pt[0]))&&(pt[1]<(b[1]-a[1])*(pt[0]-a[0])/((b[0]-a[0])||1e-12)+a[1]))inside=!inside;}return inside;}
  function inWater(pt){let ok=false;for(const x of waterOuter){const b=x.b;if(pt[0]>=b[0]&&pt[0]<=b[2]&&pt[1]>=b[1]&&pt[1]<=b[3]&&inPoly(pt,x.p)){ok=true;break;}}if(!ok)return false;for(const x of waterInner){const b=x.b;if(pt[0]>=b[0]&&pt[0]<=b[2]&&pt[1]>=b[1]&&pt[1]<=b[3]&&inPoly(pt,x.p))return false;}return true;}
  // 육지 선택 지점에서 가장 가까운 실제 수면 경계를 찾아 물길과 직선으로 연결한다.
  function nearestShore(pt){
    const origin=[pt.lat,pt.lng];if(!waterOuter.length||inWater(origin))return null;
    const c=Math.cos(origin[0]*toR),latScale=110540,lngScale=111320*c;
    let best=null,bestDist=5000;
    for(const ring of waterOuter.concat(waterInner)){
      const bb=ring.b;
      if(origin[0]<bb[0]-bestDist/latScale||origin[0]>bb[2]+bestDist/latScale||
         origin[1]<bb[1]-bestDist/lngScale||origin[1]>bb[3]+bestDist/lngScale)continue;
      const poly=ring.p;
      for(let i=1;i<poly.length;i++){
        const a=poly[i-1],b=poly[i],ax=(a[1]-origin[1])*lngScale,ay=(a[0]-origin[0])*latScale,bx=(b[1]-origin[1])*lngScale,by=(b[0]-origin[0])*latScale,dx=bx-ax,dy=by-ay;
        const t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),x=ax+t*dx,y=ay+t*dy,d=Math.hypot(x,y);
        if(d>=bestDist)continue;
        // 경계 위 좌표는 다각형 판정이 불안정하므로 육지에서 물 쪽으로 몇 m 더 들어간다.
        const nx=d>0.01?x/d:-(dy/Math.hypot(dx,dy)),ny=d>0.01?y/d:dx/Math.hypot(dx,dy);
        if(!isFinite(nx)||!isFinite(ny))continue;
        for(const inset of [3,8,20,35]){
          const wet=[origin[0]+(y+ny*inset)/latScale,origin[1]+(x+nx*inset)/lngScale];
          if(inWater(wet)){best=wet;bestDist=d;break;}
        }
      }
    }
    return best;
  }
  function edgeDist(pt,x){const b=x.b,pad=.0022;if(pt[0]<b[0]-pad||pt[0]>b[2]+pad||pt[1]<b[1]-pad||pt[1]>b[3]+pad)return 1e18;const poly=x.p;let best=1e18,latR=pt[0]*toR,c=Math.cos(latR);for(let i=1;i<poly.length;i++){const a=poly[i-1],b2=poly[i],ax=(a[1]-pt[1])*111320*c,ay=(a[0]-pt[0])*110540,bx=(b2[1]-pt[1])*111320*c,by=(b2[0]-pt[0])*110540,dx=bx-ax,dy=by-ay,t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),px=ax+t*dx,py=ay+t*dy;best=Math.min(best,Math.sqrt(px*px+py*py));}return best;}
  function lineDist(pt,item){const bb=item.b,pad=.0012;if(pt[0]<bb[0]-pad||pt[0]>bb[2]+pad||pt[1]<bb[1]-pad||pt[1]>bb[3]+pad)return 1e18;const line=item.p;let best=1e18,latR=pt[0]*toR,c=Math.cos(latR);for(let i=1;i<line.length;i++){const a=line[i-1],b=line[i],ax=(a[1]-pt[1])*111320*c,ay=(a[0]-pt[0])*110540,bx=(b[1]-pt[1])*111320*c,by=(b[0]-pt[0])*110540,dx=bx-ax,dy=by-ay,t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),x=ax+t*dx,y=ay+t*dy;best=Math.min(best,Math.sqrt(x*x+y*y));}return best;}
  function passableStructure(pt){for(const line of passLines){if(lineDist(pt,line)<=90)return true;}return false;}
  const wetMemo={};
  function plausibleWater(pt){const mk=pt[0].toFixed(4)+','+pt[1].toFixed(4);if(mk in wetMemo)return wetMemo[mk];if(inWater(pt)||passableStructure(pt))return wetMemo[mk]=true;let d=1e18;for(const x of waterOuter)d=Math.min(d,edgeDist(pt,x));for(const x of waterInner)d=Math.min(d,edgeDist(pt,x));return wetMemo[mk]=d<=35;}
  function waterChord(a,b){const d=hav(a,b);if(d>450||crossesNavigationBarrier(a,b))return false;const steps=Math.max(2,Math.ceil(d/60));let plausible=0,dryRun=0,maxDry=0;for(let i=0;i<=steps;i++){const t=i/steps,p=[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];if(plausibleWater(p)){plausible++;dryRun=0;}else{dryRun++;maxDry=Math.max(maxDry,dryRun);}}return plausible/(steps+1)>=.9&&maxDry*60<=120;}
  function shortcutWaterPath(raw){if(raw.length<3||!waterOuter.length)return raw;const out=[raw[0]];let i=0;while(i<raw.length-1){let good=i+1,bad=raw.length,step=2;while(i+step<raw.length){if(waterLineClear(raw[i],raw[i+step])){good=i+step;step*=2;}else{bad=i+step;break;}}if(bad===raw.length&&good<raw.length-1&&waterLineClear(raw[i],raw[raw.length-1]))good=raw.length-1;else{let lo=good+1,hi=Math.min(bad-1,raw.length-1);while(lo<=hi){const mid=(lo+hi)>>1;if(waterLineClear(raw[i],raw[mid])){good=mid;lo=mid+1;}else hi=mid-1;}}out.push(raw[good]);i=good;}return out;}
  function waterLineClear(a,b){
    if(crossesNavigationBarrier(a,b))return false;
    const d=hav(a,b),steps=Math.max(2,Math.ceil(d/8));let dry=0;
    for(let i=0;i<=steps;i++){const t=i/steps;if(!inWater([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]))dry++;}
    return dry===0;
  }
  // 원본 OSM 물길 선분과 수면 경계의 수십 m 어긋남만 허용한다. 임의 지름길에는 적용하지 않는다.
  function mappedCenterlinePassable(a,b){
    const d=hav(a,b);if(d>150||crossesNavigationBarrier(a,b))return false;
    const steps=Math.max(2,Math.ceil(d/10));let dryRun=0;
    for(let i=0;i<=steps;i++){
      const t=i/steps,p=[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
      if(plausibleWater(p))dryRun=0;
      else if(++dryRun*10>35)return false;
    }
    return true;
  }
  function waterSurfacePath(a,b){
    if(!inWater(a)||!inWater(b))return null;
    const direct=hav(a,b);if(direct>2200)return null;
    const margin=Math.min(.025,Math.max(.008,direct/110000*1.8));
    let dlat=.0004,dlng=.0005;
    const south=Math.min(a[0],b[0])-margin,west=Math.min(a[1],b[1])-margin,north=Math.max(a[0],b[0])+margin,east=Math.max(a[1],b[1])+margin;
    let rows=Math.ceil((north-south)/dlat)+1,cols=Math.ceil((east-west)/dlng)+1;
    while(rows*cols>28000){dlat*=1.2;dlng*=1.2;rows=Math.ceil((north-south)/dlat)+1;cols=Math.ceil((east-west)/dlng)+1;}
    const state=new Int8Array(rows*cols),scores=new Float64Array(rows*cols),prev=new Int32Array(rows*cols);scores.fill(Infinity);prev.fill(-1);
    function point(i){const r=Math.floor(i/cols),c=i%cols;return [south+r*dlat,west+c*dlng];}
    function wet(i){if(state[i])return state[i]===2;state[i]=inWater(point(i))?2:1;return state[i]===2;}
    function nearestVisible(pt){
      const rr=Math.round((pt[0]-south)/dlat),cc=Math.round((pt[1]-west)/dlng);let best=-1,bd=1e18;
      for(let radius=0;radius<12;radius++){
        for(let r=Math.max(0,rr-radius);r<=Math.min(rows-1,rr+radius);r++)for(let c=Math.max(0,cc-radius);c<=Math.min(cols-1,cc+radius);c++){
          if(Math.max(Math.abs(r-rr),Math.abs(c-cc))!==radius)continue;
          const i=r*cols+c,p=point(i),d=hav(pt,p);if(wet(i)&&d<bd&&waterLineClear(pt,p)){best=i;bd=d;}
        }
        if(best>=0)return best;
      }
      return -1;
    }
    const start=nearestVisible(a),goal=nearestVisible(b);if(start<0||goal<0)return null;
    const heap=new MinHeap(),dirs=[[-1,-1],[-1,0],[-1,1],[0,-1],[0,1],[1,-1],[1,0],[1,1]];scores[start]=0;heap.push(hav(point(start),point(goal)),start);
    while(heap.size()){
      const top=heap.pop(),estimate=top[0],u=top[1],up=point(u);if(u===goal)break;
      if(estimate>scores[u]+hav(up,point(goal))+1)continue;
      const ur=Math.floor(u/cols),uc=u%cols;
      for(const dc of dirs){const r=ur+dc[0],c=uc+dc[1];if(r<0||r>=rows||c<0||c>=cols)continue;const v=r*cols+c;if(!wet(v))continue;
        if(dc[0]&&dc[1]&&(!wet(ur*cols+c)||!wet(r*cols+uc)))continue;
        if(!waterLineClear(up,point(v)))continue;
        const nd=scores[u]+hav(up,point(v));if(nd<scores[v]){scores[v]=nd;prev[v]=u;heap.push(nd+hav(point(v),point(goal)),v);}}
    }
    const ids=[];for(let u=goal;u>=0;u=prev[u]){ids.push(u);if(u===start)break;if(prev[u]<0)return null;}ids.reverse();
    const raw=[a].concat(ids.map(point),[b]),out=[raw[0]];let i=0;
    while(i<raw.length-1){let j=raw.length-1;while(j>i+1&&!waterLineClear(raw[i],raw[j]))j--;out.push(raw[j]);i=j;}
    return out;
  }
  const landStart=waterOuter.length&&!inWater([p1.lat,p1.lng]);
  const shoreStart=landStart?nearestShore(p1):null;
  // 수면 폴리곤이 빠진 구간에서는 먼 물가보다 가까운 하천 중심선에 붙인다.
  // 출발점도 도착점과 같은 기준으로 처리해야 엉뚱한 만입부를 거치지 않는다.
  const startShoreDist=shoreStart?hav([p1.lat,p1.lng],shoreStart):1e18;
  let graphStart=null;
  if(landStart)for(const edge of graphEdges){
    const candidate=edgeProjection([p1.lat,p1.lng],edge);
    if(candidate.dist<=5000&&candidate.dist+25<startShoreDist&&(!graphStart||candidate.dist<graphStart.dist))graphStart=candidate;
  }
  const routeStart=graphStart?{lat:graphStart.p[0],lng:graphStart.p[1]}:shoreStart?{lat:shoreStart[0],lng:shoreStart[1]}:p1;
  const landEnd=waterOuter.length&&!inWater([p2.lat,p2.lng]);
  const shoreEnd=landEnd?nearestShore(p2):null;
  // 영상 촬영시점·수위 차이로 OSM 물가가 짧게 잡힐 수 있다. 연결된 하천선이 더 가까우면 그쪽까지 간다.
  const shoreDist=shoreEnd?hav([p2.lat,p2.lng],shoreEnd):1e18;
  let graphEnd=null;
  if(landEnd)for(const edge of graphEdges){
    const candidate=edgeProjection([p2.lat,p2.lng],edge);
    if(candidate.dist<=5000&&candidate.dist+25<shoreDist&&(!graphEnd||candidate.dist<graphEnd.dist))graphEnd=candidate;
  }
  const routeEnd=graphEnd?{lat:graphEnd.p[0],lng:graphEnd.p[1]}:shoreEnd?{lat:shoreEnd[0],lng:shoreEnd[1]}:p2;
  // 물길은 수면에서 끝내되, 사용자가 찍은 육지 지점도 직선 연결해 코스에 보존한다.
  function connectSelectedPoints(route){
    if(!route||route.err||!route.coords||!route.coords.length)return route;
    const waterCoords=route.coords.slice(),coords=waterCoords.slice(),access=route.access||[];
    const start=[p1.lat,p1.lng],end=[p2.lat,p2.lng];
    if(hav(start,coords[0])>.05){
      if(!access.some(function(a){return hav(a[0],start)<3;}))access.unshift([start,coords[0]]);
      coords.unshift(start);
    }
    if(hav(coords[coords.length-1],end)>.05&&(landEnd||access.some(function(a){return hav(a[1],end)<3;}))){
      if(!access.some(function(a){return hav(a[1],end)<3;}))access.push([coords[coords.length-1],end]);
      coords.push(end);
    }
    let meters=0;for(let i=1;i<coords.length;i++)meters+=hav(coords[i-1],coords[i]);
    route.coords=coords;route.waterCoords=waterCoords;route.access=access;route.km=meters/1000;
    return route;
  }
  let repairedStatic=null;
  if(staticRoute&&staticRoute._core&&staticRoute._core.length>1&&waterOuter.length&&staticRoute._core.every(function(p,i,a){return !i||waterLineClear(a[i-1],p);})){
    const core=staticRoute._core.slice(),start=[p1.lat,p1.lng],end=[routeEnd.lat,routeEnd.lng];
    function verifiedLeg(a,b){if(hav(a,b)<3)return [a,b];if(waterLineClear(a,b))return [a,b];return waterSurfacePath(a,b);}
    let first=verifiedLeg(start,core[0]),last=verifiedLeg(core[core.length-1],end);
    let coords=core,access=[];
    if(first)coords=first.slice(0,-1).concat(coords);else access.push([start,core[0]]);
    if(last)coords=coords.concat(last.slice(1));else if(!landEnd)access.push([core[core.length-1],end]);
    let meters=0;for(let i=1;i<coords.length;i++)meters+=hav(coords[i-1],coords[i]);
    repairedStatic={coords:coords,km:meters/1000,access:access,snap:staticRoute.snap,source:'static-river-water',riverName:staticRoute.riverName};
    if(!access.length&&(!landEnd||last))return connectSelectedPoints(repairedStatic);
  }
  function nearest(pt){ let best=null,bd=1e18; for(const k in nodes){ const d=hav(nodes[k],[pt.lat,pt.lng]); if(d<bd){bd=d;best=k;} } return {key:best,dist:bd,wet:false}; }
  function edgeProjection(origin,edge){
    const a=nodes[edge[0]],b=nodes[edge[1]],c=Math.cos(origin[0]*toR),ax=(a[1]-origin[1])*111320*c,ay=(a[0]-origin[0])*110540,bx=(b[1]-origin[1])*111320*c,by=(b[0]-origin[0])*110540,dx=bx-ax,dy=by-ay;
    const t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),p=[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
    return {edge:edge,t:t,p:p,dist:hav(origin,p),edgeId:edge[0]<edge[1]?edge[0]+'|'+edge[1]:edge[1]+'|'+edge[0]};
  }
  // OSM 분할 way 끝이 다른 way의 선분 중간에 닿는 합류점도 그래프에 연결한다.
  // 오월교 아래 수로처럼 꼭짓점은 없지만 실제로 이어지는 물길을 놓치지 않기 위함이다.
  const edgeGrid={};
  const gridKey=function(y,x){return y+','+x;};
  for(let i=0;i<graphEdges.length;i++){
    const edge=graphEdges[i],a=nodes[edge[0]],b=nodes[edge[1]];
    for(let y=Math.floor(Math.min(a[0],b[0])/.01);y<=Math.floor(Math.max(a[0],b[0])/.01);y++)
      for(let x=Math.floor(Math.min(a[1],b[1])/.01);x<=Math.floor(Math.max(a[1],b[1])/.01);x++)
        (edgeGrid[gridKey(y,x)]=edgeGrid[gridKey(y,x)]||[]).push(i);
  }
  for(const end of wayEnds){
    const k=end.key,origin=nodes[k];if(!origin||(adj[k]||[]).length!==1)continue;
    let best=null;
    const nearby=new Set(),gy=Math.floor(origin[0]/.01),gx=Math.floor(origin[1]/.01);
    for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++)
      for(const i of (edgeGrid[gridKey(gy+dy,gx+dx)]||[]))nearby.add(i);
    for(const i of nearby){
      const edge=graphEdges[i];if(edgeWayIds[i]===end.id||edge[0]===k||edge[1]===k)continue;
      const a=nodes[edge[0]],b=nodes[edge[1]];
      if(origin[0]<Math.min(a[0],b[0])-.00012||origin[0]>Math.max(a[0],b[0])+.00012||origin[1]<Math.min(a[1],b[1])-.00015||origin[1]>Math.max(a[1],b[1])+.00015)continue;
      const p=edgeProjection(origin,edge);
      if(p.t<=.00001||p.t>=.99999||p.dist>8||crossesNavigationBarrier(origin,p.p))continue;
      if(!best||p.dist<best.projection.dist)best={edge:edge,projection:p};
    }
    if(!best)continue;
    const p=best.projection.p,lateral=best.projection.dist;
    for(const target of best.edge){
      const d=lateral+hav(p,nodes[target]);
      (adj[k]=adj[k]||[]).push([target,d]);(adj[target]=adj[target]||[]).push([k,d]);
    }
  }
  function attachProjected(pt,tag){
    const origin=[pt.lat,pt.lng],candidates=graphEdges.map(function(edge){return edgeProjection(origin,edge);});
    candidates.sort(function(a,b){return a.dist-b.dist;});
    const limit=Math.min(candidates.length,240),nearest=candidates[0];
    function attach(c,connector){
      if(c.t<.00001)return {key:c.edge[0],dist:c.dist,wet:true,edgeId:c.edgeId,projection:c,connector:connector};
      if(c.t>.99999)return {key:c.edge[1],dist:c.dist,wet:true,edgeId:c.edgeId,projection:c,connector:connector};
      nodes[tag]=c.p;adj[tag]=[];
      const da=hav(c.p,nodes[c.edge[0]]),db=hav(c.p,nodes[c.edge[1]]);
      adj[tag].push([c.edge[0],da],[c.edge[1],db]);
      (adj[c.edge[0]]=adj[c.edge[0]]||[]).push([tag,da]);(adj[c.edge[1]]=adj[c.edge[1]]||[]).push([tag,db]);
      return {key:tag,dist:c.dist,wet:true,edgeId:c.edgeId,projection:c,connector:connector};
    }
    for(let i=0;i<limit;i++){
      const c=candidates[i];if(c.dist>Math.max(2500,(nearest?nearest.dist:0)+2500))break;
      if(!waterChord(origin,c.p))continue;
      return attach(c,[origin,c.p]);
    }
    // 만입부·반도 뒤의 지점은 중심선까지 직선으로 닿지 않아도 같은 수면 안에서 우회 연결한다.
    const tried={};let surfaceTries=0;
    for(let i=0;i<limit&&surfaceTries<6;i++){
      const c=candidates[i];if(c.dist>2200)break;
      const pk=c.p[0].toFixed(4)+','+c.p[1].toFixed(4);if(tried[pk])continue;tried[pk]=true;surfaceTries++;
      const connector=waterSurfacePath(origin,c.p);if(connector)return attach(c,connector);
    }
    return null;
  }
  function nearestWet(pt){
    const origin=[pt.lat,pt.lng],nearestEdge=graphEdges.map(function(edge){return edgeProjection(origin,edge);}).sort(function(a,b){return a.dist-b.dist;})[0];
    const projected=attachProjected(pt,pt===routeStart?'@route-start':'@route-end');
    // 가까운 수로까지 수면 연결을 확인하지 못하면 짧은 접근선으로 남긴다.
    // 멀리 있는 본류의 연결을 먼저 채택하면 오월교 아래 수로를 건너뛰게 된다.
    if(nearestEdge&&nearestEdge.dist<=500&&(!projected||projected.dist>nearestEdge.dist+150)){
      let k=nearestEdge.t<.00001?nearestEdge.edge[0]:(nearestEdge.t>.99999?nearestEdge.edge[1]:null);
      if(!k){k=pt===routeStart?'@route-dry-start':'@route-dry-end';nodes[k]=nearestEdge.p;adj[k]=[];
        for(const target of nearestEdge.edge){const d=hav(nearestEdge.p,nodes[target]);adj[k].push([target,d]);(adj[target]=adj[target]||[]).push([k,d]);}}
      return {key:k,dist:nearestEdge.dist,wet:false,edgeId:nearestEdge.edgeId,projection:nearestEdge};
    }
    if(projected)return projected;
    const candidates=[];
    for(const k in nodes)candidates.push({key:k,dist:hav(nodes[k],origin)});
    candidates.sort(function(a,b){return a.dist-b.dist;});
    const nearest=candidates[0]||{key:null,dist:1e18};
    // 호수의 가장 가까운 중심선이 반도 너머에 있을 수 있으므로 수면으로 직접 연결되는 후보를 고른다.
    const limit=Math.min(candidates.length,160), maxDist=Math.max(2500,nearest.dist+2500);
    for(let i=0;i<limit&&candidates[i].dist<=maxDist;i++){
      const c=candidates[i]; if(waterChord(origin,nodes[c.key]))return {key:c.key,dist:c.dist,wet:true,connector:[origin,nodes[c.key]]};
    }
    return {key:nearest.key,dist:nearest.dist,wet:false};
  }
  const near1=nearestWet(routeStart),near2=nearestWet(routeEnd),s1=near1.key,s2=near2.key;
  if(near1.projection&&near2.projection&&near1.edgeId===near2.edgeId&&s1!==s2){const d=hav(nodes[s1],nodes[s2]);(adj[s1]=adj[s1]||[]).push([s2,d]);(adj[s2]=adj[s2]||[]).push([s1,d]);}
  if(!s1||!s2||near1.dist>2500||near2.dist>2500) return repairedStatic?connectSelectedPoints(repairedStatic):{err:'farwater'};
  // 물길 그래프 전체의 연결 실패를 직선으로 숨기지 않는다. 직선은 강안과 선택 지점 사이에만 쓴다.
  const dist={}, prev={}; dist[s1]=0; const heap=new MinHeap(); heap.push(0,s1);
  while(heap.size()){ const top=heap.pop(); const d=top[0], u=top[1]; if(u===s2) break; if(d>(dist[u]===undefined?1e18:dist[u])) continue;
    for(const vw of (adj[u]||[])){ const v=vw[0], nd=d+vw[1]; if(nd<(dist[v]===undefined?1e18:dist[v])){ dist[v]=nd; prev[v]=u; heap.push(nd,v); } } }
  if(dist[s2]===undefined) return repairedStatic?connectSelectedPoints(repairedStatic):{err:'nowaterpath'};
  const path=[s2]; while(path[path.length-1]!==s1){ const pp=prev[path[path.length-1]]; if(pp===undefined) return {err:'nowaterpath'}; path.push(pp); } path.reverse();
  const routeNames={};path.forEach(function(k){const ns=nodeNames[k]||{};for(const nm in ns)routeNames[nm]=(routeNames[nm]||0)+ns[nm];});
  const riverName=Object.keys(routeNames).sort(function(a,b){return routeNames[b]-routeNames[a];})[0]||'';
  const routeM=dist[s2];
  const directM=hav([p1.lat,p1.lng],[routeEnd.lat,routeEnd.lng]);
  if(directM>=10000 && routeM>directM*3) return {err:'detour'};
  let raw=path.map(k=>nodes[k]);
  if(near1.wet){const c=near1.connector||[[routeStart.lat,routeStart.lng],nodes[s1]];raw=c.slice(0,-1).concat(raw);}
  if(near2.wet){const c=near2.connector||[[routeEnd.lat,routeEnd.lng],nodes[s2]];raw=raw.concat(c.slice().reverse().slice(1));}
  // 충주호는 만입부가 길고 수면 폴리곤에 촬영 시점 차이가 있어 직선 단축을 적용하지 않는다.
  const shortened=localChungju?raw:shortcutWaterPath(raw),coords=[shortened[0]],start=[p1.lat,p1.lng],end=[routeEnd.lat,routeEnd.lng],access=[];
  // OSM 중심선 자체가 섬을 관통할 때도 수면 위 우회 경로로 바꾼다.
  for(let i=1;i<shortened.length;i++){
    const a=coords[coords.length-1],b=shortened[i];
    if(waterOuter.length&&inWater(a)&&inWater(b)&&!waterLineClear(a,b)){
      const detour=waterSurfacePath(a,b);
      if(detour)coords.push.apply(coords,detour.slice(1));
      else if(mappedCenterlinePassable(a,b))coords.push(b);
      else return repairedStatic?connectSelectedPoints(repairedStatic):{err:'landcross'};
    }else coords.push(b);
  }
  // 수면으로 확인되지 않은 접근선은 항로 실선과 시각적으로 분리하고, 이후 총거리에는 포함한다.
  if(!near1.wet&&hav(start,coords[0])>=3)access.push([start,coords[0]]);
  if(!landEnd&&!near2.wet&&hav(coords[coords.length-1],end)>=3)access.push([coords[coords.length-1],end]);
  let waterM=0;for(let i=1;i<coords.length;i++)waterM+=hav(coords[i-1],coords[i]);
  const result={coords:coords, km:waterM/1000, access:access, snap:[near1.dist,near2.dist], riverName:riverName};
  return connectSelectedPoints(result);
}
function MinHeap(){ this.a=[]; }
MinHeap.prototype.size=function(){ return this.a.length; };
MinHeap.prototype.push=function(p,v){ const a=this.a; a.push([p,v]); let i=a.length-1;
  while(i>0){ const par=(i-1)>>1; if(a[par][0]<=a[i][0]) break; const t=a[par]; a[par]=a[i]; a[i]=t; i=par; } };
MinHeap.prototype.pop=function(){ const a=this.a, top=a[0], last=a.pop();
  if(a.length){ a[0]=last; let i=0; const n=a.length;
    while(true){ let l=2*i+1, r=2*i+2, m=i; if(l<n&&a[l][0]<a[m][0])m=l; if(r<n&&a[r][0]<a[m][0])m=r; if(m===i)break; const t=a[m]; a[m]=a[i]; a[i]=t; i=m; } }
  return top; };

// ---- 내 위치 ----
let _locMarker=null,_locCircle=null,_locWatching=false,_locHasFix=false,_locFollowView=false,_locInternalMove=false,_locMode='person',_locModePending='',_locModeHits=0,_locLastEvent=null,_locLastErrorNotice=0;
let _locSurfaceData=null,_locSurfaceLoading=null,_locSurfaceWindow=null;
let _locHeading=null,_locRotation=0,_locHeadingFix=null;
const _locModeLabel={car:'테슬라 모델 Y',canoe:'마이카누',person:'사람'};
function _locIcon(mode){
  const svg=mode==='car'?MODEL_Y_SVG:(mode==='canoe'?WOODEN_CANOE_SVG:PERSON_SVG);
  return L.divIcon({className:'loc-transport',html:'<span class="loc-transport-in '+mode+'" style="transform:rotate('+_locRotation.toFixed(1)+'deg)">'+svg+'</span>',iconSize:[46,42],iconAnchor:[23,21]});
}
function _locBearing(from,to){
  const r=Math.PI/180,a=from.lat*r,b=to.lat*r,d=(to.lng-from.lng)*r;
  return (Math.atan2(Math.sin(d)*Math.cos(b),Math.cos(a)*Math.sin(b)-Math.sin(a)*Math.cos(b)*Math.cos(d))/r+360)%360;
}
function _updateLocationHeading(e){
  const p=e.latlng;if(!p||!Number.isFinite(p.lat)||!Number.isFinite(p.lng))return;
  const time=Number.isFinite(e.timestamp)?e.timestamp:Date.now(),previous=_locHeadingFix;
  if(previous&&time<=previous.time)return;
  const accuracy=Number.isFinite(e.accuracy)?Math.max(0,e.accuracy):20;
  // Inaccurate fixes must not turn the icon or contaminate the movement baseline.
  if(accuracy>50)return;
  const fix={latlng:{lat:p.lat,lng:p.lng},time:time,accuracy:accuracy};
  const speed=Number.isFinite(e.speed)&&e.speed>=0?e.speed:null;
  if(speed!==null&&speed<.3){_locHeadingFix=fix;return;}
  const age=previous?time-previous.time:0;
  const distance=previous?map.distance(previous.latlng,p):0;
  const threshold=Math.max(4,Math.min(15,Math.max(accuracy,previous?previous.accuracy:accuracy)*.6));
  const moving=previous&&age<=30000&&distance>=threshold&&distance/(age/1000)>=.3;
  let next=null;
  if(Number.isFinite(e.heading)&&e.heading>=0&&e.heading<=360&&
      ((speed!==null&&speed>=.5)||(speed===null&&(moving||_locHeading===null))))next=e.heading%360;
  else if(moving)next=_locBearing(previous.latlng,p);
  if(next!==null){
    // Keep rotations unwrapped so 359° -> 1° turns two degrees, not a full circle.
    _locRotation=_locHeading===null?next:_locRotation+((next-_locHeading+540)%360-180);
    _locHeading=next;_locHeadingFix=fix;
  }else if(!previous||age>30000)_locHeadingFix=fix;
}
function _applyLocationHeading(){
  const root=_locMarker&&_locMarker.getElement(),icon=root&&root.querySelector('.loc-transport-in');
  if(icon)icon.style.transform='rotate('+_locRotation.toFixed(1)+'deg)';
}
function _locPointSegmentM(p,s){
  const cos=Math.cos(p.lat*Math.PI/180),ax=(s[1]-p.lng)*111320*cos,ay=(s[0]-p.lat)*110540,bx=(s[3]-p.lng)*111320*cos,by=(s[2]-p.lat)*110540,dx=bx-ax,dy=by-ay,t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),x=ax+t*dx,y=ay+t*dy;return Math.sqrt(x*x+y*y);
}
function _locNearbySegments(fc,c,pad){
  const out=[],s=c.lat-pad,n=c.lat+pad,w=c.lng-pad,e=c.lng+pad;
  (fc&&fc.features||[]).forEach(function(f){const g=f.geometry||{},lines=g.type==='LineString'?[g.coordinates]:(g.type==='MultiLineString'?g.coordinates:[]);lines.forEach(function(line){for(let i=1;i<line.length;i++){const a=line[i-1],b=line[i];if(Math.max(a[1],b[1])<s||Math.min(a[1],b[1])>n||Math.max(a[0],b[0])<w||Math.min(a[0],b[0])>e)continue;out.push([a[1],a[0],b[1],b[0]]);}});});
  return out;
}
function _buildLocSurfaceWindow(c){
  if(!_locSurfaceData)return null;
  _locSurfaceWindow={center:L.latLng(c),roads:_locNearbySegments(_locSurfaceData.roads,c,.045),water:_locNearbySegments(_locSurfaceData.water,c,.045)};return _locSurfaceWindow;
}
function _ensureLocSurfaceData(c){
  if(_locSurfaceData){_buildLocSurfaceWindow(c);return Promise.resolve(_locSurfaceData);}
  if(_locSurfaceLoading)return _locSurfaceLoading;
  _locSurfaceLoading=Promise.all([
    fetch('roads.geojson?v='+DATAVER.roads).then(function(r){return r.ok?r.json():{features:[]};}),
    fetch('rivers.geojson?v='+DATAVER.rivers).then(function(r){return r.ok?r.json():{features:[]};})
  ]).then(function(rows){_locSurfaceData={roads:rows[0],water:rows[1]};_buildLocSurfaceWindow(c);return _locSurfaceData;}).catch(function(){_locSurfaceData={roads:{features:[]},water:{features:[]}};return _locSurfaceData;}).finally(function(){_locSurfaceLoading=null;});
  return _locSurfaceLoading;
}
function _locationSurfaceDistances(c){
  if(!_locSurfaceData)return {road:Infinity,water:Infinity};
  if(!_locSurfaceWindow||map.distance(c,_locSurfaceWindow.center)>2500)_buildLocSurfaceWindow(c);
  function nearest(rows){let d=Infinity;for(let i=0;i<rows.length;i++){d=Math.min(d,_locPointSegmentM(c,rows[i]));if(d<3)break;}return d;}
  return {road:nearest(_locSurfaceWindow.roads),water:nearest(_locSurfaceWindow.water)};
}
function _locModeFromEvidence(roadM,waterM,accuracy,speed){
  accuracy=Math.max(0,Number(accuracy)||0);speed=Number(speed);if(!isFinite(speed)||speed<0)speed=0;
  const roadLimit=Math.min(45,Math.max(16,accuracy*.7+10)),waterLimit=Math.min(160,Math.max(45,accuracy+25));
  if(speed>=6||roadM<=roadLimit)return 'car';
  if(waterM<=waterLimit)return 'canoe';
  return 'person';
}
function _classifyLocationMode(e){const d=_locationSurfaceDistances(e.latlng);return _locModeFromEvidence(d.road,d.water,e.accuracy,e.speed);}
function _setLocationMode(mode,force){
  if(mode!==_locMode&&!force){if(_locModePending===mode)_locModeHits++;else{_locModePending=mode;_locModeHits=1;}if(_locModeHits<2)return;}else{_locModePending='';_locModeHits=0;}
  if(mode===_locMode&&!force)return;_locMode=mode;_locModePending='';_locModeHits=0;if(_locMarker)_locMarker.setIcon(_locIcon(mode));_setLocateState(_locWatching,false);
}
const LocateCtl=L.Control.extend({ options:{position:'bottomleft'},
  onAdd:function(){ const d=L.DomUtil.create('div','locbtn'); d.id='locBtn'; d.title='내 위치';
    d.setAttribute('role','button'); d.setAttribute('aria-label','실시간 현재 위치 보기'); d.setAttribute('aria-pressed','false');
    d.innerHTML='<svg viewBox="0 0 24 24" fill="#1976d2"><path d="M12 8a4 4 0 100 8 4 4 0 000-8zm8.94 3A8.994 8.994 0 0013 3.06V1h-2v2.06A8.994 8.994 0 003.06 11H1v2h2.06A8.994 8.994 0 0011 20.94V23h2v-2.06A8.994 8.994 0 0020.94 13H23v-2h-2.06zM12 19a7 7 0 110-14 7 7 0 010 14z"/></svg>';
    L.DomEvent.disableClickPropagation(d); L.DomEvent.disableScrollPropagation(d);
    L.DomEvent.on(d,'click',function(e){ L.DomEvent.preventDefault(e); locateMe(); });
    return d; }
});
map.addControl(new LocateCtl());
function _setLocateState(active,loading){
  const b=document.getElementById('locBtn'); if(!b)return;
  b.classList.toggle('active',!!active); b.classList.toggle('loading',!!loading);
  b.setAttribute('aria-pressed',active?'true':'false');
  b.title=active?('실시간 위치 추적 중 · '+_locModeLabel[_locMode]+' · '+(_locFollowView?'현재 위치 따라가기':'지도 자유 탐색 중')):'내 위치';
}
function stopLocateFollow(){
  if(!_locWatching)return;
  _locWatching=false;_locHasFix=false;_locFollowView=false;_locLastEvent=null;_locLastErrorNotice=0;_locHeading=null;_locRotation=0;_locHeadingFix=null;map.stopLocate();
  if(_locMarker){map.removeLayer(_locMarker);_locMarker=null;}
  if(_locCircle){map.removeLayer(_locCircle);_locCircle=null;}
  _setLocateState(false,false);
}
function pauseLocateViewFollow(){
  if(!_locWatching||_locInternalMove||!_locFollowView)return;
  _locFollowView=false;_setLocateState(true,false);
}
function _locSetInitialView(latlng){
  _locInternalMove=true;
  // Leaflet can emit an animated zoomstart after this guard is cleared.
  // Keep the initial GPS recenter synchronous so it cannot cancel following.
  try{map.setView(latlng,Math.max(map.getZoom(),16),{animate:false});}finally{_locInternalMove=false;}
}
function locateMe(){
  if(!navigator.geolocation){ L.popup().setLatLng(map.getCenter()).setContent('이 브라우저는 위치를 지원하지 않습니다').openOn(map); return; }
  if(_locWatching){
    stopLocateFollow();
    return;
  }
  _locWatching=true;_locHasFix=false;_locFollowView=true;_setLocateState(true,true);
  map.locate({watch:true,setView:false,enableHighAccuracy:true,maximumAge:1000,timeout:15000});
  gaEvent('locate');
}
map.on('dragstart zoomstart',pauseLocateViewFollow);
map.on('locationfound', function(e){
  if(!_locWatching)return;
  _locLastEvent=e;_locLastErrorNotice=0;_updateLocationHeading(e);_setLocationMode(_classifyLocationMode(e),!_locMarker);
  _setLocateState(true,false);
  const radius=Math.min(e.accuracy||0,2000);
  if(_locCircle)_locCircle.setLatLng(e.latlng).setRadius(radius);
  else _locCircle=L.circle(e.latlng,{interactive:false,radius:radius,color:'#1976d2',weight:1,fillColor:'#42a5f5',fillOpacity:.15}).addTo(map);
  if(_locMarker)_locMarker.setLatLng(e.latlng);
  else _locMarker=L.marker(e.latlng,{icon:_locIcon(_locMode),zIndexOffset:1000,interactive:false}).addTo(map);
  _applyLocationHeading();
  _ensureLocSurfaceData(e.latlng).then(function(){if(_locWatching&&_locLastEvent===e)_setLocationMode(_classifyLocationMode(e),true);});
  if(!_locHasFix){_locHasFix=true;if(_locFollowView)_locSetInitialView(e.latlng);}
  else if(_locFollowView)map.panTo(e.latlng,{animate:true,duration:.35,noMoveStart:true});
});
map.on('locationerror', function(e){
  if(!_locWatching)return;
  if(+e.code===1){
    stopLocateFollow();
    L.popup().setLatLng(map.getCenter()).setContent('위치 접근이 차단되었습니다.<br><small>브라우저 권한과 기기의 위치 서비스 설정을 확인해 주세요.</small>').openOn(map);
    return;
  }
  // 위치 미확인·시간 초과는 권한 거부가 아니다. GPS watch와 마지막 위치를 유지한다.
  const msg=+e.code===3?'위치 응답이 지연됩니다. 추적은 계속 시도합니다.':'위치 신호가 일시적으로 끊겼습니다. 추적은 계속 시도합니다.';
  _setLocateState(true,!_locHasFix);
  const b=document.getElementById('locBtn');if(b)b.title=msg;
  const now=Date.now();if(!_locLastErrorNotice||now-_locLastErrorNotice>60000){_locLastErrorNotice=now;toastMsg(msg);}
});

/* TRIPJS */
// ====== 카누잉 트립 기록 ======
function wapi(p){ return WORKER_URL.replace(/\/+$/,'')+p; }
function toastMsg(m){ const h=document.getElementById('hint'); if(!h) return; h.textContent=m; h.style.opacity='1'; positionHint();clearTimeout(window._htid); window._htid=setTimeout(function(){h.style.opacity='0';},3800); }
function fmtDur(s){ s=Math.floor(s); const h=Math.floor(s/3600), m=Math.floor((s%3600)/60), ss=s%60; return (h?h+':'+String(m).padStart(2,'0'):m)+':'+String(ss).padStart(2,'0'); }
function trkMeters(t,breaks){ const skip=new Set((breaks||[]).map(Number));let d=0;for(let i=1;i<t.length;i++)if(!skip.has(i))d+=map.distance([t[i-1][0],t[i-1][1]],[t[i][0],t[i][1]]);return d; }
function shortPlace(a){ if(!a) return ''; return a.trim().split(/\s+/).slice(-2).join(' '); }
let _trk=null, _viewLine=null, _pendTrip=null, _tourInternalMove=false, _tourSelectedCourse=null, _tourCourseChoices=[];
function _tourProjection(coords,p){
  if(!coords||coords.length<2||!p)return null;const lat=p[0],lng=p[1],cos=Math.cos(lat*Math.PI/180),segLen=[];let total=0;
  for(let i=1;i<coords.length;i++){const m=map.distance(coords[i-1],coords[i]);segLen.push(m);total+=m;}
  let best=null,bestD=Infinity,along=0;
  for(let i=1;i<coords.length;i++){const a=coords[i-1],b=coords[i],ax=(a[1]-lng)*111320*cos,ay=(a[0]-lat)*110540,bx=(b[1]-lng)*111320*cos,by=(b[0]-lat)*110540,dx=bx-ax,dy=by-ay,t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/((dx*dx+dy*dy)||1))),x=ax+t*dx,y=ay+t*dy,d=Math.sqrt(x*x+y*y);if(d<bestD){bestD=d;best={seg:i-1,t:t,point:[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t],alongM:along+segLen[i-1]*t,totalM:total,distM:d};}along+=segLen[i-1];}
  return best;
}
function _tourLineParts(track,breaks){const cut=new Set((breaks||[]).map(Number)),parts=[],cur=[];for(let i=0;i<track.length;i++){if(cut.has(i)&&cur.length){parts.push(cur.slice());cur.length=0;}cur.push([track[i][0],track[i][1]]);}if(cur.length)parts.push(cur);return parts;}
function _tourActiveSec(t,now){if(!t)return 0;now=now||Date.now();const currentPause=t.paused?Math.max(0,now-t.pauseStarted):0;return Math.max(0,(now-t.startMs-t.pausedMs-currentPause)/1000);}
function _tourMeters(t){return trkMeters(t.track,t.breaks);}
function _tourGpsStatus(message,level){const el=document.getElementById('tripGpsStatus');if(el){el.textContent=message;el.className='trip-gps'+(level?' '+level:'');}}
function _tourGpsError(error){return error&&error.code===1?'위치 권한이 거부되었습니다. 브라우저 설정에서 허용해 주세요.':error&&error.code===2?'GPS 위치를 찾지 못했습니다. 하늘이 보이는 곳에서 다시 시도해 주세요.':'GPS 응답이 지연됩니다. 위치 설정과 수신 상태를 확인해 주세요.';}
function _tourSetLines(t){if(t.line)t.line.setLatLngs(_tourLineParts(t.track,t.breaks));}
function _tourUpdateCourse(t,p){if(!t.course)return;const pr=_tourProjection(t.course.coords,p);if(!pr)return;if(t.courseStartAlong==null)t.courseStartAlong=pr.alongM;const delta=pr.alongM-t.courseStartAlong;if(!t.courseDirection&&Math.abs(delta)>=50)t.courseDirection=delta>0?1:-1;const dir=t.courseDirection||1,done=Math.max(0,delta*dir),remain=dir>0?pr.totalM-t.courseStartAlong:t.courseStartAlong;t.progress=Math.max(t.progress||0,Math.round(done/Math.max(1,remain)*1000)/10);t.courseCurrent=pr;}
function tripBackup(){ try{ if(_trk)localStorage.setItem('mc_trk',JSON.stringify({uid:_trk.uid,track:_trk.track,breaks:_trk.breaks,startMs:_trk.startMs,pausedMs:_trk.pausedMs,pauses:_trk.pauses,paused:_trk.paused,pauseType:_trk.pauseType,pauseStarted:_trk.pauseStarted,course:_trk.course,courseStartAlong:_trk.courseStartAlong,courseDirection:_trk.courseDirection,progress:_trk.progress})); }catch(e){} }
function tripBackupClear(){ try{ localStorage.removeItem('mc_trk'); }catch(e){} }
function _tourCourseOption(c,id,source){if(!c||id==null||!Array.isArray(c.coords))return null;const coords=c.coords.map(function(p){return Array.isArray(p)?[Number(p[0]),Number(p[1])]:[];});if(coords.length<2||coords.some(function(p){return p.length!==2||!Number.isFinite(p[0])||!Number.isFinite(p[1]);}))return null;return{id:String(id),name:String(c.name||'코스'),km:Number(c.km)||0,coords:coords,source:source||'등록 코스'};}
function _tourCourseOptions(extra){const byId=new Map();Object.keys(_kvCourses).forEach(function(id){const c=_kvCourses[id],o=_tourCourseOption(c,'k'+id,_isCourseOwner(c)?'내 코스':'등록 코스');if(o)byId.set(o.id,o);});Object.keys(_courseByCid).forEach(function(id){if(_hiddenStaticCids.has(String(id)))return;const o=_tourCourseOption(_courseByCid[id],id,'등록 코스');if(o)byId.set(o.id,o);});(extra||[]).forEach(function(c){const o=_tourCourseOption(c,'k'+c.id,_isCourseOwner(c)?'내 코스':'등록 코스');if(o)byId.set(o.id,o);});return Array.from(byId.values()).sort(function(a,b){const rank=function(x){return x.source==='내 코스'?0:1;};return rank(a)-rank(b)||a.name.localeCompare(b.name,'ko');});}
function _tourRenderCourseChoices(query){const box=document.getElementById('tmCourseResults');if(!box)return;const q=(query||'').trim().toLocaleLowerCase(),list=_tourCourseChoices.filter(function(c){return !q||c.name.toLocaleLowerCase().includes(q);}).slice(0,40);box.replaceChildren();if(!list.length){box.textContent='선택할 수 있는 코스가 없습니다.';return;}list.forEach(function(c){const b=document.createElement('button');b.type='button';b.className='tm-course-result';const name=document.createElement('b'),meta=document.createElement('small');name.textContent=c.name;meta.textContent=c.source+(c.km?' · '+c.km.toFixed(1)+'km':'');b.append(name,meta);b.onclick=function(){_tourSelectedCourse=c;_tourUpdateSelectedCourse();document.getElementById('tmCoursePanel').hidden=true;};box.appendChild(b);});}
function _tourUpdateSelectedCourse(){const box=document.getElementById('tmSelectedCourse'),start=document.getElementById('tmStartNow');if(!box||!start)return;box.replaceChildren();box.hidden=!_tourSelectedCourse;start.textContent=_tourSelectedCourse?'선택한 코스로 투어 시작':'현재 위치에서 투어 시작';if(_tourSelectedCourse){const name=document.createElement('span'),clear=document.createElement('button');name.textContent='🛶 '+_tourSelectedCourse.name+( _tourSelectedCourse.km?' · '+_tourSelectedCourse.km.toFixed(1)+'km':'');clear.type='button';clear.textContent='선택 해제';clear.onclick=function(){_tourSelectedCourse=null;_tourUpdateSelectedCourse();};box.append(name,clear);}}
async function _tourOpenCoursePicker(){const panel=document.getElementById('tmCoursePanel');if(!panel)return;panel.hidden=!panel.hidden;if(panel.hidden)return;const input=document.getElementById('tmCourseSearch');input.focus();_tourCourseChoices=_tourCourseOptions();_tourRenderCourseChoices(input.value);try{const u=getUser(),mine=fetch(courseReadUrl('/courses?mine=1&uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''))),publicCourses=_ownedCourseRequest(),responses=await Promise.all([mine,publicCourses]);if(document.getElementById('tmCoursePanel')!==panel)return;let extra=[];for(const r of responses){if(r&&r.ok){const list=await r.json();if(Array.isArray(list))extra=extra.concat(list);}}_tourCourseChoices=_tourCourseOptions(extra);_tourRenderCourseChoices(input.value);}catch(e){}}
function openTripStart(preselected){
  const u=getUser();if(!u||!u.uid){toastMsg('로그인 후 이용하세요');return;}
  _tourSelectedCourse=preselected||null;
  document.getElementById('tmBody').innerHTML='<h3>🛶 투어 시작</h3><div class="tm-note">현재 GPS 위치에서 출발해 종료를 누른 위치에서 마칩니다. 이동 중에는 휴식·재개를 선택할 수 있습니다. 등록된 코스를 선택하면 예정 경로와 진행률도 볼 수 있습니다.</div><div class="tm-note">화면을 켠 상태에서 사용하세요. 화면 잠금·앱 전환 중에는 GPS가 누락될 수 있습니다. 정확한 위치·이동경로·기록 시각은 내 계정의 투어 기록으로 저장됩니다. 기본 비공개이며 직접 공유하면 다른 이용자에게 공개됩니다. 내 기록에서 공유 해제·삭제할 수 있습니다. GPS가 끊긴 구간은 경로를 잇지 않고 빈 구간으로 남깁니다.</div><label class="tm-toggle"><input type="checkbox" id="tmGpsAgree"> 위치·이동경로 기록에 동의합니다</label><div id="tmSelectedCourse" class="tm-course-selected" hidden></div><div id="tmStartStatus" class="tm-note" role="status" aria-live="polite" hidden></div><button class="tm-choice pick" id="tmStartNow" disabled>현재 위치에서 투어 시작</button><button class="tm-choice free" id="tmCourseToggle" type="button">등록된 코스 선택</button><div id="tmCoursePanel" class="tm-course-panel" hidden><input id="tmCourseSearch" type="search" placeholder="코스 이름 검색" aria-label="등록된 코스 검색"><div id="tmCourseResults" class="tm-course-results"></div></div><div class="tm-row"><button class="tm-btn" onclick="closeTModal()">취소</button></div>';openTModalRaw();
  _tourConsentForStart=false;document.getElementById('tmGpsAgree').onchange=function(){_tourConsentForStart=this.checked;document.getElementById('tmStartNow').disabled=!this.checked;};
  _tourUpdateSelectedCourse();document.getElementById('tmCourseToggle').onclick=_tourOpenCoursePicker;document.getElementById('tmCourseSearch').oninput=function(){_tourRenderCourseChoices(this.value);};
  document.getElementById('tmStartNow').onclick=async function(){const b=this,status=document.getElementById('tmStartStatus'),selected=_tourSelectedCourse;b.disabled=true;b.textContent='GPS 위치 확인 중…';status.hidden=false;status.textContent='현재 위치와 정확도를 확인하고 있습니다.';const result=await startTrip(null,selected);if(result&&result.ok){closeTModal();return;}b.disabled=false;_tourUpdateSelectedCourse();status.textContent=(result&&result.message)||'GPS 위치를 확인하지 못했습니다. 다시 시도해 주세요.';};
}
let _tourConsentForStart=false,_tourStarting=false,_tourStopping=false,_tourStartSeq=0;
function _tourStartWatch(){if(!_trk||_trk.watchId!=null||(_trk.paused&&_trk.pauseType==='manual')||_trk.gpsPermissionDenied)return;_trk.watchId=navigator.geolocation.watchPosition(onTripPos,function(err){if(!_trk)return;if(err&&err.code===1)_trk.gpsPermissionDenied=true;_tourGpsStatus(_tourGpsError(err),'bad');},{enableHighAccuracy:true,maximumAge:1000,timeout:15000});}
function _tourStopWatch(t){if(!t||t.watchId==null)return;try{navigator.geolocation.clearWatch(t.watchId);}catch(e){}t.watchId=null;}
function _tourEnsureWatch(t){if(!t||(t.paused&&t.pauseType==='manual')||t.gpsPermissionDenied||document.visibilityState==='hidden')return;const now=Date.now();if(t.lastFixAt&&now-t.lastFixAt<=30000)return;if(now-(t.lastWatchRestartAt||0)<30000)return;t.lastWatchRestartAt=now;_tourStopWatch(t);_tourStartWatch();_tourGpsStatus('GPS 재연결 중…','warn');}
function _tourFollowPosition(t,latlng,first){if(!t||!t.followView)return;_tourInternalMove=true;try{if(first)map.setView(latlng,Math.max(map.getZoom(),14),{animate:false});else map.panTo(latlng,{animate:true,duration:.35,noMoveStart:true});}finally{_tourInternalMove=false;}}
map.on('dragstart zoomstart',function(){if(_trk&&!_tourInternalMove)_trk.followView=false;});
async function _tourWake(t){try{if(t&&'wakeLock'in navigator)t.wakeLock=await navigator.wakeLock.request('screen');}catch(e){}}
async function startTrip(resume,course){
  function fail(message){toastMsg(message);return{ok:false,message:message};}
  if(_trk||_tourStarting)return{ok:false,message:'이미 투어를 시작하고 있습니다.'}; const u=getUser(); if(!u||!u.uid)return fail('로그인 후 이용하세요');
  if(resume&&String(resume.uid||'')!==String(u.uid))return fail('다른 계정의 임시 기록은 이어서 열 수 없습니다');
  if(!resume&&!_tourConsentForStart){openTripStart();return fail('위치·이동경로 기록 동의가 필요합니다');}
  if(!navigator.geolocation)return fail('이 기기는 위치를 지원하지 않습니다');
  _tourStarting=true;const attempt=++_tourStartSeq;
  toastMsg('GPS 위치와 정확도를 확인하는 중…');
  let firstFix;try{firstFix=await new Promise(function(resolve,reject){navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,maximumAge:0,timeout:15000});});}catch(err){_tourStarting=false;if(attempt!==_tourStartSeq)return{ok:false,message:'투어 시작이 취소되었습니다.'};return fail(_tourGpsError(err));}
  if(attempt!==_tourStartSeq){_tourStarting=false;return{ok:false,message:'투어 시작이 취소되었습니다.'};}
  if(!firstFix||!firstFix.coords||!Number.isFinite(firstFix.coords.accuracy)||firstFix.coords.accuracy>50){_tourStarting=false;return fail('GPS 정확도가 50m보다 낮습니다. 위치가 안정되면 다시 시작해 주세요.');}
  const track=(resume&&resume.track)||[],breaks=(resume&&resume.breaks)||[],selected=(resume&&resume.course)||course||null;
  _trk={uid:String(u.uid),track:track,breaks:breaks,startMs:(resume&&resume.startMs)||Date.now(),pausedMs:Number(resume&&resume.pausedMs)||0,pauses:Array.isArray(resume&&resume.pauses)?resume.pauses:[],paused:!!(resume&&resume.paused),pauseType:(resume&&resume.pauseType)||'',pauseStarted:Number(resume&&resume.pauseStarted)||0,watchId:null,wakeLock:null,timer:null,followView:false,gpsPermissionDenied:false,lastWatchRestartAt:0,course:selected,courseStartAlong:resume&&resume.courseStartAlong!=null?resume.courseStartAlong:(selected&&selected.directionFixed?0:null),courseDirection:Number(resume&&resume.courseDirection)||(selected&&selected.directionFixed?1:0),courseCurrent:null,progress:Number(resume&&resume.progress)||0,breakPending:false,motion:[],stationarySince:0,moveHits:0,
    line:L.polyline(_tourLineParts(track,breaks),{interactive:false,color:'#ff3d00',weight:5,opacity:.92}).addTo(map),planLine:selected?L.polyline(selected.coords,{interactive:false,color:'#1565c0',weight:7,opacity:.48,dashArray:'12 8'}).addTo(map):null,posMarker:null};
  if(selected&&selected.coords&&selected.coords.length>1)try{map.fitBounds(L.latLngBounds(selected.coords).pad(.15));}catch(e){}
  _trk.followView=true;
  if(!_trk.paused)onTripPos(firstFix);
  if(!_trk.paused||_trk.pauseType==='auto')_tourStartWatch();if(!_trk.paused)await _tourWake(_trk);
  _trk.timer=setInterval(updateTripUI,1000);
  document.getElementById('tripbar').classList.add('rec'); document.getElementById('tripLog').style.display='none';
  _tourStarting=false;
  _tourConsentForStart=false;
  if(_trk.paused)_tourGpsStatus('휴식 중 · GPS 기록 일시정지');
  updateTripUI();tripBackup();gaEvent('trip_start');if(!resume)toastMsg(selected?'🛶 선택 코스로 투어 시작':'🛶 자유 투어 시작');
  return{ok:true};
}
function _tourAutoMotion(np,c){
  const t=_trk;if(!t||t.pauseType==='manual')return !t.paused;t.motion.push(np);t.motion=t.motion.filter(function(x){return np[2]-x[2]<=120000;});const first=t.motion[0],span=first?map.distance([first[0],first[1]],[np[0],np[1]]):0,threshold=Math.max(20,Math.min(45,(Number(c.accuracy)||20)*1.1)),moving=(Number(c.speed)>=.8)||(first&&np[2]-first[2]>=15000&&span>=threshold);
  if(t.paused&&t.pauseType==='auto'){t.moveHits=moving?t.moveHits+1:0;if(t.moveHits>=2){resumeTour(true);return true;}return false;}
  if(moving){t.stationarySince=0;}else if(first&&np[2]-first[2]>=60000){if(!t.stationarySince)t.stationarySince=first[2];if(np[2]-t.stationarySince>=180000)pauseTour(false,t.stationarySince);}
  return !t.paused;
}
function onTripPos(pos){if(!_trk)return;const c=pos.coords;if(!Number.isFinite(c.accuracy)||c.accuracy>50){_tourGpsStatus('GPS 불안정 · 정확도 '+Math.round(c.accuracy||0)+'m · 경로 기록 대기','warn');return;}_trk.lastFixAt=Date.now();_trk.gpsPermissionDenied=false;_tourGpsStatus('GPS 정상 · 정확도 '+Math.round(c.accuracy)+'m');const np=[+c.latitude.toFixed(6),+c.longitude.toFixed(6),Date.now()],first=!_trk.posMarker;if(first)_trk.posMarker=L.circleMarker([np[0],np[1]],{interactive:false,radius:8,color:'#fff',weight:3,fillColor:'#00bcd4',fillOpacity:1}).addTo(map);else _trk.posMarker.setLatLng([np[0],np[1]]);_tourFollowPosition(_trk,[np[0],np[1]],first);if(!_tourAutoMotion(np,c))return;const t=_trk.track,last=t[t.length-1],gap=last&&np[2]-last[2]>30000;
  if(last&&!_trk.breakPending){const d=map.distance([last[0],last[1]],[np[0],np[1]]),dt=(np[2]-last[2])/1000;if(d<5)return;if(dt>0&&d/dt>15)return;}
  if((gap||_trk.breakPending)&&t.length)_trk.breaks.push(t.length);_trk.breakPending=false;t.push(np);_tourUpdateCourse(_trk,np);_tourSetLines(_trk);tripBackup();updateTripUI();}
function pauseTour(manual,pauseAt){const t=_trk;if(!t||t.paused)return;t.paused=true;t.pauseType=manual===false?'auto':'manual';t.pauseStarted=Math.max(t.startMs,Math.min(Date.now(),pauseAt||Date.now()));t.moveHits=0;if(t.pauseType==='manual')_tourStopWatch(t);try{if(t.wakeLock)t.wakeLock.release();}catch(e){}t.wakeLock=null;_tourGpsStatus('휴식 중 · GPS 기록 일시정지');tripBackup();updateTripUI();toastMsg(t.pauseType==='auto'?'⏸ 이동이 없어 자동 휴식':'⏸ 휴식 시작');}
function _tourClosePause(t,end){if(!t||!t.paused)return;const start=Number(t.pauseStarted)||end,stop=Math.max(start,end);if(stop>start)t.pauses.push({start:start,end:stop,type:t.pauseType==='auto'?'auto':'manual'});t.pausedMs+=stop-start;t.paused=false;t.pauseType='';t.pauseStarted=0;}
function resumeTour(auto){const t=_trk;if(!t||!t.paused)return;_tourClosePause(t,Date.now());t.stationarySince=0;t.moveHits=0;t.motion=[];t.breakPending=true;t.lastFixAt=0;_tourGpsStatus('GPS 재연결 중…','warn');if(!auto)_tourStartWatch();_tourWake(t);tripBackup();updateTripUI();toastMsg(auto?'▶ 이동 감지 — 투어 자동 재개':'▶ 투어 재개');}
function tripPauseToggle(){if(!_trk)return;if(_trk.paused)resumeTour(false);else pauseTour(true);}
function refreshTourPosition(silent){if(!_trk||_trk.paused||!navigator.geolocation)return;if(!silent)_trk.followView=true;navigator.geolocation.getCurrentPosition(function(pos){if(!_trk)return;const c=pos.coords;if(!Number.isFinite(c.accuracy)||c.accuracy>50){_tourGpsStatus('GPS 불안정 · 정확도 '+Math.round(c.accuracy||0)+'m · 경로 기록 대기','warn');return;}const np=[+c.latitude.toFixed(6),+c.longitude.toFixed(6),Date.now()],last=_trk.track[_trk.track.length-1],wasDenied=_trk.gpsPermissionDenied;if(last&&np[2]-last[2]>30000)_trk.breakPending=true;onTripPos({coords:{latitude:np[0],longitude:np[1],accuracy:c.accuracy,speed:c.speed}});if(wasDenied){_tourStopWatch(_trk);_tourStartWatch();}if(!silent){_tourInternalMove=true;try{map.setView([np[0],np[1]],Math.max(map.getZoom(),14),{animate:false});}finally{_tourInternalMove=false;}}},function(err){_tourGpsStatus(_tourGpsError(err),'bad');if(!silent)toastMsg(_tourGpsError(err));},{enableHighAccuracy:true,maximumAge:0,timeout:15000});}
function updateTripUI(){if(!_trk)return;const sec=_tourActiveSec(_trk),km=_tourMeters(_trk)/1000,speed=sec>0?km/(sec/3600):0,bar=document.getElementById('tripbar');bar.classList.toggle('paused',_trk.paused);if(!_trk.paused||_trk.pauseType==='auto'){if(_trk.gpsPermissionDenied)_tourGpsStatus(_tourGpsError({code:1}),'bad');else if(!_trk.lastFixAt||Date.now()-_trk.lastFixAt>30000)_tourGpsStatus('GPS 수신 중단 · 마지막 정상 위치 '+(_trk.lastFixAt?Math.round((Date.now()-_trk.lastFixAt)/1000)+'초 전':'없음'),'bad');_tourEnsureWatch(_trk);}document.getElementById('tripCourseName').textContent=(_trk.paused?'⏸ ':'🛶 ')+(_trk.course?_trk.course.name:'자유 투어');document.getElementById('tripTime').textContent=fmtDur(sec);document.getElementById('tripDist').textContent=km.toFixed(2)+'km';document.getElementById('tripSpeed').textContent=speed.toFixed(1)+'km/h';document.getElementById('tripProgress').textContent=_trk.course?Math.min(100,_trk.progress||0).toFixed(1)+'%':'자유';document.getElementById('tripStart').textContent='■ 투어 종료';document.getElementById('tripPause').textContent=_trk.paused?'▶ 투어 재개':'⏸ 휴식';}
async function stopTrip(){if(!_trk||_tourStopping)return;_tourStopping=true;const t=_trk,endMs=Date.now(),activeSec=_tourActiveSec(t,endMs),wasPaused=t.paused;_tourStopWatch(t);clearInterval(t.timer);_trk=null;
  document.getElementById('tripStart').textContent='종료 위치 확인 중…';_tourGpsStatus('종료 위치 확인 중…','warn');
  try{
    let c=null;try{const fix=await new Promise(function(resolve,reject){navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,maximumAge:0,timeout:6000});});c=fix&&fix.coords;}catch(e){}
    const last=t.track[t.track.length-1];let point=null;
    if(c&&Number.isFinite(c.latitude)&&Number.isFinite(c.longitude)&&Number.isFinite(c.accuracy)&&c.accuracy<=50){
      const candidate=[+c.latitude.toFixed(6),+c.longitude.toFixed(6),endMs],dt=last?Math.max(1,(endMs-last[2])/1000):1;
      if(!last||map.distance([last[0],last[1]],candidate)/dt<=20)point=candidate;
    }
    if(!point&&last){point=[last[0],last[1],endMs];t.endLocationFallback=true;}
    if(point){if(last&&(wasPaused||t.breakPending||endMs-last[2]>30000))t.breaks.push(t.track.length);t.track.push(point);if(t.posMarker)t.posMarker.setLatLng([point[0],point[1]]);_tourSetLines(t);}
    _tourClosePause(t,endMs);try{if(t.wakeLock)t.wakeLock.release();}catch(e){}
    document.getElementById('tripbar').classList.remove('rec','paused');document.getElementById('tripLog').style.display='';document.getElementById('tripStart').textContent='▶ 투어 시작';
    if(t.track.length<2){[t.line,t.planLine,t.posMarker].forEach(function(l){if(l)map.removeLayer(l);});tripBackupClear();toastMsg('GPS 위치가 없어 저장하지 못했어요');return;}
    await openTripSummary(t,endMs,activeSec);
  }finally{_tourStopping=false;}}
function tripStartStop(){if(_tourStopping)return;if(_trk)stopTrip();else openTripStart();}
function _tourSaveTrack(t){return t.track.map(function(p){return[p[0],p[1],p[2]];});}
function _tourPauseSec(pauses){return Math.round((pauses||[]).reduce(function(sum,p){return sum+Math.max(0,Number(p.end)-Number(p.start));},0)/1000);}
function _tourPauseList(pauses){if(!pauses||!pauses.length)return '<div class="tm-note">기록된 휴식 없음</div>';return '<div class="tm-note"><b>휴식 내역</b><ol style="margin:6px 0 0;padding-left:20px">'+pauses.map(function(p){const start=new Date(p.start),end=new Date(p.end),clock=function(d){return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');};return '<li>'+(p.type==='auto'?'자동':'수동')+' · '+clock(start)+'–'+clock(end)+' ('+fmtDur((p.end-p.start)/1000)+')</li>';}).join('')+'</ol></div>';}
async function openTripSummary(t,endMs,activeSec){
  endMs=endMs||Date.now();const saveTrack=_tourSaveTrack(t),a=saveTrack[0],b=saveTrack[saveTrack.length-1],km=_tourMeters(t)/1000,sec=activeSec==null?_tourActiveSec(t,endMs):activeSec,elapsedSec=Math.round((endMs-t.startMs)/1000),restSec=_tourPauseSec(t.pauses),line=t.line;
  try{map.fitBounds(line.getBounds().pad(0.25));}catch(e){}
  document.getElementById('tmBody').innerHTML='<h3>투어 요약</h3><div class="tm-empty">주소 확인 중…</div>'; openTModalRaw();
  let la=null,lo=null; try{ la=await vworldReverse(a[0],a[1]); }catch(e){} try{ lo=await vworldReverse(b[0],b[1]); }catch(e){}
  const launchAddr=(la&&(la.parcel||la.road))||''; const landAddr=(lo&&(lo.parcel||lo.road))||'';
  const title=(shortPlace(launchAddr)||'런칭')+' → '+(shortPlace(landAddr)||'랜딩');
  _pendTrip={track:saveTrack,gpsTrack:t.track,estimatedTrack:[],breaks:t.breaks,startMs:t.startMs,endMs:endMs,durSec:Math.round(sec),pauses:t.pauses,km:km,estimatedKm:0,estimated:false,course:t.course,courseProgress:t.progress||0,
    launch:{lat:a[0],lng:a[1],addr:launchAddr},landing:{lat:b[0],lng:b[1],addr:landAddr},line:t.line,planLine:t.planLine,posMarker:t.posMarker};
  document.getElementById('tmBody').innerHTML='<h3>투어 요약</h3>'
    +'<div class="tm-stat tm-time-stat"><div><b>'+km.toFixed(2)+'</b><span>실측 km</span></div><div><b>'+fmtDur(elapsedSec)+'</b><span>전체 시간</span></div><div><b>'+fmtDur(sec)+'</b><span>활동 시간</span></div><div><b>'+fmtDur(restSec)+'</b><span>휴식 시간</span></div></div>'+_tourPauseList(t.pauses)
    +'<div style="font-size:13px;color:#445"><b>런칭</b> '+pmEsc(launchAddr||'-')+'<br><b>랜딩</b> '+pmEsc(landAddr||'-')+'</div>'+(t.endLocationFallback?'<div class="tm-note">종료 시 GPS를 확인하지 못해 마지막 정상 위치를 도착지로 사용했습니다.</div>':'')
    +'<div class="tm-row"><input id="tmTitle" maxlength="40" value="'+title.replace(/["<>]/g,'')+'"></div>'
    +'<label class="tm-toggle"><input type="checkbox" id="tmShare"> 공유하기 (다른 사용자도 이 경로를 볼 수 있어요)</label>'+(!t.course&&!t.breaks.length?'<label class="tm-toggle"><input type="checkbox" id="tmSaveCourse"> 이 이동 경로를 새 코스로 저장</label>':(!t.course&&t.breaks.length?'<div class="tm-note">GPS가 끊긴 구간이 있어 이 기록은 코스로 저장할 수 없습니다.</div>':''))
    +'<div class="tm-row"><button class="tm-save" id="tmSave">저장</button><button class="tm-btn" id="tmCancel">취소</button><span id="tmMsg" style="font-size:12px;color:#888;margin-left:6px"></span></div>';
  document.getElementById('tmSave').onclick=saveTrip;
  document.getElementById('tmCancel').onclick=function(){if(_pendTrip)[_pendTrip.line,_pendTrip.planLine,_pendTrip.posMarker].forEach(function(l){if(l)map.removeLayer(l);});tripBackupClear();_pendTrip=null;closeTModal();}; }
const TRIP_QUEUE_KEY='mc_trip_queue_v1';
function _tripQueue(){try{const a=JSON.parse(localStorage.getItem(TRIP_QUEUE_KEY)||'[]');return Array.isArray(a)?a:[];}catch(e){return[];}}
function _tripQueueWrite(a){try{localStorage.setItem(TRIP_QUEUE_KEY,JSON.stringify((a||[]).slice(-20)));return true;}catch(e){return false;}}
function _tripClientId(){return Date.now().toString(36)+'_'+Math.random().toString(36).slice(2,10);}
function _tripQueuedItem(title,shared,saveAsCourse,u){const p=_pendTrip,id=_tripClientId();return{uid:String(u.uid),clientId:id,created:Date.now(),saveAsCourse:!!saveAsCourse,trip:{action:'save',clientId:id,title:title,shared:!!shared,start:p.startMs,end:p.endMs,durSec:p.durSec,pauses:p.pauses,track:p.track,breaks:p.breaks,gpsTrack:p.gpsTrack,estimatedTrack:p.estimatedTrack,estimatedKm:p.estimatedKm,estimated:p.estimated,courseId:p.course&&p.course.id||'',courseName:p.course&&p.course.name||'',courseProgress:p.courseProgress,launch:p.launch,landing:p.landing},course:saveAsCourse?{action:'adduser',clientId:id,name:title,color:'#00897b',coords:p.track.map(function(x){return[x[0],x[1]];}),km:p.km}:null,summary:{title:title,start:p.startMs,km:p.km,durSec:p.durSec}};}
async function _sendTripItem(item,u){
  const tb=Object.assign({},item.trip,{id:u.uid,tok:u.tok||'',nick:u.nick||''}),r=await fetch(wapi('/trip'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(tb)});if(!r.ok){const e=new Error('trip '+r.status);e.status=r.status;throw e;}
  if(item.saveAsCourse&&item.course){const cb=Object.assign({},item.course,{id:u.uid,tok:u.tok||'',nick:u.nick||''}),cr=await fetch(wapi('/course'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(cb)});if(!cr.ok){const e=new Error('course '+cr.status);e.status=cr.status;throw e;}bumpCourseVersion();}
}
function _finishTripLocal(){tripBackupClear();if(_pendTrip)[_pendTrip.line,_pendTrip.planLine,_pendTrip.posMarker].forEach(function(l){if(l)map.removeLayer(l);});_pendTrip=null;}
function _queueTrip(item){const q=_tripQueue();if(q.some(function(x){return x.clientId===item.clientId;}))return true;q.push(item);return _tripQueueWrite(q);}
async function flushOfflineTrips(){
  if(!navigator.onLine)return;const u=getUser();if(!u||!u.uid||!u.tok)return;let q=_tripQueue(),changed=false,sent=0;
  for(let i=0;i<q.length;){const item=q[i];if(String(item.uid)!==String(u.uid)){i++;continue;}try{await _sendTripItem(item,u);q.splice(i,1);changed=true;sent++;}catch(e){if(e&&e.status===401)toastMsg('대기 중인 투어 전송에 재로그인이 필요해요');break;}}
  if(changed)_tripQueueWrite(q);if(sent)toastMsg('✅ 오프라인 투어 '+sent+'건 전송 완료');
}
async function saveTrip(){ if(!_pendTrip) return; const u=getUser(); if(!u||!u.uid) return;
  const title=(document.getElementById('tmTitle').value||'카누잉').trim().slice(0,40),shared=document.getElementById('tmShare').checked,saveAsCourse=!!(document.getElementById('tmSaveCourse')&&document.getElementById('tmSaveCourse').checked);
  const item=_tripQueuedItem(title,shared,saveAsCourse,u),msg=document.getElementById('tmMsg');msg.textContent=navigator.onLine?'저장 중…':'휴대폰에 저장 중…';
  try{if(!navigator.onLine)throw new Error('offline');await _sendTripItem(item,u);gaEvent('trip_save',{km:Math.round(_pendTrip.km*10)/10,shared:shared});_finishTripLocal();openTModal('trips');toastMsg(saveAsCourse?'투어 기록과 새 코스를 저장했어요':'투어 기록을 저장했어요');}
  catch(e){if(e&&e.status&&e.status<500){msg.textContent=e.status===401?'재로그인이 필요해요':'저장 실패';return;}if(_queueTrip(item)){_finishTripLocal();closeTModal();gaEvent('trip_queue');toastMsg('📴 휴대폰에 저장됨 · 연결 시 자동 전송');}else msg.textContent='기기 저장공간 부족 — 화면을 닫지 마세요';} }
function openTModalRaw(){ document.getElementById('tmodal').classList.add('open'); }
function closeTModal(){ if(_tourStarting)_tourStartSeq++;document.getElementById('tmodal').classList.remove('open'); }
function tabBar(active){ const tabs=[['trips','내 기록'],['feed','공유된 코스'],['board','랭킹'],['stats','내 통계']];
  return '<div class="tm-tabs">'+tabs.map(function(t){return '<button class="tm-tab'+(t[0]===active?' on':'')+'" onclick="openTModal(\''+t[0]+'\')">'+t[1]+'</button>';}).join('')+'</div>'; }
async function openTModal(tab){ tab=tab||'trips'; openTModalRaw(); const body=document.getElementById('tmBody'); body.innerHTML=tabBar(tab)+'<div class="tm-empty">불러오는 중…</div>';
  try{ if(tab==='trips') await renderTrips(); else if(tab==='feed') await renderFeed(); else if(tab==='board') await renderBoard(); else await renderStats(); }
  catch(e){ body.innerHTML=tabBar(tab)+'<div class="tm-empty">불러오지 못했어요</div>'; } }
function tripItem(x, mine){ const dt=x.start?new Date(x.start):null; const ds=dt?(dt.getMonth()+1)+'/'+dt.getDate():'';
  const course=x.courseName?' · '+pmEsc(x.courseName)+(x.courseProgress!=null?' '+Number(x.courseProgress).toFixed(1)+'%':''):'',estimated=x.estimated?(x.recordVersion===2?' · 추정 구간 별도':' · 이전 추정 기록'):'';
  let h='<div class="tm-item"><div class="ti-main" onclick="viewTrip(\''+x.id+'\')"><div class="ti-t">'+pmEsc(x.title||'투어')+'</div><div class="ti-s">'+ds+' · '+(x.distKm||0).toFixed(2)+'km · 활동 '+fmtDur(x.durSec||0)+(x.restSec?' · 휴식 '+fmtDur(x.restSec):'')+course+estimated+(x.nick?' · '+pmEsc(x.nick):'')+'</div></div>';
  if(mine){ h+='<button class="tm-btn tm-share'+(x.shared?' on':'')+'" onclick="toggleShare(\''+x.id+'\','+(x.shared?'true':'false')+')">'+(x.shared?'공유중':'공유')+'</button><button class="tm-btn del" onclick="deleteTrip(\''+x.id+'\')">삭제</button>'; }
  return h+'</div>'; }
async function renderTrips(){ const u=getUser(),queued=_tripQueue().filter(function(x){return String(x.uid)===String(u.uid);});let list=[];try{const r=await fetch(wapi('/trips?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||'')));if(r.ok)list=await r.json();}catch(e){}
  const qh=queued.map(function(x){const s=x.summary||{};return '<div class="tm-item"><div class="ti-main"><div class="ti-t">📴 '+pmEsc(s.title||'투어')+'</div><div class="ti-s">전송 대기 · '+(Number(s.km)||0).toFixed(2)+'km · '+fmtDur(s.durSec||0)+'</div></div></div>';}).join('');
  document.getElementById('tmBody').innerHTML=tabBar('trips')+qh+(list.length?list.map(function(x){return tripItem(x,true);}).join(''):(queued.length?'':'<div class="tm-empty">아직 기록이 없어요. 하단 ▶ 카누잉 시작!</div>')); }
async function renderFeed(){ const r=await fetch(wapi('/feed')); const list=await r.json();
  document.getElementById('tmBody').innerHTML=tabBar('feed')+(list.length?list.map(function(x){return tripItem(x,false);}).join(''):'<div class="tm-empty">아직 공유된 코스가 없어요</div>'); }
async function renderBoard(){ const u=getUser(); const r=await fetch(wapi('/board?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''))); const list=await r.json();
  document.getElementById('tmBody').innerHTML=tabBar('board')+'<div class="tm-note">통합 베타 이후 실측 GPS 거리만 집계합니다.</div>'+(list.length?list.map(function(x,i){ return '<div class="tm-rank"><span class="rk">'+(i+1)+'</span><div style="flex:1"><b>'+pmEsc(x.nick||'익명')+'</b>'+(x.me?' (나)':'')+'</div><div>'+(x.totalKm||0).toFixed(1)+'km · '+(x.trips||0)+'회</div></div>'; }).join(''):'<div class="tm-empty">아직 실측 기록이 없어요</div>'); }
async function renderStats(){ const u=getUser(); const r=await fetch(wapi('/trips?uid='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''))); const list=await r.json();
  const n=list.length, measured=list.filter(function(x){return x.recordVersion===2||!x.estimated;}),km=measured.reduce(function(s,x){return s+(x.distKm||0);},0),sec=list.reduce(function(s,x){return s+(x.durSec||0);},0);
  document.getElementById('tmBody').innerHTML=tabBar('stats')+'<div class="tm-stat"><div><b>'+n+'</b><span>회</span></div><div><b>'+km.toFixed(1)+'</b><span>실측 km</span></div><div><b>'+(measured.length?(km/measured.length).toFixed(1):'0')+'</b><span>평균 실측 km</span></div></div><div class="tm-empty">총 카누잉 시간 '+fmtDur(sec)+' · 이전 추정 기록은 거리 합계에서 제외</div>'; }
async function viewTrip(id){ const u=getUser(); closeTModal();
  try{ const r=await fetch(wapi('/trip?id='+encodeURIComponent(id)+'&viewer='+encodeURIComponent(u.uid)+'&tok='+encodeURIComponent(u.tok||''))); if(!r.ok){ toastMsg('불러오지 못했어요'); return; }
    const trip=await r.json(); if(_viewLine) map.removeLayer(_viewLine);
    const gps=Array.isArray(trip.gpsTrack)&&trip.gpsTrack.length>=2?trip.gpsTrack:(!trip.estimated&&Array.isArray(trip.track)?trip.track:[]);
    if(gps.length<2){toastMsg('이 기록에는 표시할 GPS 경로가 없어요');return;}
    _viewLine=L.layerGroup().addTo(map);const actual=L.polyline(_tourLineParts(gps,trip.breaks),{interactive:false,color:'#ff3d00',weight:5,opacity:.9}).addTo(_viewLine);
    const a=gps[0], b=gps[gps.length-1];
    L.circleMarker([a[0],a[1]],{radius:7,color:'#fff',weight:2,fillColor:'#2e7d32',fillOpacity:1}).addTo(_viewLine).bindTooltip('런칭');
    L.circleMarker([b[0],b[1]],{radius:7,color:'#fff',weight:2,fillColor:'#c62828',fillOpacity:1}).addTo(_viewLine).bindTooltip('랜딩');
    map.fitBounds(actual.getBounds().pad(0.2));
    const elapsed=trip.start&&trip.end?Math.max(0,Math.round((trip.end-trip.start)/1000)):null;
    const gpsKm=trkMeters(gps,trip.breaks)/1000;
    L.popup({maxWidth:320}).setLatLng([b[0],b[1]]).setContent('<div style="max-height:45vh;overflow-y:auto"><b>'+pmEsc(trip.title||'카누잉')+'</b><br>GPS 경로 '+gpsKm.toFixed(2)+'km<br>'+(elapsed==null?'':'전체 '+fmtDur(elapsed)+' · ')+'활동 '+fmtDur(trip.durSec||0)+(Array.isArray(trip.pauses)?' · 휴식 '+fmtDur(_tourPauseSec(trip.pauses))+_tourPauseList(trip.pauses):'')+'</div>').openOn(map);
    gaEvent('trip_view');
  }catch(e){ toastMsg('오류'); } }
async function toggleShare(id,cur){ const u=getUser();
  try{ const r=await fetch(wapi('/trip'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'share',id:u.uid,tok:u.tok||'',tripId:id,shared:!cur})}); if(r.ok){ gaEvent('trip_share'); renderTrips(); } }catch(e){} }
async function deleteTrip(id){ if(!confirm('이 기록을 삭제할까요?')) return; const u=getUser();
  try{ const r=await fetch(wapi('/trip'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'delete',id:u.uid,tok:u.tok||'',adminKey:adminKey(),tripId:id})}); if(r.ok) renderTrips(); }catch(e){} }
(function(){ const s=document.getElementById('tripStart');if(s)s.onclick=tripStartStop;const p=document.getElementById('tripPause');if(p)p.onclick=tripPauseToggle;const r=document.getElementById('tripRefresh');if(r)r.onclick=function(){refreshTourPosition(false);};const l=document.getElementById('tripLog');if(l)l.onclick=function(){openTModal('trips');};
  setTimeout(flushOfflineTrips,1200);
  const u=getUser(); if(!u||!u.uid) return; let bk=null; try{ bk=JSON.parse(localStorage.getItem('mc_trk')||'null'); }catch(e){}
  if(bk&&bk.track&&bk.track.length>1&&String(bk.uid||'')===String(u.uid)){if(!TOUR_MODE){const b=document.getElementById('tourEntry');if(b)b.innerHTML='🛶 이전 투어 이어가기';return;}setTimeout(function(){
    if(confirm('이전에 종료하지 않은 투어가 있어요. 이어서 기록할까요?\n취소해도 기기 임시 기록은 유지됩니다.'))startTrip(bk);
  },1200); } })();
document.addEventListener('visibilitychange',function(){if(!_trk||document.visibilityState!=='visible')return;if(!_trk.paused)_tourWake(_trk);if(!_trk.paused)refreshTourPosition(true);});
/* /TRIPJS */

// ====== 공지사항 게시판 (관리자 글 + 사용자 답글) ======
const NoticeCtl=L.Control.extend({ options:{position:'topleft'},
  onAdd:function(){ const d=L.DomUtil.create('div','noticebtn'); d.innerHTML='<span class="map-action-icon">📰</span><span class="map-action-label">새소식</span>'; d.title='공지사항과 최근 추가된 곳들';
    L.DomEvent.disableClickPropagation(d); L.DomEvent.on(d,'click',function(e){ L.DomEvent.preventDefault(e); openNotices(); }); return d; } });
map.addControl(new NoticeCtl());
map.addControl(new ObstacleCtl());   // 지형지물(관리자) — 공지 아래
(function(){ const ob=document.getElementById('obsBtnBox'); if(ob&&isAdmin()) ob.style.display='grid'; })();
function napi(){ return WORKER_URL.replace(/\/+$/,'')+'/notices'; }
function closeNotices(){ document.getElementById('noticeModal').classList.remove('open'); }
function _newsTab(kind){
  const recent=kind==='recent';
  document.getElementById('newsNoticeTab').setAttribute('aria-selected',String(!recent));
  document.getElementById('newsRecentTab').setAttribute('aria-selected',String(recent));
  document.getElementById('ntBody').hidden=recent;
  document.getElementById('recentBody').hidden=!recent;
  document.getElementById('noticeModal').classList.add('open');
}
function _recentDate(t){const d=new Date(Number(t));return Number.isNaN(d.getTime())?'':(d.getFullYear()+'. '+(d.getMonth()+1)+'. '+d.getDate()+'.');}
function _recentSection(title,kind,items){
  return '<section class="recent-section"><h4>'+title+'</h4>'+(items.length?items.map(function(item,i){return '<button type="button" class="recent-item" data-kind="'+kind+'" data-index="'+i+'"><span class="recent-item-icon" aria-hidden="true">'+(kind==='course'?'〰':'🛶')+'</span><span class="recent-item-main"><b>'+pmEsc(item.name||'이름 없음')+'</b><small>'+_recentDate(item.t)+(kind==='course'&&item.km?' · '+Number(item.km).toFixed(1)+' km':'')+'</small></span><span aria-hidden="true">›</span></button>';}).join(''):'<div class="recent-empty">표시할 최근 등록 항목이 없습니다.</div>')+'</section>';
}
let _recentAdditions=null,_recentAutoPending=false;
function _recentLocalKey(u){return 'mc_recent_seen_v1_'+String((_appProfile&&_appProfile.memberId)||u.uid).slice(0,40);}
function _recentLocalSeen(u){try{const ids=JSON.parse(localStorage.getItem(_recentLocalKey(u))||'[]');return new Set(Array.isArray(ids)?ids:[]);}catch(e){return new Set();}}
function _recentRemember(u,ids){try{const seen=_recentLocalSeen(u);ids.forEach(function(id){seen.add(id);});localStorage.setItem(_recentLocalKey(u),JSON.stringify([...seen].slice(-1000)));}catch(e){}}
async function openRecentAdditions(auto){
  const u=getUser();if(!u||!u.uid||!u.tok)return;
  const box=document.getElementById('recentBody');
  if(!auto){_newsTab('recent');box.innerHTML='<h3>최근 추가된 곳들</h3><div class="recent-empty">불러오는 중…</div>';}
  try{
    const r=await fetch(fapi('/recent-additions'+(auto?'':'?history=1')),{cache:'no-store',headers:{'X-User-Id':u.uid,'X-Auth-Token':u.tok||''}});
    if(!r.ok)throw new Error('recent-'+r.status);
    const data=await r.json();if(getUser()?.uid!==u.uid)return;
    const seen=_recentLocalSeen(u);
    const courses=(Array.isArray(data.courses)?data.courses:[]).filter(function(item){return !auto||!seen.has('course:'+item.id);});
    const places=(Array.isArray(data.places)?data.places:[]).filter(function(item){return !auto||!seen.has('place:'+item.id);});
    _recentAdditions={course:courses,place:places};
    if(auto){if(!courses.length&&!places.length)return;_newsTab('recent');}
    box.innerHTML='<h3>'+(auto?'새로 추가된 곳들':'최근 등록된 곳들')+'</h3>'+(places.length?_recentSection('🛶 런칭·랜딩지','place',places):'')+(courses.length?_recentSection('〰 코스','course',courses):'')+(!courses.length&&!places.length?'<div class="recent-empty">'+(auto?'새로 추가된 항목이 없습니다.':'최근 등록된 항목이 없습니다.')+'</div>':'');
    const shownIds=auto?[...courses.map(function(item){return 'course:'+item.id;}),...places.map(function(item){return 'place:'+item.id;})].filter(function(id){return !seen.has(id);}):[];
    if(shownIds.length){_recentRemember(u,shownIds);fetch(fapi('/recent-additions'),{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-User-Id':u.uid,'X-Auth-Token':u.tok||''},body:JSON.stringify({ids:shownIds})}).catch(function(){});}
    box.querySelectorAll('[data-kind]').forEach(function(button){button.onclick=function(){
      const item=(_recentAdditions[button.dataset.kind]||[])[Number(button.dataset.index)];if(!item)return;
      const next=new URL(location.href);next.searchParams.delete('place');next.searchParams.delete('course');next.searchParams.delete('detail');
      if(button.dataset.kind==='place')next.searchParams.set('place',item.id);
      else{next.searchParams.set('course',item.id);next.searchParams.set('detail','1');}
      location.assign(next.toString());
    };});
    gaEvent('recent_additions_open',{automatic:auto?1:0,courses:courses.length,places:places.length});
  }catch(e){if(!auto)box.innerHTML='<h3>최근 추가된 곳들</h3><div class="recent-empty">목록을 불러오지 못했습니다. 잠시 후 다시 열어 주세요.</div>';}
}
window.addEventListener('canoemap:channel-welcome-finished',scheduleRecentAdditions);
function scheduleRecentAdditions(){
  if(window.CanoemapChannelWelcome&&CanoemapChannelWelcome.pending())return;
  if(TOUR_MODE||_mapUrlOwnsView()||_recentAutoPending)return;
  const u=getUser();if(!u||!u.uid)return;
  const key='mc_recent_session_'+String((_appProfile&&_appProfile.memberId)||u.uid).slice(0,40);
  try{if(sessionStorage.getItem(key)==='1')return;}catch(e){}
  _recentAutoPending=true;
  setTimeout(function(){_recentAutoPending=false;if(document.getElementById('onboardingTour').classList.contains('open')||document.getElementById('nickModal').classList.contains('open'))return;
    try{sessionStorage.setItem(key,'1');}catch(e){}openRecentAdditions(true);
  },750);
}
function ntDate(t){ try{ const d=new Date(t); return (d.getMonth()+1)+'/'+d.getDate(); }catch(e){ return ''; } }
async function fetchNotices(){ try{ const ctrl=new AbortController(); const tid=setTimeout(function(){ctrl.abort();},3500);
  const r=await fetch(napi(),{signal:ctrl.signal}); clearTimeout(tid); _notices=(await r.json())||[]; }catch(e){ _notices=[]; } return _notices; }
function _noticeSeen(){ try{ return parseInt(localStorage.getItem('mc_notice_seen')||'0',10)||0; }catch(e){ return 0; } }
function noticeUnread(){ const s=_noticeSeen(); return (_notices||[]).filter(function(n){ return Number(n.id)>s; }).length; }
function updateNoticeBadge(){ const b=document.querySelector('.noticebtn'); if(!b) return; const c=noticeUnread();
  let dot=b.querySelector('.nt-badge'); if(c>0){ if(!dot){ dot=document.createElement('span'); dot.className='nt-badge'; b.appendChild(dot); } dot.textContent=c>9?'9+':String(c); } else if(dot){ dot.remove(); } }
function markNoticesSeen(){ const top=(_notices||[]).reduce(function(m,n){ return Math.max(m,Number(n.id)||0); },0);
  try{ localStorage.setItem('mc_notice_seen',String(top)); }catch(e){} updateNoticeBadge(); }
async function openNotices(){
  _newsTab('notice');
  document.getElementById('ntBody').innerHTML='<h3>📢 공지사항</h3>'+CanoemapChannel.subscribeCard()+'<div class="tm-empty">불러오는 중…</div>';
  gaEvent('notice_open');
  try{ const r=await fetch(napi()); _notices=(await r.json())||[]; renderNotices(_notices); markNoticesSeen(); }
  catch(e){ document.getElementById('ntBody').innerHTML='<h3>📢 공지사항</h3>'+CanoemapChannel.subscribeCard()+'<div class="tm-empty">불러오지 못했어요</div>'; }
}
let _editingNotice=null;
function renderNotices(list){
  let h='<h3>📢 공지사항</h3>'+CanoemapChannel.subscribeCard();
  if(isAdmin())h+='<p><a class="channel-action" href="/admin/?tab=messages" target="_blank" rel="noopener noreferrer">카카오톡 발송 준비 ↗</a></p>';
  if(isAdmin()){
    const ed=_editingNotice?(list||[]).find(function(n){return String(n.id)===String(_editingNotice);}):null;
    const tv=ed?pmEsc(ed.title||'').replace(/"/g,'&quot;'):'';
    const bv=ed?pmEsc(ed.body||''):'';
    h+='<div class="nt-write"><input id="ntTitle" placeholder="공지 제목" maxlength="80" value="'+tv+'"><textarea id="ntBodyIn" rows="2" placeholder="공지 내용" maxlength="2000">'+bv+'</textarea>'
      +'<div class="nt-wbtns"><button class="sg-submit" onclick="postNotice()">'+(ed?'수정 완료':'공지 등록')+'</button>'
      +(ed?'<button class="nt-cancel" onclick="cancelEditNotice()">취소</button>':'')+'</div></div>';
  }
  if(!list||!list.length){ h+='<div class="tm-empty">아직 공지가 없어요</div>'; }
  else h+=list.map(function(n){
    const rep=(n.replies||[]).map(function(r){ const rdel=isAdmin()?' <a class="nt-reply-del" onclick="deleteReply(\''+n.id+'\',\''+r.t+'\')">삭제</a>':''; return '<div class="nt-reply"><b>'+pmEsc(r.nick||'익명')+'</b> '+linkify(r.text)+rdel+'</div>'; }).join('');
    const adm=isAdmin()?' <a class="nt-edit" onclick="editNoticeStart(\''+n.id+'\')">수정</a> <a class="nt-del" onclick="deleteNotice(\''+n.id+'\')">삭제</a>':'';
    return '<div class="nt-item"><div class="nt-h"><b>'+pmEsc(n.title||'(제목없음)')+'</b><span class="nt-date">'+ntDate(n.t)+(n.edited?' (수정됨)':'')+adm+'</span></div>'
      +'<div class="nt-body">'+linkify(n.body||'')+'</div>'
      +(rep?'<div class="nt-replies">'+rep+'</div>':'')
      +'<div class="nt-replyform"><input class="ntReplyIn" data-nid="'+n.id+'" placeholder="답글 달기" maxlength="300"><button class="nt-reply-btn" data-nid="'+n.id+'">답글</button></div></div>';
  }).join('');
  document.getElementById('ntBody').innerHTML=h;
  Array.prototype.forEach.call(document.querySelectorAll('.nt-reply-btn'), function(btn){ btn.onclick=function(){ const nid=btn.getAttribute('data-nid'); const inp=document.querySelector('.ntReplyIn[data-nid="'+nid+'"]'); replyNotice(nid, inp?inp.value:''); }; });
}
function editNoticeStart(id){ _editingNotice=id; renderNotices(_notices); try{ document.querySelector('#noticeModal .pmodal').scrollTop=0; }catch(e){} const t=document.getElementById('ntTitle'); if(t) t.focus(); }
function cancelEditNotice(){ _editingNotice=null; renderNotices(_notices); }
async function postNotice(){ if(!isAdmin()) return;
  const t=(document.getElementById('ntTitle').value||'').trim(), bd=(document.getElementById('ntBodyIn').value||'').trim();
  if(!t&&!bd){ return; }
  const body={action:_editingNotice?'edit':'post',adminKey:adminKey(),title:t,body:bd}; if(_editingNotice) body.noticeId=_editingNotice;
  try{ const r=await fetch(napi(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.ok){ gaEvent(_editingNotice?'notice_edit':'notice_post'); _editingNotice=null; openNotices(); } else alert('실패(권한 확인)'); }catch(e){ alert('오류'); } }
async function replyNotice(nid, text){ const u=getUser(); if(!u||!u.uid) return; text=(text||'').trim(); if(!text) return;
  try{ const r=await fetch(napi(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'reply',id:u.uid,nick:u.nick||'',noticeId:nid,text:text})});
    if(r.ok){ gaEvent('notice_reply'); openNotices(); } else alert('답글 실패'); }catch(e){ alert('오류'); } }
async function deleteNotice(nid){ if(!isAdmin()) return; if(!confirm('이 공지를 삭제할까요?')) return;
  try{ const r=await fetch(napi(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'delete',adminKey:adminKey(),noticeId:nid})});
    if(r.ok) openNotices(); }catch(e){} }
async function deleteReply(nid, rt){ if(!isAdmin()) return; if(!confirm('이 답글을 삭제할까요?')) return;
  try{ const r=await fetch(napi(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'replyDelete',adminKey:adminKey(),noticeId:nid,replyT:rt})});
    if(r.ok){ gaEvent('notice_reply_del'); openNotices(); } else alert('실패(권한 확인)'); }catch(e){ alert('오류'); } }

// ---- 코스 주변 오프라인 팩(PWA + IndexedDB + CacheStorage) ----
const OFFLINE_DB='mycanoe-offline-v1',OFFLINE_STORE='packs',OFFLINE_KEY='active',OFFLINE_CACHE_LEGACY='mycanoe-offline-pack-v1',OFFLINE_CACHE_PREFIX='mycanoe-offline-pack-v2-';
function _offlineDb(){return new Promise(function(resolve,reject){if(!('indexedDB'in window)){reject(new Error('indexeddb'));return;}const q=indexedDB.open(OFFLINE_DB,1);q.onupgradeneeded=function(){if(!q.result.objectStoreNames.contains(OFFLINE_STORE))q.result.createObjectStore(OFFLINE_STORE);};q.onsuccess=function(){resolve(q.result);};q.onerror=function(){reject(q.error);};});}
async function _offlineRead(){const db=await _offlineDb();return new Promise(function(resolve,reject){const q=db.transaction(OFFLINE_STORE,'readonly').objectStore(OFFLINE_STORE).get(OFFLINE_KEY);q.onsuccess=function(){resolve(q.result||null);db.close();};q.onerror=function(){reject(q.error);db.close();};});}
async function _offlineWrite(pack){const db=await _offlineDb();return new Promise(function(resolve,reject){const tx=db.transaction(OFFLINE_STORE,'readwrite');tx.objectStore(OFFLINE_STORE).put(pack,OFFLINE_KEY);tx.oncomplete=function(){resolve();db.close();};tx.onerror=function(){reject(tx.error);db.close();};});}
async function _offlineRemove(){const db=await _offlineDb();return new Promise(function(resolve,reject){const tx=db.transaction(OFFLINE_STORE,'readwrite');tx.objectStore(OFFLINE_STORE).delete(OFFLINE_KEY);tx.oncomplete=function(){resolve();db.close();};tx.onerror=function(){reject(tx.error);db.close();};});}
function _offInside(lat,lng,b){return isFinite(lat)&&isFinite(lng)&&lat>=b.s&&lat<=b.n&&lng>=b.w&&lng<=b.e;}
function _offBounds(course){
  let bb=null;if(course&&Array.isArray(course.coords)&&course.coords.length>1)try{bb=L.latLngBounds(course.coords);}catch(e){}
  if(!bb||!bb.isValid())bb=map.getBounds();const c=bb.getCenter(),latPad=Math.max(.022,(bb.getNorth()-bb.getSouth())*.18),lngPad=Math.max(.027/Math.max(.35,Math.cos(c.lat*Math.PI/180)),(bb.getEast()-bb.getWest())*.18);
  return {s:Math.max(32,bb.getSouth()-latPad),w:Math.max(123,bb.getWest()-lngPad),n:Math.min(40,bb.getNorth()+latPad),e:Math.min(132,bb.getEast()+lngPad)};
}
function _offTilePoint(lat,lng,z){const n=Math.pow(2,z),clat=Math.max(-85.0511,Math.min(85.0511,+lat));return{x:(+lng+180)/360*n,y:(1-Math.asinh(Math.tan(clat*Math.PI/180))/Math.PI)/2*n};}
function _offTileLevel(course,b,z){
  const n=Math.pow(2,z),tiles=new Set();function add(x,y){x=Math.floor(x);y=Math.floor(y);if(x>=0&&x<n&&y>=0&&y<n)tiles.add(x+'/'+y);}
  if(course&&course.coords&&course.coords.length>1){
    const core=new Set(),coords=course.coords;for(let i=1;i<coords.length;i++){const a=_offTilePoint(coords[i-1][0],coords[i-1][1],z),q=_offTilePoint(coords[i][0],coords[i][1],z),steps=Math.max(1,Math.ceil(Math.max(Math.abs(q.x-a.x),Math.abs(q.y-a.y))*2));for(let j=0;j<=steps;j++){const t=j/steps;core.add(Math.floor(a.x+(q.x-a.x)*t)+'/'+Math.floor(a.y+(q.y-a.y)*t));}}
    const mid=(b.s+b.n)/2,tileKm=Math.max(.1,40075*Math.cos(mid*Math.PI/180)/n),radius=Math.max(1,Math.ceil(OFFLINE_SAT_BUFFER_KM/tileKm));core.forEach(function(key){const p=key.split('/').map(Number);for(let dx=-radius;dx<=radius;dx++)for(let dy=-radius;dy<=radius;dy++)add(p[0]+dx,p[1]+dy);});
  }else{
    const nw=_offTilePoint(b.n,b.w,z),se=_offTilePoint(b.s,b.e,z);for(let x=Math.floor(nw.x);x<=Math.floor(se.x);x++)for(let y=Math.floor(nw.y);y<=Math.floor(se.y);y++)add(x,y);
  }
  return Array.from(tiles).map(function(key){const p=key.split('/');return{z:z,x:+p[0],y:+p[1],url:OFFLINE_ESRI_TEMPLATE.replace('{z}',z).replace('{x}',p[0]).replace('{y}',p[1])};});
}
function _offSatellitePlan(course,b){
  const levels=[],tiles=[];for(let z=OFFLINE_SAT_MIN_ZOOM;z<=OFFLINE_SAT_TARGET_ZOOM;z++){const level=_offTileLevel(course,b,z);if(tiles.length+level.length>OFFLINE_SAT_MAX_TILES)break;Array.prototype.push.apply(tiles,level);levels.push(z);}
  return{tiles:tiles,minZoom:levels[0]||OFFLINE_SAT_MIN_ZOOM,maxZoom:levels[levels.length-1]||OFFLINE_SAT_MIN_ZOOM,estimatedBytes:tiles.length*45*1024};
}
function _offSize(n){n=Math.max(0,Number(n)||0);return n>=1048576?(n/1048576).toFixed(n>=10485760?0:1)+'MB':Math.max(1,Math.round(n/1024))+'KB';}
async function _offCacheEsri(cache,plan){
  let next=0,done=0,bytes=0;async function worker(){while(next<plan.tiles.length){const tile=plan.tiles[next++],r=await fetch(tile.url,{mode:'cors',cache:'reload'});if(!r.ok)throw new Error('esri '+r.status);const copy=r.clone();await cache.put(tile.url,r);bytes+=(await copy.blob()).size;done++;_offProgress(48+Math.round(done/plan.tiles.length*47),'Esri 위성영상 저장 중… '+done+'/'+plan.tiles.length+' · '+_offSize(bytes));}}
  await Promise.all(Array.from({length:Math.min(6,plan.tiles.length)},worker));return bytes;
}
async function _offDeletePackCaches(except){if(!('caches'in window))return;const names=await caches.keys();await Promise.all(names.filter(function(name){return(name===OFFLINE_CACHE_LEGACY||name.indexOf(OFFLINE_CACHE_PREFIX)===0)&&name!==except;}).map(function(name){return caches.delete(name);}));}
function _offClipOne(line,b){const out=[];let part=[];for(let i=1;i<(line||[]).length;i++){const a=line[i-1],z=line[i];if(!a||!z)continue;const hit=Math.max(a[0],z[0])>=b.w&&Math.min(a[0],z[0])<=b.e&&Math.max(a[1],z[1])>=b.s&&Math.min(a[1],z[1])<=b.n;if(hit){if(!part.length)part.push(a);part.push(z);}else if(part.length){if(part.length>1)out.push(part);part=[];}}if(part.length>1)out.push(part);return out;}
function _offClip(fc,b){const features=[];(fc&&fc.features||[]).forEach(function(f){const g=f.geometry||{},lines=g.type==='LineString'?[g.coordinates]:(g.type==='MultiLineString'?g.coordinates:[]),parts=[];lines.forEach(function(line){Array.prototype.push.apply(parts,_offClipOne(line,b));});if(parts.length)features.push({type:'Feature',properties:f.properties||{},geometry:{type:'MultiLineString',coordinates:parts}});});return {type:'FeatureCollection',features:features};}
function _offCourse(){
  const focus=String(_courseFocusId||''),c=focus?(focus.charAt(0)==='k'?_kvCourses[focus.slice(1)]:_courseByCid[focus]):null;
  return (c&&c.coords&&c.coords.length>1)?c:((_offlineCandidate&&_offlineCandidate.coords&&_offlineCandidate.coords.length>1)?_offlineCandidate:null);
}
function _offCourseCopy(c){return c?{id:c.id,static:!!c.static,name:String(c.name||'코스').slice(0,100),km:Number(c.km)||0,color:validCourseColor(c.color),coords:c.coords.slice(0,10000).map(function(p){return[+p[0],+p[1]];})}:null;}
function _offDate(ms){const d=new Date(ms);return d.getFullYear()+'. '+(d.getMonth()+1)+'. '+d.getDate()+'. '+('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2);}
function _offProgress(n,text){const p=document.getElementById('offlineProgress'),i=p&&p.querySelector('i'),s=document.getElementById('offlineStatus');if(p)p.classList.toggle('on',n<100);if(i)i.style.width=Math.max(0,Math.min(100,n))+'%';if(s&&text)s.innerHTML='<b>'+pmEsc(text)+'</b><small>저장이 끝날 때까지 이 화면을 유지하세요.</small>';}
function _offlineStatus(){
  const s=document.getElementById('offlineStatus'),sv=document.getElementById('offlineSave'),us=document.getElementById('offlineUse'),del=document.getElementById('offlineDelete');if(!s)return;
  sv.disabled=_offlineBusy||!navigator.onLine;us.disabled=!_offlinePack;del.disabled=!_offlinePack;
  sv.textContent=_offlinePack?'저장본 업데이트':'현재 화면 저장';
  if(_offlineBusy)return;
  if(_offlinePack){const sat=_offlinePack.satellite,scope=_offlinePack.course?('코스 · '+_offlinePack.course.name):'현재 지도 영역',satText=sat&&sat.tiles?('Esri 위성 '+sat.tiles.toLocaleString()+'장(z'+sat.minZoom+'–'+sat.maxZoom+') · 총 약 '+_offSize((_offlinePack.bytes||0)+(sat.bytes||0))):('간이 배경 약 '+_offSize(_offlinePack.bytes||0));s.innerHTML='<b>✅ '+pmEsc(scope)+' 저장됨</b><small>'+_offDate(_offlinePack.savedAt)+' · '+satText+' · 하천 '+(_offlinePack.rivers.features||[]).length+'개 · 도로 '+(_offlinePack.roads.features||[]).length+'개 + 안전자료</small>';}
  else s.innerHTML='<b>저장된 오프라인 지도가 없습니다</b><small>통신이 될 때 코스 또는 현재 화면을 저장하세요.</small>';
}
function openOfflineModal(course){if(course&&course.coords&&course.coords.length>1)_offlineCandidate=course;document.getElementById('offlineModal').classList.add('open');_offlineStatus();gaEvent('offline_open');}
function closeOfflineModal(){document.getElementById('offlineModal').classList.remove('open');}
function _offSanitizePlaces(b,u){if(!u||!u.uid)return[];return (_kvPlaces||[]).filter(function(x){return _offInside(+x.lat,+x.lng,b);}).slice(0,1000).map(function(x){const cat=x.cat==='명소'?'spot':(x.cat==='런칭/랜딩 후보지'?'candidate':'canoe');return{id:String(x.id||''),name:String(x.name||'').slice(0,80),memo:String(x.memo||'').slice(0,500),lat:+x.lat,lng:+x.lng,cat:cat,rv:!!x.rv};});}
function _offSanitizeObstacles(b){return Object.keys(_obstacles||{}).map(function(k){return _obstacles[k];}).filter(function(x){return x&&!x.del&&_offInside(+x.lat,+x.lng,b);}).slice(0,1000).map(function(x){return{id:String(x.id||''),lat:+x.lat,lng:+x.lng,type:String(x.type||'보'),note:String(x.note||'').slice(0,200),name:String(x.name||'').slice(0,60),kakaoUrl:String(x.kakaoUrl||'').slice(0,500),kakaoPlaceName:String(x.kakaoPlaceName||'').slice(0,80),kakaoMatchDistance:Number(x.kakaoMatchDistance)||0};});}
async function saveOfflinePack(){
  if(_offlineBusy)return;if(!navigator.onLine||_offlineDetected){_offToast('온라인 상태에서 저장해 주세요');return;}if(!('caches'in window)||!('indexedDB'in window)){_offToast('이 브라우저는 오프라인 저장을 지원하지 않아요');return;}
  const course=_offCourse(),b=_offBounds(course),satPlan=_offSatellitePlan(course,b),cacheName=OFFLINE_CACHE_PREFIX+Date.now(),urls=[['protect','./protect_polygons.geojson?v='+DATAVER.protect],['wlz','./wlz.geojson?v='+DATAVER.wlz],['waterplay','./waterplay.geojson?v='+DATAVER.waterplay],['rivers','./rivers.geojson?v='+DATAVER.rivers],['owol','./owol_waterways_v2.json?v='+DATAVER.owol],['soyang','./soyang_water.geojson?v='+DATAVER.soyang],['chungju','./chungju_water.geojson?v='+DATAVER.chungju],['roads','./roads.geojson?v='+DATAVER.roads]];_offlineBusy=true;_offlineStatus();_offProgress(5,'Esri 위성 '+satPlan.tiles.length+'장 준비 · 예상 '+_offSize(satPlan.estimatedBytes));
  try{
    const cache=await caches.open(cacheName),data={};let done=0;
    await Promise.all(urls.map(async function(row){const r=await fetch(row[1],{cache:'reload'});if(!r.ok)throw new Error(row[0]+' '+r.status);if(row[0]!=='rivers'&&row[0]!=='roads')await cache.put(row[1],r.clone());data[row[0]]=await r.json();done++;_offProgress(8+done*8,'지도·안전자료 저장 중… '+done+'/'+urls.length);}));
    const satBytes=await _offCacheEsri(cache,satPlan),u=getUser()||{},pack={version:2,savedAt:Date.now(),cacheName:cacheName,uid:String(u.uid||''),bounds:b,course:_offCourseCopy(course),satellite:{provider:'Esri World Imagery',tiles:satPlan.tiles.length,minZoom:satPlan.minZoom,maxZoom:satPlan.maxZoom,bytes:satBytes},rivers:_offClip(data.rivers,b),roads:_offClip(data.roads,b),places:_offSanitizePlaces(b,u),obstacles:_offSanitizeObstacles(b)};pack.bytes=new Blob([JSON.stringify(pack)]).size;_offProgress(97,'오프라인 지도 구성 중…');
    await _offlineWrite(pack);await _offDeletePackCaches(cacheName);_offlinePack=pack;_renderOfflinePack(pack);if(navigator.storage&&navigator.storage.persist)try{await navigator.storage.persist();}catch(e){}_offProgress(100,'저장 완료');_offlineStatus();useOfflineMap(true);gaEvent('offline_save',{course:course?1:0,satellite:1,tiles:satPlan.tiles.length});_offToast('✅ Esri 위성 오프라인 지도 저장 완료');
  }catch(e){await caches.delete(cacheName);const s=document.getElementById('offlineStatus');if(s)s.innerHTML='<b>저장하지 못했습니다</b><small>통신 상태와 기기 저장공간을 확인한 뒤 다시 시도하세요. 기존 저장본은 유지됩니다.</small>';_offToast('오프라인 지도 저장 실패');}
  finally{_offlineBusy=false;_offlineStatus();}
}
function _renderOfflinePack(pack){
  offlineBase.clearLayers();if(!pack)return;const sat=pack.satellite;if(sat&&sat.tiles)L.tileLayer(OFFLINE_ESRI_TEMPLATE,{bounds:[[pack.bounds.s,pack.bounds.w],[pack.bounds.n,pack.bounds.e]],minNativeZoom:sat.minZoom,maxNativeZoom:sat.maxZoom,maxZoom:19,crossOrigin:true,attribution:'Imagery &copy; Esri'}).addTo(offlineBase);L.rectangle([[pack.bounds.s,pack.bounds.w],[pack.bounds.n,pack.bounds.e]],{pane:'offlineBasePane',stroke:!!sat,color:'#00a2b8',weight:2,dashArray:'6 5',fill:true,fillColor:'#f4f2eb',fillOpacity:sat?0:1,interactive:false}).addTo(offlineBase);
  L.geoJSON(pack.roads,{pane:'offlineBasePane',interactive:false,style:function(f){const k=(f.properties||{}).kind;return{color:k==='expressway'?'#8d8277':(k==='national'?'#aaa096':'#c2bab2'),weight:k==='expressway'?3:(k==='national'?2:1.2),opacity:.9};}}).addTo(offlineBase);
  L.geoJSON(pack.rivers,{pane:'offlineBasePane',interactive:false,style:function(f){return{color:RIVER_SKY_COLOR,weight:(f.properties||{}).kind==='river'?5:3,opacity:(f.properties||{}).kind==='river'?.96:.86};}}).addTo(offlineBase);
}
function _restoreOfflinePrivate(pack){
  const u=getUser()||{};if(pack.uid&&String(pack.uid)===String(u.uid||''))(pack.places||[]).forEach(function(x){if(!_placeMarkerById[String(x.id)])_upsertSecurePlace(x);});
  (pack.obstacles||[]).forEach(function(x){if(!_obstacles[String(x.id)])renderObstacle(x);});
  const c=pack.course;if(c&&!c.static&&c.coords&&c.coords.length>1&&!_kvCourses[String(c.id)])renderKVCourse(c);
  if(c&&String(_courseFocusId||'')===('k'+c.id)){hideGate();_showCourseFocusBar(c.name);_courseFocusFound=true;_applyCourseFocus();_fitAndPop(c.coords,c.name,c.km);}
}
function useOfflineMap(silent){if(!_offlinePack){if(!silent)_offToast('먼저 오프라인 지도를 저장하세요');return;}[baseOSM,baseSat].forEach(function(l){if(map.hasLayer(l))map.removeLayer(l);});if(!map.hasLayer(offlineBase))offlineBase.addTo(map);map.setMaxZoom(19);try{localStorage.setItem('mc_basemap','오프라인 지도');}catch(e){}if(_layerControl&&_layerControl._update)_layerControl._update();_syncSatToggle();_offlineNetworkUi();if(!silent)_offToast(_offlinePack.satellite?'Esri 위성 오프라인 지도로 전환했어요':'오프라인 간이 지도로 전환했어요');}
async function deleteOfflinePack(){if(!_offlinePack)return;if(!confirm('기기에 저장된 오프라인 지도를 삭제할까요?'))return;await _offlineRemove();await _offDeletePackCaches('');_offlinePack=null;offlineBase.clearLayers();if(map.hasLayer(offlineBase)){map.removeLayer(offlineBase);baseOSM.addTo(map);}try{localStorage.setItem('mc_basemap','일반지도');}catch(e){}_offlineStatus();_offlineNetworkUi();_offToast('오프라인 저장본을 삭제했어요');}
function _offlineNetworkUi(forced){if(typeof forced==='boolean')_offlineDetected=forced;const b=document.getElementById('offlineBanner'),off=_offlineDetected||!navigator.onLine,using=!!(_offlinePack&&map.hasLayer(offlineBase));if(!b)return;if(!off&&!using){b.className='offline-banner';b.textContent='';return;}b.className='offline-banner on'+(_offlinePack?'':' warn');b.textContent=_offlinePack?(off?'📴 오프라인 지도 사용 중':'📥 오프라인 지도 사용 중'):'⚠️ 오프라인 지도 미저장';if(off&&_offlinePack&&!using)useOfflineMap(true);}
async function _offlineProbe(){if(!navigator.onLine)return true;try{const ctl=new AbortController(),tm=setTimeout(function(){ctl.abort();},3500),r=await fetch('./health.txt?t='+Date.now(),{cache:'no-store',signal:ctl.signal});clearTimeout(tm);return !r.ok||(await r.text()).trim()!=='ok';}catch(e){return true;}}
async function _offlineInit(){
  try{_offlinePack=await _offlineRead();if(_offlinePack){_renderOfflinePack(_offlinePack);_restoreOfflinePrivate(_offlinePack);let saved='';try{saved=localStorage.getItem('mc_basemap')||'';}catch(e){}if(!navigator.onLine||saved==='오프라인 지도')useOfflineMap(true);}}catch(e){}_offlineDetected=await _offlineProbe();if(_offlineDetected&&_offlinePack)useOfflineMap(true);_offlineReady=true;if(!map.hasLayer(baseOSM)&&!map.hasLayer(baseSat)&&!map.hasLayer(offlineBase))baseOSM.addTo(map);_offlineStatus();_offlineNetworkUi();
  if('serviceWorker'in navigator&&(location.protocol==='https:'||location.hostname==='localhost'||location.hostname==='127.0.0.1'))navigator.serviceWorker.register('./service-worker.js').catch(function(){});
}
window.addEventListener('online',function(){_offlineNetworkUi(false);if(typeof flushOfflineTrips==='function')flushOfflineTrips();});window.addEventListener('offline',function(){_offlineNetworkUi(true);});setTimeout(_offlineInit,0);

// ---- 범례는 레이어 패널에 통합됨(위 _layerControl) ----
map.addControl(new AdminCtl());   // 관리자 인증 뒤에만 접속기록·회원관리 표시

// PC 지도 B안: 검색·코스 목록·선택 상세를 한쪽에 모으고 기존 지도 컨트롤은 재사용한다.
function _pcDockIsActive(){return document.documentElement.classList.contains('pc-dock-ready');}
function _pcDockExpeditionChoices(){
  const preferred=new Map();
  _staticExpeditionCids.forEach(function(cid){if(!_hiddenStaticCids.has(String(cid)))preferred.set(Number(cid),'c'+cid);});
  Object.keys(_kvCourses).sort(function(a,b){return Number(a)-Number(b);}).forEach(function(id){
    const c=_kvCourses[id],round=expeditionNumber(c,'k'+id);
    if(round&&Array.isArray(c.coords)&&c.coords.length>1)preferred.set(round,'k'+id);
  });
  return preferred;
}
function _pcDockEntries(){
  const list=[],admin=isAdmin(),preferred=_pcDockExpeditionChoices();
  COURSES.features.forEach(function(f){
    const p=f.properties||{},cid=String(p.cid==null?'':p.cid),c=_courseByCid[cid];
    if(!cid||!c||_hiddenStaticCids.has(cid)||(!admin&&!['엑스페디션','번버리Pick'].includes(courseSubcat(c.name))))return;
    if(_staticExpeditionCids.has(cid)&&preferred.get(Number(cid))!=='c'+cid)return;
    list.push({key:'c'+cid,course:c,source:'운영 코스',rank:1});
  });
  Object.keys(_kvCourses).forEach(function(id){
    const c=_kvCourses[id];if(!c||!Array.isArray(c.coords)||c.coords.length<2)return;
    const round=expeditionNumber(c,'k'+id);if(round&&preferred.get(round)!=='k'+id)return;
    list.push({key:'k'+id,course:c,source:_isCourseOwner(c)?'내 코스':'공개 코스',rank:_isCourseOwner(c)?0:2});
  });
  return list.sort(function(a,b){return a.rank-b.rank||String(a.course.name||'').localeCompare(String(b.course.name||''),'ko');});
}
function _pcDockRender(){
  const listEl=document.getElementById('pcCourseList'),detail=document.getElementById('pcCourseDetail');if(!listEl||!detail)return;
  const entries=_pcDockEntries(),hasBeginner=entries.some(function(e){return courseSubcat(e.course.name)==='초심자코스';}),hasBunbury=entries.some(function(e){return courseSubcat(e.course.name)==='번버리Pick';});
  const beginnerButton=document.querySelector('#pcDock [data-filter="beginner"]');if(beginnerButton)beginnerButton.hidden=!hasBeginner;
  const bunburyButton=document.querySelector('#pcDock [data-filter="bunbury"]');if(bunburyButton)bunburyButton.hidden=!hasBunbury;
  if((_pcDockFilter==='beginner'&&!hasBeginner)||(_pcDockFilter==='bunbury'&&!hasBunbury)){_pcDockFilter='all';document.querySelectorAll('#pcDock [data-filter]').forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.filter==='all'));});}
  const visible=entries.filter(function(e){const cat=courseSubcat(e.course.name);return _pcDockFilter==='all'||(_pcDockFilter==='expedition'&&cat==='엑스페디션')||(_pcDockFilter==='bunbury'&&cat==='번버리Pick')||(_pcDockFilter==='beginner'&&cat==='초심자코스');});
  listEl.innerHTML=visible.length?visible.map(function(e){const character=courseCharacterText(e.course);return '<button class="pc-course-item" type="button" data-course="'+e.key+'" aria-current="'+(e.key===_pcDockSelected?'true':'false')+'"><b>'+courseWaterIcon(e.course)+pmEsc(e.course.name||'코스')+'</b><small>'+(character?pmEsc(character)+' · ':'')+pmEsc(e.source)+(e.course.km?' · '+Number(e.course.km).toFixed(2)+' km':'')+'</small></button>';}).join(''):'<div class="pc-course-empty">표시할 코스가 없습니다.</div>';
  const selected=entries.find(function(e){return e.key===_pcDockSelected;});
  if(!selected){detail.innerHTML='<div class="pc-detail-label">선택한 코스</div><strong>코스를 선택해 주세요</strong>';return;}
  const c=selected.course;
  const character=courseCharacterText(c);
  detail.innerHTML='<div class="pc-detail-label">선택한 코스 · '+pmEsc(selected.source)+'</div><strong>'+courseWaterIcon(c)+pmEsc(c.name||'코스')+'</strong>'+(character?'<div class="course-character-meta">'+pmEsc(character)+'</div>':'')+(c.km?'<div class="pc-detail-km">'+Number(c.km).toFixed(2)+' km</div>':'')+'<div class="pc-detail-actions"><button type="button" data-action="detail">전체 상세</button><button type="button" data-action="share">공유</button></div>';
}
function _pcDockScheduleRender(){if(_pcDockTimer)return;_pcDockTimer=setTimeout(function(){_pcDockTimer=0;_pcDockRender();},0);}
function _pcDockSelect(key,fit){
  const entry=_pcDockEntries().find(function(e){return e.key===String(key);});if(!entry)return false;
  if(document.documentElement.classList.contains('pc-dock-collapsed'))_pcDockSetCollapsed(false,true);
  _pcDockSelected=entry.key;_applyCourseFocus();_pcDockRender();
  if(fit&&entry.course.coords&&entry.course.coords.length>1){map.closePopup();map.fitBounds(L.latLngBounds(entry.course.coords).pad(.13),{maxZoom:15});}
  return true;
}
function _pcDockSetCollapsed(collapsed,persist){
  const value=!!collapsed,root=document.documentElement,button=document.getElementById('pcDockToggle');
  root.classList.toggle('pc-dock-collapsed',value);
  button.setAttribute('aria-expanded',String(!value));
  button.setAttribute('aria-label',value?'코스 패널 펼치기':'코스 패널 접기');
  button.textContent=value?'▶ 코스':'◀ 코스';
  if(persist){try{localStorage.setItem('mc_pc_dock_collapsed_v1',value?'1':'0');}catch(e){}}
  if(_pcDockIsActive())requestAnimationFrame(function(){map.invalidateSize({pan:false});});
}
function _pcDockMove(el,target){if(!el||!target)return;_pcDockOriginal.push({el:el,parent:el.parentNode,next:el.nextSibling});target.appendChild(el);}
function _pcDockLayout(){
  const active=window.matchMedia('(min-width:1024px)').matches&&!TOUR_MODE;
  if(active===_pcDockIsActive())return;
  if(active){
    _pcDockMove(document.querySelector('.search'),document.getElementById('pcSearchSlot'));
    _pcDockMove(document.getElementById('tourEntry'),document.getElementById('pcTourSlot'));
    _pcDockMove(document.getElementById('openChatCtl'),document.getElementById('pcLinksSlot'));
    _pcDockMove(document.getElementById('authbox'),document.getElementById('pcAuthSlot'));
    _pcDockMove(document.getElementById('measBtnBox'),document.getElementById('pcMeasureSlot'));
    _pcDockMove(document.getElementById('measModeBtn'),document.getElementById('pcMeasureSlot'));
    document.documentElement.classList.add('pc-dock-ready');
    let collapsed=false;try{collapsed=localStorage.getItem('mc_pc_dock_collapsed_v1')==='1';}catch(e){}
    _pcDockSetCollapsed(collapsed,false);
    if(_courseFocusId)_pcDockSelected=(_courseFocusId.charAt(0)==='k'?'k':'c')+(_courseFocusId.charAt(0)==='k'?_courseFocusId.slice(1):_courseFocusId);
    _pcDockRender();
  }else{
    document.documentElement.classList.remove('pc-dock-ready');
    _pcDockOriginal.splice(0).forEach(function(x){if(x.parent)x.parent.insertBefore(x.el,x.next&&x.next.parentNode===x.parent?x.next:null);});
  }
  requestAnimationFrame(function(){map.invalidateSize({pan:false});});
}
document.getElementById('pcDockToggle').addEventListener('click',function(){_pcDockSetCollapsed(!document.documentElement.classList.contains('pc-dock-collapsed'),true);});
document.getElementById('pcDockClose').addEventListener('click',function(){_pcDockSetCollapsed(true,true);});
document.getElementById('pcDock').addEventListener('click',function(e){
  const filter=e.target.closest('[data-filter]');if(filter){_pcDockFilter=filter.dataset.filter;document.querySelectorAll('#pcDock [data-filter]').forEach(function(b){b.setAttribute('aria-pressed',String(b===filter));});_pcDockRender();return;}
  const row=e.target.closest('[data-course]');if(row){
    if(_pcDockSelect(row.dataset.course,true)){
      const entry=_pcDockEntries().find(function(x){return x.key===row.dataset.course;});
      if(entry)openCourseComments('course_'+entry.key,entry.course,entry.key);
    }
    return;
  }
  const action=e.target.closest('[data-action]');if(!action||!_pcDockSelected)return;
  const entry=_pcDockEntries().find(function(x){return x.key===_pcDockSelected;});if(!entry)return;
  const id=entry.key.slice(1),isKv=entry.key.charAt(0)==='k';
  if(action.dataset.action==='share')shareCourse(isKv?'k'+id:id);
  else openCourseComments('course_'+entry.key,entry.course,isKv?'k'+id:id);
});
document.getElementById('pcCoursePlan').addEventListener('click',function(){
  if(document.documentElement.classList.contains('pc-dock-collapsed'))_pcDockSetCollapsed(false,true);
  if(!measureMode)startMeasure();
  else{_showMeasMode(true);measHint(measPts.length?'🗺️ 코스 계획 중 — 지도를 탭해 다음 지점을 찍으세요':'🗺️ 지도를 탭해 출발점을 찍으세요');}
});
window.addEventListener('resize',_pcDockLayout);
_pcDockLayout();
</script>
</body>
</html>
"""

html = (HTML
        .replace("__COMBINED_ROUTES__", (BASE / "tools" / "combined_routes.js").read_text(encoding="utf-8"))
        .replace("__PROTECT_VER__", PROTECT_VER)   # 상수원/수상레저 면은 임베드 대신 외부 fetch(아래 버전 토큰)
        .replace("__WLZ_VER__", WLZ_VER)
        .replace("__RIVERS_VER__", RIVERS_VER)
        .replace("__OWOL_VER__", OWOL_VER)
        .replace("__SOYANG_VER__", SOYANG_VER)
        .replace("__CHUNGJU_VER__", CHUNGJU_VER)
        .replace("__ROADS_VER__", ROADS_VER)
        .replace("__WATERPLAY_VER__", WATERPLAY_VER)
        .replace("__DAISO_VER__", DAISO_VER)
        .replace("__HANARO_VER__", HANARO_VER)
        .replace("__HJD_VER__", HJD_VER)
        .replace("__WLSTN__", json.dumps(wlstn, ensure_ascii=False, separators=(",", ":")))
        .replace("__CCTVS__", json.dumps(cctvs, ensure_ascii=False, separators=(",", ":")))
        .replace("__JAPAN_LAKES__", json.dumps(japan_lakes, ensure_ascii=False, separators=(",", ":")))
        .replace("__WEIRS__", json.dumps(weirs, ensure_ascii=False, separators=(",", ":")))
        .replace("__HRFCO_KEY__", HRFCO_KEY)
        .replace("__SPOT_LINKS__", json.dumps(spot_links, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))
        .replace("__COURSES__", json.dumps(courses, ensure_ascii=False, separators=(",", ":")))
        .replace("__WALKING_TRAILS__", json.dumps(walking_trails, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))
        .replace("__PARTICIPANTS__", json.dumps(participant_records, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))
        .replace("__MILITARY_DEMARCATION_LINE__", json.dumps(military_demarcation_line, ensure_ascii=False, separators=(",", ":")))
        .replace("__VKEY__", VKEY)
        .replace("__KAKAO_JS_KEY__", KAKAO_JS_KEY)
        .replace("__GTAG__", GTAG)
        .replace("__WORKER__", WORKER_URL)
        .replace("__GA_ID__", GA_ID))

# 투어 UI·기록은 같은 지도 빌드에 포함하고 ?tour=1에서 활성화한다.
import re as _re, sys as _sys
_TEST = len(_sys.argv) > 1 and _sys.argv[1] == "test"

def _strip_trip(h):
    h = _re.sub(r"/\* TRIPCSS \*/.*?/\* /TRIPCSS \*/", "", h, flags=_re.S)
    h = _re.sub(r"<!-- TRIPHTML -->.*?<!-- /TRIPHTML -->", "", h, flags=_re.S)
    h = _re.sub(r"/\* TRIPJS \*/.*?/\* /TRIPJS \*/", "", h, flags=_re.S)
    return h

_TOUR_GATE_BODY = r"""
    <h1>카누맵 투어<span class="beta-tag">BETA</span></h1>
    <p class="gate-sub">카누 활동을 실시간으로 기록하세요</p>
    <ul class="gate-feats">
      <li><span>🧭</span><span>GPS 이동 경로·거리·속도</span></li>
      <li><span>🗺️</span><span>지정 코스 진행률 확인</span></li>
      <li><span>⏸️</span><span>휴식 제외 활동 시간과 기록 저장</span></li>
    </ul>
    <div class="gate-warn"><span>⚠️</span><span>화면이 꺼지면 GPS가 누락될 수 있어요. 복귀 시 물길 기준으로 추정합니다.</span></div>
    <button id="gateLogin" class="kakao-btn"><svg class="kakao-ico" viewBox="0 0 24 24"><path d="M12 3.4C6.7 3.4 2.4 6.9 2.4 11.1c0 2.7 1.8 5.1 4.5 6.5-.2.7-.7 2.5-.8 2.9-.1.5.2.5.4.4.2-.1 2.5-1.7 3.5-2.4.5.1 1 .2 1.5.2 5.3 0 9.6-3.4 9.6-7.6S17.3 3.4 12 3.4z"/></svg>카카오로 투어 시작</button>
    <small>로그인 후 바로 기록할 수 있어요</small>
"""

def _gate_mode(h, tour=False):
    if tour:
        h = _re.sub(r"[ \t]*<!-- GATEBODY -->.*?[ \t]*<!-- /GATEBODY -->", _TOUR_GATE_BODY.strip("\n"), h, flags=_re.S)
    return h.replace("    <!-- GATEBODY -->", "").replace("    <!-- /GATEBODY -->", "")

if _TEST:
    out = BASE / "test.html"               # 테스트 페이지: 트립 포함
    out.write_text(_gate_mode(html.replace("__TOUR_MODE__", "true"), tour=True), encoding="utf-8")
    print(f"생성: test.html ({out.stat().st_size/1024:.0f} KB) — 카누잉 기록 포함(테스트)")
else:
    prod = _gate_mode(html.replace("__TOUR_MODE__", "new URLSearchParams(location.search).get('tour')==='1'"))
    (BASE / "map.html").write_text(prod, encoding="utf-8")
    (BASE / "index.html").write_text(prod, encoding="utf-8")
    tour = _gate_mode(html.replace("__TOUR_MODE__", "true"), tour=True)
    tour = tour.replace("<title>카누맵 — 카누 명소·코스·물길 거리측정</title>", "<title>카누맵 투어 — 실시간 GPS 카누잉 기록</title>")
    tour = tour.replace('<meta property="og:url" content="https://canoe.crowdbase.kr/">', '<meta property="og:url" content="https://tour.crowdbase.kr/">')
    tour = tour.replace('<meta property="og:title" content="카누맵">', '<meta property="og:title" content="카누맵 투어">')
    tour = tour.replace('<meta name="twitter:title" content="카누맵">', '<meta name="twitter:title" content="카누맵 투어">')
    for _icon in ("favicon.ico", "favicon-16.png", "favicon-32.png", "pwa-icon.svg", "apple-touch-icon.png"):
        tour = tour.replace('href="./' + _icon + '?v=20261120"', 'href="https://canoe.crowdbase.kr/' + _icon + '?v=20261120"')
    tour_dir = BASE / "tour"; tour_dir.mkdir(exist_ok=True)
    (tour_dir / "legacy.html").write_text(tour, encoding="utf-8")
    (tour_dir / "index.html").write_text('''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>카누맵 투어로 이동</title><meta name="robots" content="noindex"><style>
body{min-height:100dvh;display:grid;place-items:center;margin:0;background:#eaf5f2;color:#183b36;font:16px/1.5 system-ui,sans-serif}
main{width:min(430px,calc(100% - 40px));padding:28px;border-radius:22px;background:#fff;box-shadow:0 12px 35px #102e2733}
a{display:block;margin-top:14px;padding:13px;border-radius:12px;background:#087b70;color:white;text-align:center;font-weight:700;text-decoration:none}
a.secondary{background:#eef5f3;color:#174e47}p{margin:8px 0}#pending{display:none}
</style></head><body><main><h1>🛶 카누맵 투어</h1><p>투어 기능이 카누맵으로 통합되었습니다.</p>
<div id="pending"><p>이 브라우저에 저장 중이거나 전송 대기 중인 기존 투어가 있습니다. 기존 기록을 먼저 정리해 주세요.</p>
<a class="secondary" href="./legacy.html">기존 기록 열기</a></div>
<a id="go" href="https://canoe.crowdbase.kr/?tour=1">통합 투어 모드 열기</a></main>
<script>(function(){const next=new URL('https://canoe.crowdbase.kr/');const old=new URLSearchParams(location.search);old.forEach(function(v,k){if(k!=='tour')next.searchParams.set(k,v);});next.searchParams.set('tour','1');document.getElementById('go').href=next.href;
let pending=false;try{const q=JSON.parse(localStorage.getItem('mc_trip_queue_v1')||'[]'),b=JSON.parse(localStorage.getItem('mc_trk')||'null');pending=(Array.isArray(q)&&q.length>0)||!!(b&&Array.isArray(b.track)&&b.track.length>1);}catch(e){}
if(pending)document.getElementById('pending').style.display='block';else location.replace(next.href);})();</script></body></html>
''', encoding="utf-8")
    for _asset in ("service-worker.js", "manifest.webmanifest", "pwa-icon.svg"):
        (tour_dir / _asset).write_bytes((BASE / _asset).read_bytes())
    print(f"생성: map.html + index.html ({len(prod)/1024:.0f} KB) / tour/index.html (통합 안내) / tour/legacy.html ({len(tour)/1024:.0f} KB)")

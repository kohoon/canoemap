# 전국 내수면 수상레저금지구역 최신성 대조

조사일: 2026-12-13. 바다 제외. 현황표 대조 이후 고시·도면 수집 및 1차 속성 정정을 진행했다. 아래 대응표는 조사 당시의 비교이며, 반영 현황은 이 문서 마지막의 구분을 따른다.

## 결론과 범위

해경 공개 최신 통합현황인 **2026년3월 내수면61개소**의 상세54행을 현재 카누맵의 내수면42개 도형과 전수 대응했다. **20행은 대응 도형을 찾지 못했고**, 여주시처럼 한 행이 여러 구역을 묶은 부분은 별도의 부분 누락이 있다. 이는20개 장소가 새로 지정됐다는 뜻이 아니다. 양안·관할별 중복, 여러 구역을 묶은 행, 한 구역을 나눈 카누맵 폴리곤 때문에61-42를 누락 개수로 계산하면 안 된다.

**통합현황표 전수 대조는 완료했으나,61개소 각각의2026년12월 현재 최종 관할 고시·좌표 도면을 모두 확보한 것은 아니다.** 이후 확정 고시는 서울2026-334호를 확인했다. 다른 지역은 아래 항목을 정비 대상으로 잡고 고시 원문·폐지 또는 변경 이력과 대조해야 한다. 검색에 새 고시가 나오지 않은 것을 변경 없음으로 판정하지 않았다.

원천:
- [해경 수상레저종합정보](https://boat.kcg.go.kr/home/wtrlsrActInfo/ldstcWtrlsrActDclr/infoView2.do)
- [내수면2026.3원본XLSX](https://boat.kcg.go.kr/home/download/infoView2_l202603.xlsx)
- [서울2026-334고시PDF](https://event.seoul.go.kr/snews/data/CN_MST/seoulsibo_20260729143129_10900.pdf#page=433)
- 현재 카누맵 data/wlz_inland.geojson 및 공개 wlz.geojson(직전 조사에서 운영본과 로컬 통합금지구역 파일 일치 확인).

## 먼저 수정할 속성 오류

|구역|현재|최신 근거|조치|
|---|---|---|---|
|서울 망원 경사로|동력만 금지·무동력 허용|2026.3현황표 모든 수상레저기구|카누 적용 상태 정정|
|영산강 승촌보|금지대상 미기재·적용 확인 필요|2026.3현황표 모든 수상레저기구|미확인 해소 근거 확보. 적용기구 수정 대상으로 분류|
|서울 여의도1·2·반포|2023.10.6~2026.10.5|2026.7.30확정고시:2026.8.1~2029.7.31|기간 수정 및 도면 재작도|

## 지역별 누락·추가 대조 대상

|지역|현황표에 있으나 대응 도형이 없는 대상|표에 적힌 적용범위/기구|
|---|---|---|
|세종|세종보|계속·모든 수상레저기구. 상세 경계 없음. 과거표 미등재만으로 해제 추정했던 처리를 철회할 근거|
|경북 상주·의성|상주보·낙단보|상주보 상류3km/하류1km. 상주시 낙단보 각1km, 의성군 낙단보 상류250m/하류500m. 동일 보의 관할별 차이를 분리해 도면 확인|
|경북 안동|안동댐 산야리|동력만 금지. 좌우안 필지 범위 명시. 전 기구 금지로 만들지 않음|
|충남 부여·청양|백제보 부여측, 청남면 인양리~왕진리 등 청양측 금강|모든/각종 수상레저활동. 부여측은 상류1km/하류500m. 양안을 중복 구역으로 단순 합산하지 않음|
|충남 공주|공주보|상하류1km이내·동력만 금지. 기간 셀 비어 있음. 무동력 금지로 확대하지 않음|
|강원 강릉|왕산천·도마천/오봉댐, 연곡천, 낙풍천, 주수천|모든 기구. 표에 기점·거리·면적 명시. 왕산천·도마천은 한 행에 두 수역|
|강원 홍천|마곡리 충의대교 상류 구간|동력만. 마곡유원지250m지점부터 상류2.59km 문구. 매년으로만 적혀 있어 계절 범위 단정 금지|
|강원 영월·평창·정선|동강 제장~진탄나루|4.1~6.15·모든 기구.3개 관할행의 병합 셀을 별도3구역으로 오인하지 않음|
|강원 화천|북한강 안동철교~평화의댐|5.5km 공유수면 전체·연중·모든 기구|
|강원 양구|파로호 습지 및 저류보 하류300m|동력만. 한전천·서천 침사지 포함|
|전북 무주|관내 하천|동력만. 관내 일원 문구만 있어 전체 군을 임의 폴리곤으로 칠하지 않음|
|경기 포천|화적연·영로교|모든 물놀이로 기재. 카누 적용 법적 근거와 위치를 원문에서 확인|
|경기 여주|현황표4개소 중 현재 보3개와 대응되지 않는 추가 필지 구간|현황표는 상수원보호구역 금지로 기재. 별도 보를 임의 생성하지 말고4번째구간과 상수원 레이어 중복 확인|

농어촌공사 관리 저수지를 신규 카누 장소로 추천·등록하는 작업은 하지 않는다.

## 경계·문구 추가 점검

- 한강 신곡: 김포 상류1.3km/하류0.5km, 고양1.0km~0.5km 문구에 비해 현재 양안 합성 도형 생성은 상류1.3km/하류1km. 양안 관할 도면 대조 대상.
- 서울 여의도2: 고시500m×50m로 확대. 여의도1·반포도 현재130m중심선버퍼 대신 물가50m도면으로 재작성 필요.
- 합천·창녕보: 현황표의 ‘상하류2km’가 각2km인지 총2km인지 이 표만으로 확정하지 않음. 현재 각1km와 차이가 있는지 관할 고시 확인.
- 수하보·구담보: 현황표 상세범위에 ‘안동보 기점’이 반복돼 원천 복사 오류 의심. 실제 각 보를 기준으로 도면 확인하고 이를 코스 계산의 새 기준점으로 복사하지 않음.
- 산청: 현재 명칭은 허용2구간제외지만 생성 코드는 하나의 경호강·남강 버퍼다. 코드에 두 허용구간을 차감하는 처리가 없어 실제 도형에 허용구간이 가려지는지 공간 검증 필요. 현황표 범위는 산청군 모든 하천으로 현재 한 본류 도형과 범위도 다름.
- 밀양강: 현황표는 유역 연결구역까지, 현재는 한 지점 상류5km/하류3km 버퍼다. 기존 점·고정 거리만으로 시 전체 규제를 표현한 것으로 보지 않음.
- 같은 이름이 있다는 것은 기구·기간·거리·법정 경계가 모두 일치한다는 뜻이 아니다.

## 최신 통합표에서 대응되지 않는 기존 도형5개

- 하동 화개장터 일원
- 하동 진교저수지
- 하동 청용저수지
- 곡성 압록 합류점 섬진강측
- 곡성 압록 합류점 보성강측

최신 통합표 미기재만으로 해제로 처리하지 않는다. 기존 관할 고시·원문 도면과 해제 고시 확인 전까지 삭제 대상 확정 아님.

##2026년 후속 고시 검색

서울7월 확정고시 외에12월까지 검색된 평택·서귀포·울산·군산·태안·여수 등의 고시/행정예고는 주로 해수면이다. 바다 제외 범위에 따라 본 내수면 수정 후보에 넣지 않았다. 행정예고는 확정고시와 구분했다. 전국 시군별 비공개·검색 미색인 고시까지 확인한 결과는 아니다.

## 반영 순서

1. 망원·승촌보 기구, 서울 기간 등 근거가 명확한 속성.
2. 세종보·백제보 등 누락의 관할 원문 및 위치도 확보.
3. 상주·낙단·신곡 양안 관할 범위, 산청 허용구간과 서울 도면 경계 정비.
4. 계절·동력 전용 구간 별도 상태로 반영.
5. 원천에 없어진 구역은 삭제 대신 재확인 상태로 관리하고 해제 고시 있을 때만 삭제.

상세54행 대응표: national-reconciliation.csv / national-reconciliation.json.


## 2026-12-13 운영 반영 구분

- 반영: 여의도1·2·반포의 2026-08-01~2029-07-31 기간, 고시상 길이·폭 및 원문 링크. 망원·승촌보의 모든 기구 대상 정정. 구리·하남·수원 무동력 적용 자료 충돌 상태. 동력·무동력 별도 표시 및 지정기간/계절기간 판정.
- 경계 수정: **없음**. 근거 좌표나 검증된 지리참조가 없어 기존 근사 경계 42개를 정확한 경계라고 바꾸지 않았다. 도면 수집 61개와 좌표 경계 검증은 다르다.
- 미확보: 전국 개별 구역의 최신 최종 고시와 변경·폐지 이력. 서울 2026-334호만 이번에 최종 고시 본문과 도면을 확인했다. 망원은 서울시 현재 안내와 해경 현황표로 속성을 확인했으며, 2025-03-13 예고안을 최종 고시로 사용하지 않았다.
- 보류: 신규 미표시 구역 추가, 기존 구역 삭제, 공식 자료 충돌이 있는 금지대상 완화, 좌표 근거 없는 재작도.
- 자동화: 기존 중단된 VWorld/위성사진 반복 작업은 재개하지 않았다.

## 수집한 공식 도면별 추적표

|구역|공식 도면|최종 고시 대조|좌표 경계 검증|
|---|---|---|---|
|여의도 한강공원|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/010101.png)|2026-334 본문·도면 확인|미완료|
|반포 한강공원|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/010102.png)|2026-334 본문·도면 확인|미완료|
|망원 한강공원|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/010103.png)|미완료|미완료|
|한강 신곡수중보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020101.png)|미완료|미완료|
|상수원보호구역(경기도 광주)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020201.png)|미완료|미완료|
|잠실 상수원보호구역|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020301.png)|미완료|미완료|
|한강 신곡수중보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020401.png)|미완료|미완료|
|상수원 보호구역(남양주)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020501.png)|미완료|미완료|
|파장 상수원 보호구역, 광교 상수원 보호구역|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020601.png)|미완료|미완료|
|흑천|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020701.png)|미완료|미완료|
|한강|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020702.png)|미완료|미완료|
|이포보 상 · 하류 구간(1)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020801.png)|미완료|미완료|
|여주보 상 · 하류 구간(2)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020802.png)|미완료|미완료|
|강천보 상 · 하류 구간|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020803.png)|미완료|미완료|
|여주시 상수원 보호구역|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020804.png)|미완료|미완료|
|군남 상수원보호구역|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/020901.png)|미완료|미완료|
|백운호수|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/021101.png)|미완료|미완료|
|왕송호수|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/021102.png)|미완료|미완료|
|화적연|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/021201.png)|미완료|미완료|
|영로교|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/021202.png)|미완료|미완료|
|팔당댐 상수원 보호구역|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/021001.png)|미완료|미완료|
|단양 외중방리 수중보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/040101.png)|미완료|미완료|
|조정지댐|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/040201.png)|미완료|미완료|
|덕천강|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/080101.jpg)|미완료|미완료|
|경호강|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/080102.jpg)|미완료|미완료|
|경호강1|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/080103.jpg)|미완료|미완료|
|합천창녕보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/080201.png)|미완료|미완료|
|창녕함안보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/080401.jpg)|미완료|미완료|
|밀양강|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/080501.png)|미완료|미완료|
|강정고령보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/990101.png)|미완료|미완료|
|달성보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/990102.png)|미완료|미완료|
|금강 세종보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/050101.jpg)|미완료|미완료|
|공주보 인근|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/050201.jpg)|미완료|미완료|
|백제보 인근|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/050301.jpg)|미완료|미완료|
|구미보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070101.png)|미완료|미완료|
|구미광역상수원보호구역(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070102.png)|미완료|미완료|
|안동보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070201.png)|미완료|미완료|
|수하보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070202.png)|미완료|미완료|
|구담보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070203.png)|미완료|미완료|
|수상스포츠훈련장(안동호)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070204.png)|미완료|미완료|
|상주보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070301.png)|미완료|미완료|
|낙단보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070302.png)|미완료|미완료|
|강정고령보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070401.png)|미완료|미완료|
|달성보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070402.png)|미완료|미완료|
|낙단보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070501.png)|미완료|미완료|
|칠곡보(낙동강)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/070601.png)|미완료|미완료|
|무주군 관내 일원|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/110101.png)|미완료|미완료|
|용담호1|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/110201.png)|미완료|미완료|
|용담호2|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/110202.png)|미완료|미완료|
|용담호3|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/110203.png)|미완료|미완료|
|영산강 승촌보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/120101.png)|미완료|미완료|
|영산강 죽산보|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/120102.png)|미완료|미완료|
|영산강(관방제림)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/120201.png)|미완료|미완료|
|강릉제2상수원 보호구역(오봉댐)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140101.png)|미완료|미완료|
|연곡상수원 보호구역(연곡천)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140102.png)|미완료|미완료|
|옥계상수원 보호구역(낙풍천)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140103.png)|미완료|미완료|
|옥계상수원 보호구역(동해시)(주수천)|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140104.png)|미완료|미완료|
|영월군 평창군 정선군 동강유역 자연휴식지|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140201.png)|미완료|미완료|
|홍천군 서면 마곡유원지부터 배바위 근처|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140301.png)|미완료|미완료|
|북한강 안동철교~평화의 댐 구간|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140401.png)|미완료|미완료|
|파로호 인공습지|[원본](https://boat.kcg.go.kr/home/assets/img/idstc/field/140501.png)|미완료|미완료|

# 일본·뉴질랜드 실제 이용 후기 수집

2026-11-29 1차: **10건 / 8개 수역**. 일본5건·뉴질랜드5건. 2016~2025년 게시 기록과 날짜 미표기 동호회 후기를 포함한다. 현재 이용 규정·환경을 확정하는 데이터가 아니다.

- `reports.json`: 원본 데이터. 출처·작성자·활동일·게시일·발착지·코스·환경·접근 조건·불확실성을 분리했다.
- `reports.csv`: 열람·분석용 한국어 표. 좌표는 경도·위도 순으로 분리했다. 빈칸은 미확인이다.
- 실제 본문을 읽은 후기만 채택했다. 예정된 투어, 판매 안내, 영상 검색 설명만 확보한 자료는 제외했다.
- 본문·사진·영상·GPX를 복제하지 않고 짧은 한국어 요약과 원문 링크를 보관했다.
- 이동 거리·시간은 원문의 활동값과 코스 안내값을 구분한다. 기상 관측값은 연결하지 않았다.
- 기존 지도 상세의 출처 목록에 후기 링크를 연결했다. 정밀지점 미확인 후기를 새로운 진수장 핀으로 등록하지 않았다.

| ID | 수역 | 실제 경로·발착 정보 | 주요 경험 | 원문 |
|---|---|---|---|---|
| NZ-R001 | 타라웨라호(Lake Tarawera) | 랜딩 만 → 험프리스만 → 아웃렛 → 핫워터비치 → 출발점 | 돌풍·파도 후 다음 날 잔잔해짐 | [Mike Dawson](https://community.nrs.com/duct-tape/2023/07/16/exploring-the-magic-of-lake-tarawera/) |
| NZ-R002 | 타라웨라호(Lake Tarawera) | 보트셰드만 → 핫워터비치 → 로토마하나 육상 운반 → 아웃렛 → 복귀 | 서풍·착륙 파도, 일행 한 명은 어선 회수 | [Yakity Yak](https://www.yakityyak.co.nz/Upcoming/Trip%2Breviews.html) |
| NZ-R003 | 마라에타이호(Lake Maraetai) | 호반 → 망가키노천 → 작은 폭포 부근 회항 | 잔잔한 호수·차폐된 지류. 램프명 미표기 | [Yakity Yak](https://www.yakityyak.co.nz/Upcoming/Trip%2Breviews.html) |
| NZ-R004 | 마포우리카호(Lake Mapourika) | 북단 DOC 캠핑장 수로 램프 → 서안 → 동쪽 해변 → 복귀 | 만 밖 강풍·백파, 귀환 시 뒤에서 큰 파도 | [John Potter](https://johnp.co.nz/2016/01/lake-mapourika/) |
| NZ-R005 | 로토이티호·로토루아(Lake Rotoiti) | 사유 별장 → 오케레 인렛·반도·온천·동굴, 여러 날 | 공공 진수장으로 전환하지 않음 | [John Potter](https://johnp.co.nz/2016/04/easter-at-rotoiti/) |
| JP-R001 | 비비강(美々川) | 마쓰비비교 카누 포트 → 제2포트 → 탓푸코프공원 | 수초로 지연·어망 육상 우회 | [HokkaidoWilds](https://hokkaidowilds.org/water/bibi-river-canoeing) |
| JP-R002 | 굿샤로호(屈斜路湖) | 서쪽 시도 포기 → 육상 운반 → 동쪽 출항 → 분기공 상륙 → 왕복 | 안내된 3.3km 일주와 실제 활동은 다름 | [HokkaidoWilds](https://hokkaidowilds.org/water/lake-kussharo-steam-vents-canoeing) |
| JP-R003 | 시코쓰호(支笏湖) | 포로피나이 출발·도착 호수 일주 | 새벽 평온 후 풍파·소나기. 총10시간 이상 | [HokkaidoWilds](https://hokkaidowilds.org/water/lake-shikotsu-circumnavigation) |
| JP-R004 | 모토스호(本栖湖) | 고안 캠핑장 텐트 앞 출항, 상륙지 미표기 | 단풍철 바람·젖은 손발의 추위 | [ここに行きたい！](https://kokoniikitai.com/domestic/koushinetsu-domestic/motosuko/2) |
| JP-R005 | 모토스호(本栖湖) | SUMIKA 캠프필드 인근 호안 → 용암 호안 → 복귀 | 약1시간, 정오 이후 바람 증가 | [chacoco_sira_fukuro](https://chacoco-sira-fukuro.hatenablog.com/entry/2025/08/17/200000) |

## 좌표와 시간의 해석

비비강과 시코쓰호에는 작성자 지도 링크의 참고 좌표를 보관했다. 측량·당일 GPS 발착 좌표가 아니다. 굿샤로호의 안내 코스 시작·끝 핀은 `published_route_reference`에 별도로 보관하고 실제 발착 좌표에는 대입하지 않았다. 다른 후기의 장소명에 기존 시설 좌표를 자동으로 붙이지 않았다.

시코쓰호 41km는 게시된 코스 거리다. 실제 활동 후기는 총10시간 조금 넘게, GPS상 이동 최소7시간이라고 기록한다. 굿샤로호 3.3km는 일주 안내 거리이며, 실제 후기는 강풍 때문에 경로를 바꾸었다. 날짜 없는 후기와 사유 별장 출발도 그대로 표시했다.

과거의 반입료·예약·야영 경험은 현재 허가가 아니다. 특히 비후에는 일반 설명과 달리 실제 후기에서 카약 방문자도 만석으로 예약하지 못했다고 기록한다. 마포우리카 북단 램프는 기존 오토·맥도널즈 캠핑장과 동일한지 미확정이다.

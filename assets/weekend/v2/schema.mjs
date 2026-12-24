// Region source: SGIS / vuski/admdongkor ver20260701 (CC BY 4.0).
// https://github.com/vuski/admdongkor/tree/master/ver20260701
// General districts collapsed to city level; no detailed addresses.
export const REGIONS = {
  "서울특별시": [
    "서울특별시"
  ],
  "부산광역시": [
    "부산광역시"
  ],
  "대구광역시": [
    "대구광역시"
  ],
  "인천광역시": [
    "인천광역시"
  ],
  "전남광주통합특별시": [
    "강진군",
    "고흥군",
    "곡성군",
    "광양시",
    "광주 지역",
    "구례군",
    "나주시",
    "담양군",
    "목포시",
    "무안군",
    "보성군",
    "순천시",
    "신안군",
    "여수시",
    "영광군",
    "영암군",
    "완도군",
    "장성군",
    "장흥군",
    "진도군",
    "함평군",
    "해남군",
    "화순군"
  ],
  "대전광역시": [
    "대전광역시"
  ],
  "울산광역시": [
    "울산광역시"
  ],
  "세종특별자치시": [
    "세종특별자치시"
  ],
  "경기도": [
    "가평군",
    "고양시",
    "과천시",
    "광명시",
    "광주시",
    "구리시",
    "군포시",
    "김포시",
    "남양주시",
    "동두천시",
    "부천시",
    "성남시",
    "수원시",
    "시흥시",
    "안산시",
    "안성시",
    "안양시",
    "양주시",
    "양평군",
    "여주시",
    "연천군",
    "오산시",
    "용인시",
    "의왕시",
    "의정부시",
    "이천시",
    "파주시",
    "평택시",
    "포천시",
    "하남시",
    "화성시"
  ],
  "강원특별자치도": [
    "강릉시",
    "고성군",
    "동해시",
    "삼척시",
    "속초시",
    "양구군",
    "양양군",
    "영월군",
    "원주시",
    "인제군",
    "정선군",
    "철원군",
    "춘천시",
    "태백시",
    "평창군",
    "홍천군",
    "화천군",
    "횡성군"
  ],
  "충청북도": [
    "괴산군",
    "단양군",
    "보은군",
    "영동군",
    "옥천군",
    "음성군",
    "제천시",
    "증평군",
    "진천군",
    "청주시",
    "충주시"
  ],
  "충청남도": [
    "계룡시",
    "공주시",
    "금산군",
    "논산시",
    "당진시",
    "보령시",
    "부여군",
    "서산시",
    "서천군",
    "아산시",
    "예산군",
    "천안시",
    "청양군",
    "태안군",
    "홍성군"
  ],
  "경상북도": [
    "경산시",
    "경주시",
    "고령군",
    "구미시",
    "김천시",
    "문경시",
    "봉화군",
    "상주시",
    "성주군",
    "안동시",
    "영덕군",
    "영양군",
    "영주시",
    "영천시",
    "예천군",
    "울릉군",
    "울진군",
    "의성군",
    "청도군",
    "청송군",
    "칠곡군",
    "포항시"
  ],
  "경상남도": [
    "거제시",
    "거창군",
    "고성군",
    "김해시",
    "남해군",
    "밀양시",
    "사천시",
    "산청군",
    "양산시",
    "의령군",
    "진주시",
    "창녕군",
    "창원시",
    "통영시",
    "하동군",
    "함안군",
    "함양군",
    "합천군"
  ],
  "제주특별자치도": [
    "서귀포시",
    "제주시"
  ],
  "전북특별자치도": [
    "고창군",
    "군산시",
    "김제시",
    "남원시",
    "무주군",
    "부안군",
    "순창군",
    "완주군",
    "익산시",
    "임실군",
    "장수군",
    "전주시",
    "정읍시",
    "진안군"
  ]
};
export const STYLES = {calm:'잔잔한 물에서 여유롭게',outing:'당일 나들이',downriver:'강 따라 내려가기',camping:'카누캠핑',distance:'장거리 패들링',practice:'패들링 연습',any:'아직 정하지 않았어요'};
export const GEAR = {mycanoe:'마이카누',canoe:'카누',kayak:'카약',sup:'SUP',other:'기타 보트',none:'보유 보트 없음'};
export const EXPERIENCE = {before:'입문 전',under1:'입문 후 1년 미만',from1to2:'1년 이상~2년 미만',from2to5:'2년 이상~5년 미만',over5:'5년 이상'};
export const REGION_RANGE = {same:'동일 광역시·도 내',adjacent:'인접 광역시·도까지',three_hours:'편도 3시간 이내',nationwide:'전국'};
export const WEEKEND_PROFILE_VERSION = 2;
function fail(field,message){const e=new Error(message);e.field=field;throw e;}
function choices(value,allowed,field,label){
 if(!Array.isArray(value)||!value.length||value.length>Object.keys(allowed).length||value.some(x=>typeof x!=='string'||!Object.hasOwn(allowed,x)))fail(field,label+'을 선택해 주세요.');
 return Object.keys(allowed).filter(key=>value.includes(key));
}
export function normalizeWeekendProfile(value){
 if(!value||typeof value!=='object'||Array.isArray(value))fail('province','사는 지역과 카누잉 정보를 입력해 주세요.');
 const province=String(value.province||''),city=String(value.city||'');
 if(!Object.hasOwn(REGIONS,province))fail('province','시·도를 선택해 주세요.');
 if(!REGIONS[province].includes(city))fail('city','시·군을 선택해 주세요. 상세주소는 받지 않습니다.');
 const styles=choices(value.styles,STYLES,'styles','카누잉 스타일'),gear=choices(value.gear,GEAR,'gear','보유 보트 종류');
 if(styles.includes('any')&&styles.length>1)fail('styles','아직 정하지 않음은 다른 스타일과 함께 선택할 수 없습니다.');
 if(gear.includes('none')&&gear.length>1)fail('gear','보유 보트 없음은 다른 장비와 함께 선택할 수 없습니다.');
 const experience=Object.hasOwn(EXPERIENCE,value.experience)?value.experience:null;
 const regionRange=Object.hasOwn(REGION_RANGE,value.regionRange)?value.regionRange:null;
 return {version:WEEKEND_PROFILE_VERSION,province,city,styles,gear,experience,regionRange};
}

export function weekendProfileIsComplete(value){
 if(value?.version!==WEEKEND_PROFILE_VERSION)return false;
 try{normalizeWeekendProfile(value);return true;}catch{return false;}
}
export function weekendSummary(value){
 const p=normalizeWeekendProfile(value);
 return {region:p.province+(p.city===p.province?'':' '+p.city),styles:p.styles.map(x=>STYLES[x]),boats:p.gear.map(x=>GEAR[x]),experience:EXPERIENCE[p.experience]||'선택 안 함',regionRange:REGION_RANGE[p.regionRange]||'선택 안 함'};
}

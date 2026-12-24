/**
 * 카누맵 — Google Apps Script (LOG_WEBHOOK 수신).
 * Cloudflare Worker 가 보내는 모든 type 을 각 시트 탭에 한 줄씩 기록한다.
 *
 * 적용:
 *   1) https://script.google.com → 이 프로젝트 열기 → 코드 전체를 이 내용으로 교체
 *   2) 배포 → 새 배포 또는 기존 배포 관리 → 버전 새로 만들기 → 배포
 *      (URL 이 바뀌면 Cloudflare Worker 의 Secret LOG_WEBHOOK 도 새 URL 로 갱신)
 *   3) 액세스: "나"(소유자) 실행 / "모든 사용자"(익명 포함) 접근 허용
 *
 * 받는 type:
 *   signup {notify, memberId, nick, joinedAt}          → 신규 가입 메일
 *   visit / paddling_visit {id, nick, type, dev}         → logins
 *   comment {notify, cid, place, nick, text, stars, img} → comments
 *   suggest {notify, cat, place, nick, text, lat, lng, img} → suggestions
 *   collect {status, added, detail}                      → collect
 *   soyang_travers {id, nick, name, userName, phone}     → soyang_travers
 */

var INPUT_NOTIFY_EMAIL = "crowd@kakao.com";

function doPost(e) {
  var out = "ok";
  try {
    var d = JSON.parse(e.postData.contents);
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var now = new Date();

    if (d.type === "signup") {
      notifyNewMember_(d);

    } else if (d.type === "weekend_profile") {
      notifyWeekendProfile_(d);

    } else if (d.type === "comment") {
      appendRow_(ss, "comments",
        ["시각", "ID", "장소", "닉네임", "별점", "코멘트", "사진"],
        [now, d.cid || "", d.place || "", d.nick || "", d.stars || "", d.text || "", d.img || ""]);
      if (d.notify === true) { notifyNewInput_(ss, d, "comment"); }

    } else if (d.type === "suggest") {
      appendRow_(ss, "suggestions",
        ["시각", "유형", "장소/주소", "닉네임", "설명", "위도", "경도", "사진"],
        [now, d.cat || "", d.place || "", d.nick || "", d.text || "", d.lat || "", d.lng || "", d.img || ""]);
      if (d.notify === true) { notifyNewInput_(ss, d, "suggest"); }

    } else if (d.type === "collect") {
      appendRow_(ss, "collect",
        ["시각", "상태", "신규", "상세"],
        [now, d.status || "", d.added || 0, d.detail || ""]);

    } else if (d.type === "soyang_travers") {
      appendRow_(ss, "soyang_travers",
        ["시각", "카카오ID", "카카오닉네임", "실명", "카누맵 사용자명", "휴대전화", "동의"],
        [now, d.id || "", d.nick || "", d.name || "", d.userName || d.cafeNick || "", d.phone || "", "Y"]);

    } else { // visit (기본)
      appendRow_(ss, "logins",
        ["시각", "카카오ID", "닉네임", "구분", "기기"],
        [now, d.id || "", d.nick || "", d.type || "visit", d.dev || ""]);
    }
  } catch (err) {
    out = "err: " + err;
  }
  return ContentService.createTextOutput(out);
}

// 시트가 없으면 헤더와 함께 생성하고, 한 줄 추가
function appendRow_(ss, name, header, row) {
  var sh = ss.getSheetByName(name);
  if (!sh) { sh = ss.insertSheet(name); }
  if (sh.getLastRow() === 0) { sh.appendRow(header); }
  sh.appendRow(row);
}

// 새 이용자 입력만 운영 메일로 알린다. 관리자 작성·과거 내보내기·신청서는
// Worker가 notify=true를 보내지 않으므로 시트에는 기록돼도 메일은 발송하지 않는다.
function notifyNewInput_(ss, d, kind) {
  try {
    if (MailApp.getRemainingDailyQuota() < 1) {
      console.warn("카누맵 입력 알림: 일일 메일 할당량 소진");
      return;
    }

    var signature = [kind, d.cid || "", d.cat || "", d.place || "", d.nick || "", d.text || "", d.lat || "", d.lng || "", d.img || ""].join("|");
    var digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, signature, Utilities.Charset.UTF_8);
    var cacheKey = "input_mail_" + Utilities.base64EncodeWebSafe(digest).replace(/=+$/, "").slice(0, 36);
    var cache = CacheService.getScriptCache();
    if (cache.get(cacheKey)) { return; }

    var isSuggest = kind === "suggest";
    var label = isSuggest ? "새 건의·정보 추가" : "새 이용자 코멘트";
    var place = cleanText_(d.place || "위치 미입력", 80);
    var detail = cleanText_(d.text || "내용 미입력", 300);
    var nick = cleanText_(d.nick || "닉네임 미입력", 40);
    var subjectDetail = cleanText_((isSuggest ? d.cat : place) || place, 50);
    var subject = "[카누맵] " + label + " — " + subjectDetail;
    var sheetUrl = ss.getUrl();
    var rows = [
      ["구분", isSuggest ? cleanText_(d.cat || "기타", 30) : "코멘트"],
      ["장소", place],
      ["작성자", nick],
      ["내용", detail]
    ];
    if (!isSuggest && d.stars) { rows.push(["별점", cleanText_(d.stars, 5) + " / 5"]); }
    if (d.lat !== "" && d.lat != null && d.lng !== "" && d.lng != null) {
      rows.push(["좌표", cleanText_(d.lat, 24) + ", " + cleanText_(d.lng, 24)]);
    }
    var lat = Number(d.lat), lng = Number(d.lng);
    var mapUrl = isSuggest && isFinite(lat) && lat >= 32 && lat <= 40 && isFinite(lng) && lng >= 123 && lng <= 132
      ? "https://canoe.crowdbase.kr/?pin=" + lat.toFixed(6) + "," + lng.toFixed(6) : "";

    var plain = label + "이 등록되었습니다.\n\n";
    var htmlRows = "";
    for (var i = 0; i < rows.length; i++) {
      plain += rows[i][0] + ": " + rows[i][1] + "\n";
      htmlRows += "<tr><th style=\"padding:8px 12px;text-align:left;vertical-align:top;color:#65747a;white-space:nowrap\">" + htmlEscape_(rows[i][0]) + "</th><td style=\"padding:8px 12px;color:#16342f;white-space:pre-wrap\">" + htmlEscape_(rows[i][1]) + "</td></tr>";
    }
    if (mapUrl) { plain += "\n제안자가 찍은 지점: " + mapUrl + "\n"; }
    plain += "\n운영 시트: " + sheetUrl;
    var html = "<div style=\"font-family:Arial,'Apple SD Gothic Neo',sans-serif;max-width:640px;color:#16342f\">"
      + "<h2 style=\"margin:0 0 16px\">" + htmlEscape_(label) + "</h2>"
      + "<table style=\"width:100%;border-collapse:collapse;background:#f3f8f6;border-radius:12px\">" + htmlRows + "</table>"
      + (mapUrl ? "<p style=\"margin:20px 0 0\"><a href=\"" + htmlEscape_(mapUrl) + "\" style=\"display:inline-block;padding:10px 16px;border-radius:8px;background:#c7442b;color:#fff;text-decoration:none;font-weight:700\">📍 카누맵에서 찍은 지점 확인</a></p>" : "")
      + "<p style=\"margin:20px 0 0\"><a href=\"" + htmlEscape_(sheetUrl) + "\" style=\"display:inline-block;padding:10px 16px;border-radius:8px;background:#087f6b;color:#fff;text-decoration:none;font-weight:700\">운영 시트에서 확인</a></p>"
      + "</div>";

    MailApp.sendEmail({
      to: INPUT_NOTIFY_EMAIL,
      subject: subject,
      body: plain,
      htmlBody: html,
      name: "카누맵 알림"
    });
    cache.put(cacheKey, "1", 21600);
  } catch (err) {
    // 메일 장애가 시트 기록 성공 응답을 깨뜨리지 않도록 분리한다.
    console.error("카누맵 입력 알림 실패: " + err);
  }
}

function cleanText_(value, maxLength) {
  return String(value == null ? "" : value).replace(/[\r\n]+/g, " ").trim().slice(0, maxLength);
}

function htmlEscape_(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// 최초 적용 때 편집기에서 한 번 실행하여 메일 발송 권한을 승인한다.
function authorizeNotifications() {
  MailApp.getRemainingDailyQuota();
  return "ok";
}

// (선택) GET 테스트용 — 브라우저로 열면 동작 확인
function doGet() {
  return ContentService.createTextOutput("mycanoe webhook ok");
}

// 가입 완료 이벤트만 알린다. 로그인/닉네임 변경은 이 함수로 보내지 않는다.
function notifyNewMember_(d) {
  if (d.notify !== true) return;
  var memberId = String(d.memberId || "");
  var nick = cleanText_(d.nick, 40);
  var joinedAt = Number(d.joinedAt);
  if (!/^[a-f0-9]{16}$/.test(memberId) || !nick || !isFinite(joinedAt) || joinedAt <= 0) {
    throw new Error("invalid-signup-notification");
  }
  var lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    var props = PropertiesService.getScriptProperties();
    var key = "signup_mail_" + memberId;
    recordWeekendProfile_(d, "signup");
    if (props.getProperty(key)) return;
    if (MailApp.getRemainingDailyQuota() < 1) throw new Error("signup-mail-quota-exhausted");
    var joined = Utilities.formatDate(new Date(joinedAt), "Asia/Seoul", "yyyy-MM-dd HH:mm:ss");
    var adminUrl = "https://canoe.crowdbase.kr/admin/";
    var summary = weekendMailContent_(d.weekendSummary);
    MailApp.sendEmail({
      to: INPUT_NOTIFY_EMAIL,
      subject: "[카누맵] 신규 가입 — " + nick,
      body: "카누맵에 신규 회원이 가입했습니다.\n\n닉네임: " + nick + "\n가입 시각: " + joined + " (한국 시간)\n" + summary.plain + "\n회원관리: " + adminUrl,
      htmlBody: "<h2>카누맵 신규 가입</h2><p>닉네임: <strong>" + htmlEscape_(nick) + "</strong></p><p>가입 시각: " + htmlEscape_(joined) + " (한국 시간)</p>" + summary.html + "<p><a href=\"" + adminUrl + "\">회원관리에서 확인</a></p>",
      name: "카누맵 알림"
    });
    props.setProperty(key, "1");
  } finally { lock.releaseLock(); }
}

// 운영자가 수신 여부를 확인할 때만 편집기에서 직접 실행한다.
function testSignupNotification() {
  MailApp.sendEmail({
    to: INPUT_NOTIFY_EMAIL,
    subject: "[카누맵] 신규 가입 알림 발송 테스트",
    body: "신규 가입 알림 설정 확인용 테스트 메일입니다. 실제 신규 가입이 아닙니다.\n\n앞으로 가입이 완료되면 회원의 닉네임과 가입 시각을 이 주소로 알려드립니다.",
    name: "카누맵 알림"
  });
  return "가입 알림 테스트 메일 발송 완료";
}

// Personal preference information is saved to private operator tabs and emailed;
// it is never appended to public comments/suggestions or ordinary access rows.
function weekendMailContent_(summary) {
  if (!summary || typeof summary !== "object") return {plain:"", html:""};
  var rows = [["사는 지역",summary.region],["선호 카누잉 스타일",summary.styles],["보유 보트 종류",summary.boats],["수상레저 경력(카누 포함)",summary.experience],["안내받고 싶은 지역 범위",summary.regionRange]];
  var plain="\n", html="<table style=\"border-collapse:collapse;background:#f1f7f5\">";
  for(var i=0;i<rows.length;i++){
    var value=Array.isArray(rows[i][1])?rows[i][1].join(", "):rows[i][1];
    value=cleanText_(value||"선택 안 함",300);
    plain+=rows[i][0]+": "+value+"\n";
    html+="<tr><th style=\"padding:8px;text-align:left\">"+htmlEscape_(rows[i][0])+"</th><td style=\"padding:8px\">"+htmlEscape_(value)+"</td></tr>";
  }
  return {plain:plain,html:html+"</table>"};
}
function notifyWeekendProfile_(d){
  if(d.notify!==true)return;
  var eventId=String(d.eventId||""),memberId=String(d.memberId||""),nick=cleanText_(d.nick,40),submittedAt=Number(d.submittedAt);
  if(!/^[a-f0-9]{64}$/.test(eventId)||!/^[a-f0-9]{16}$/.test(memberId)||!nick||!isFinite(submittedAt)||submittedAt<=0||!d.weekendSummary)throw new Error("invalid-weekend-notification");
  var lock=LockService.getScriptLock();lock.waitLock(10000);
  try{
    var props=PropertiesService.getScriptProperties(),key="weekend_mail_"+eventId;
    recordWeekendProfile_(d, "weekend_profile");
    if(props.getProperty(key))return;
    if(MailApp.getRemainingDailyQuota()<1)throw new Error("weekend-mail-quota-exhausted");
    var label=d.changeKind==="update"?"추천 정보 수정":"추천 정보 입력",at=Utilities.formatDate(new Date(submittedAt),"Asia/Seoul","yyyy-MM-dd HH:mm:ss"),summary=weekendMailContent_(d.weekendSummary);
    var prefix=d.isTest===true?"[테스트] ":"";
    MailApp.sendEmail({to:INPUT_NOTIFY_EMAIL,subject:prefix+"[카누맵] 카누잉 위켄드 "+label+" — "+nick,
      body:(d.isTest===true?"실제 회원 입력이 아닌 연동 확인용 테스트입니다.\n\n":"")+"닉네임: "+nick+"\n입력 시각: "+at+" (한국 시간)\n"+summary.plain,
      htmlBody:"<h2>카누잉 위켄드 "+label+"</h2>"+(d.isTest===true?"<p>실제 회원 입력이 아닌 연동 확인용 테스트입니다.</p>":"")+"<p>닉네임: <b>"+htmlEscape_(nick)+"</b></p><p>입력 시각: "+htmlEscape_(at)+" (한국 시간)</p>"+summary.html,name:"카누맵 알림"});
    props.setProperty(key,"1");
  }finally{lock.releaseLock();}
}
function testWeekendProfileNotification(){
  var eventId=Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,"canoeing-weekend-production-check-20261224",Utilities.Charset.UTF_8).map(function(x){return('0'+((x+256)%256).toString(16)).slice(-2);}).join('');
  notifyWeekendProfile_({type:"weekend_profile",notify:true,isTest:true,eventId:eventId,memberId:"0000000000000000",nick:"연동확인용 테스트",submittedAt:Date.now(),changeKind:"completion",weekendSummary:{region:"경기도 성남시",styles:["잔잔한 물에서 여유롭게"],boats:["마이카누"],experience:"2년 이상~5년 미만",regionRange:"인접 광역시·도까지"}});
  return "테스트 알림 처리 완료(중복 요청은 추가 발송하지 않음)";
}

// Called while the notification script lock is held. The two private tabs are
// independent of mail deduplication: a mail retry can repair a partial write.
function recordWeekendProfile_(d, kind) {
  if (d.isTest === true || !d.weekendSummary) return;
  var memberId = String(d.memberId || ""), summary = d.weekendSummary;
  var at = Number(kind === "signup" ? d.joinedAt : d.submittedAt);
  var eventId = kind === "signup" ? "signup_" + memberId : String(d.eventId || "");
  if (!/^[a-f0-9]{16}$/.test(memberId) || !isFinite(at) || at <= 0 ||
      !(kind === "signup" || /^[a-f0-9]{64}$/.test(eventId))) throw new Error("invalid-weekend-sheet-event");
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  if (!ss || ss.getId() !== "1HtVAoZ0Yhs-3F3ePQofpVgIi7B34c5yKr5uHUOahMcY") throw new Error("weekend-sheet-binding-mismatch");
  var latest = ss.getSheetByName("카누잉 위켄드"), history = ss.getSheetByName("카누잉 위켄드 이력");
  var headers = ["닉네임","사는 지역","선호 카누잉 스타일","보유 보트 종류","수상레저 경력(카누 포함)","안내받고 싶은 지역 범위","최초 입력 시각","최종 수정 시각","입력 구분","가명 회원번호","이벤트 ID"];
  [latest,history].forEach(function(sh){
    if (!sh || sh.getRange(1,1,1,headers.length).getValues()[0].join("|") !== headers.join("|")) throw new Error("weekend-sheet-schema-mismatch");
  });
  var historyCount = history.getLastRow() - 1;
  if (historyCount > 0 && history.getRange(2,11,historyCount,1).getValues().some(function(r){return r[0] === eventId;})) return;
  var count = latest.getLastRow() - 1, old = null, rowNumber = 0;
  if (count > 0) {
    var values = latest.getRange(2,1,count,11).getValues();
    for (var i=0;i<values.length;i++) if(values[i][9] === memberId){old=values[i];rowNumber=i+2;break;}
  }
  var first = old && old[6] ? new Date(old[6]) : new Date(at);
  if (+first > at) first = new Date(at);
  var label = kind === "signup" ? "신규 가입" : d.changeKind === "update" ? "수정" : "추가 입력";
  var row = [weekendSheetText_(d.nick,40),weekendSheetText_(summary.region,300),weekendSheetText_(summary.styles,300),weekendSheetText_(summary.boats,300),weekendSheetText_(summary.experience,300),weekendSheetText_(summary.regionRange,300),first,new Date(at),label,memberId,eventId];
  // Late events remain in history without replacing a newer latest profile.
  if (!old || at >= +new Date(old[7])) {
    if (rowNumber) latest.getRange(rowNumber,1,1,11).setValues([row]);
    else latest.appendRow(row);
  } else if (+first < +new Date(old[6])) {
    latest.getRange(rowNumber,7,1,1).setValues([[first]]);
  }
  history.appendRow(row);
}
function weekendSheetText_(value, maxLength) {
  var text = cleanText_(Array.isArray(value) ? value.join(", ") : value || "선택 안 함",maxLength);
  return /^[=+\-@]/.test(text) ? "'" + text : text;
}

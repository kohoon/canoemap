/* MYCANOE winter campaign. No network or analytics calls. */
(function(){
 'use strict';
 const key='cm_event_winter_2026_hidden_day',url='https://smartstore.naver.com/mycanoe/store-content/detail/10000023282';
 let presented=false,observer=null,timer=null,lastFocus=null;
 function today(){const p=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(Date.now()));return ['year','month','day'].map(k=>p.find(x=>x.type===k).value).join('-');}
 function suppressed(){try{return localStorage.getItem(key)===today();}catch(_){return false;}}
 function visible(el){return el&&getComputedStyle(el).display!=='none'&&getComputedStyle(el).visibility!=='hidden'&&el.getBoundingClientRect().width>0&&el.getBoundingClientRect().height>0;}
 function blocked(){if(document.hidden||document.documentElement.classList.contains('tour-mode'))return true;
  if(visible(document.querySelector('#tripbar.rec')))return true;
  return [...document.querySelectorAll('#gate,#memberBlocked,.modal.open,.auth-modal.open,#onboardingTour.open,#nickModal.open,.weekend-modal.open,#myModal.open,[role="dialog"][aria-modal="true"]')].some(el=>el.id!=='cmWinterEvent'&&visible(el));}
 function stop(){if(observer)observer.disconnect();if(timer)clearInterval(timer);}
 function show(){if(presented||suppressed()){stop();return;}if(blocked())return;presented=true;stop();lastFocus=document.activeElement;
  const modal=document.createElement('section');modal.id='cmWinterEvent';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-label','마이카누 겨울 이벤트');
  modal.innerHTML='<div class="winter-card"><button type="button" class="winter-x" aria-label="겨울 이벤트 닫기">×</button><img class="winter-image" src="/assets/events/mycanoe-winter-2026.jpg" width="1200" height="675" alt="마이카누 겨울 이벤트 — 겨울 할인, 함께타요, 마이버디"><a class="winter-more" target="_blank" rel="noopener noreferrer">겨울 이벤트 자세히 보기 <span aria-hidden="true">↗</span></a><div class="winter-footer"><label><input type="checkbox" class="winter-today">오늘 하루 보지 않기</label><button type="button" class="winter-close">닫기</button></div></div>';
  modal.querySelector('a').href=url;
  if(today()<='2027-01-03'){const calendar=document.createElement('section');calendar.className='winter-calendar';calendar.setAttribute('aria-label','2027 마이카누 캘린더 배부');calendar.innerHTML='<img src="/assets/events/mycanoe-calendar-2027.jpg" width="624" height="734" alt="2027 마이카누 월간포토 탁상 캘린더 실제 모습"><div><span class="winter-calendar-label">캘린더 무료 배부</span><h2>2027년에도<br>물 위의 순간을 함께</h2><p>마이카누 월간포토 탁상 캘린더<br>1인 1부 · 총 부담금 4,000원</p><small>상품가 100원 + 배송비 3,900원<br>1월 3일까지 접수 · 1월 4~8일 순차 발송</small><a class="winter-calendar-more" href="https://smartstore.naver.com/mycanoe/products/13972262085" target="_blank" rel="noopener noreferrer">캘린더 신청하기 ↗</a></div>';modal.querySelector('.winter-footer').before(calendar);}
  function close(){if(modal.querySelector('.winter-today').checked){try{localStorage.setItem(key,today());}catch(_){}}modal.remove();document.removeEventListener('keydown',keyboard,true);if(lastFocus&&lastFocus.isConnected&&typeof lastFocus.focus==='function')lastFocus.focus();document.dispatchEvent(new CustomEvent('canoemap:winter-event-finished'));}
  function keyboard(e){if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close();return;}if(e.key!=='Tab')return;const nodes=[...modal.querySelectorAll('button,a,input')];const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}}
  modal.querySelectorAll('.winter-x,.winter-close').forEach(b=>b.addEventListener('click',close));modal.querySelectorAll('a').forEach(a=>a.addEventListener('click',close));
  modal.querySelector('img').addEventListener('error',close,{once:true});modal.addEventListener('pointerdown',e=>e.stopPropagation());document.body.append(modal);document.addEventListener('keydown',keyboard,true);modal.querySelector('button').focus();
 }
 function ready(){if(suppressed())return;setTimeout(show,1200);timer=setInterval(show,2500);observer=new MutationObserver(()=>{clearTimeout(ready.pending);ready.pending=setTimeout(show,150);});document.querySelectorAll('#gate,#memberBlocked,#nickModal,#onboardingTour').forEach(el=>observer.observe(el,{attributes:true,attributeFilter:['class','style']}));document.addEventListener('canoemap:channel-welcome-finished',()=>setTimeout(show,600));document.addEventListener('visibilitychange',show);}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
})();

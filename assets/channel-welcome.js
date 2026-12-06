/* A server claim, never localStorage, decides whether an account sees this invitation. */
(function () {
  'use strict';
  let pending = false, timer = null;
  const attempted = new Set();
  const icon = paths => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + paths + '</svg>';
  const icons = {
    close: icon('<path d="m6 6 12 12M6 18 18 6"/>'),
    update: icon('<path d="M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 13 3M18 18a8 8 0 0 1-13-3"/>'),
    tour: icon('<circle cx="12" cy="12" r="9"/><path d="m16 8-3 5-5 3 3-5Z"/>'),
    notice: icon('<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>'),
    chat: icon('<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7A8.4 8.4 0 0 1 4 11.5 8.5 8.5 0 0 1 8.7 3.9a8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z"/>')
  };
  function finish() {
    pending = false;
    clearTimeout(timer);
    window.dispatchEvent(new CustomEvent('canoemap:channel-welcome-finished'));
  }
  function sameAccount(user) { return typeof getUser === 'function' && getUser()?.uid === user.uid; }
  function blocked() {
    return document.hidden || navigator.onLine === false || document.body.classList.contains('gate-open') || document.body.classList.contains('member-blocked') ||
      !!document.querySelector('.pmodal-wrap.open,.tmodal-wrap.open,#myModal.open,#nickModal.open,#onboardingTour.open,#tModal.open,#rvModal.open');
  }
  function present() {
    const overlay = document.createElement('div');
    overlay.className = 'cmw-overlay';
    overlay.innerHTML = '<section class="cmw-shell" role="dialog" aria-modal="true" aria-labelledby="cmw-title" aria-describedby="cmw-copy">' +
      '<button class="cmw-close" type="button" aria-label="안내 닫기">' + icons.close + '</button><div class="cmw-content">' +
      '<img class="cmw-logo" src="/pwa-icon.svg?v=20261206-logo2" alt="카누맵 로고" width="66" height="66">' +
      '<div class="cmw-eyebrow">카누맵 카카오톡 채널</div>' +
      '<h2 class="cmw-title" id="cmw-title">카누맵 소식을<br>카카오톡으로 받아보세요</h2>' +
      '<p class="cmw-copy" id="cmw-copy">업데이트 소식과 투어 공지,<br>그 밖의 필요한 안내를 전하기 위해<br>카누맵 채널을 만들었습니다.</p>' +
      '<ul class="cmw-topics"><li>' + icons.update + '업데이트 소식</li><li>' + icons.tour + '투어 공지</li><li>' + icons.notice + '기타 이용 안내</li></ul>' +
      '<div class="cmw-actions"><a class="cmw-add" href="https://pf.kakao.com/_UjExmX/friend" target="_blank" rel="noopener noreferrer">' + icons.chat + '카누맵 채널 추가</a>' +
      '<button class="cmw-later" type="button">나중에</button></div><p class="cmw-foot">채널 추가는 선택이며, 카누맵은 그대로 이용할 수 있어요.</p></div></section>';
    const beforeFocus = document.activeElement;
    const beforeOverflow = document.body.style.overflow;
    const background = [...document.body.children].map(element => ({element, inert: element.inert}));
    background.forEach(({element}) => { element.inert = true; });
    document.body.appendChild(overlay);
    document.body.style.overflow = 'hidden';
    let closed = false;
    function close() {
      if (closed) return;
      closed = true;
      overlay.remove();
      document.body.style.overflow = beforeOverflow;
      background.forEach(({element, inert}) => { element.inert = inert; });
      if (beforeFocus?.isConnected && typeof beforeFocus.focus === 'function') beforeFocus.focus();
      finish();
    }
    overlay.querySelectorAll('.cmw-close,.cmw-later,.cmw-add').forEach(button => button.addEventListener('click', close));
    overlay.addEventListener('click', event => { if (event.target === overlay) close(); });
    overlay.addEventListener('keydown', event => {
      if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); }
      if (event.key === 'Tab') {
        const nodes = [...overlay.querySelectorAll('a,button')];
        const index = nodes.indexOf(document.activeElement);
        if (event.shiftKey && index <= 0) { event.preventDefault(); nodes[nodes.length - 1].focus(); }
        else if (!event.shiftKey && (index < 0 || index === nodes.length - 1)) { event.preventDefault(); nodes[0].focus(); }
      }
    });
    overlay.querySelector('.cmw-add').focus();
  }
  function schedule(user, profile, apiUrl) {
    if (!user?.uid || !user.tok || !profile || !profile.memberId || Number(profile.channelWelcomeVersion) >= 1 || attempted.has(user.uid)) return;
    // Do not let an old session claim an invitation while another account is pending.
    if (pending) return;
    pending = true;
    async function claim() {
      if (!sameAccount(user)) { finish(); return; }
      if (blocked()) { timer = setTimeout(claim, 500); return; }
      attempted.add(user.uid);
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      try {
        const response = await fetch(apiUrl.replace(/\/+$/, '') + '/channel-welcome', {
          method: 'POST', cache: 'no-store', signal: controller.signal,
          headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: user.uid, tok: user.tok})
        });
        if (!response.ok) { finish(); return; }
        const data = await response.json();
        if (!sameAccount(user) || data.ok !== true || data.show !== true) { finish(); return; }
        // A different modal may have opened during the request. Keep the claimed invitation queued.
        function ready() {
          if (!sameAccount(user)) { finish(); return; }
          if (blocked()) { timer = setTimeout(ready, 500); return; }
          present();
        }
        ready();
      } catch (_) { finish(); }
      finally { clearTimeout(timeout); }
    }
    timer = setTimeout(claim, 500);
  }
  window.CanoemapChannelWelcome = Object.freeze({schedule, pending: () => pending});
})();

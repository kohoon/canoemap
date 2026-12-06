/* Public channel links only: never infer membership or message delivery from a click. */
(function () {
  'use strict';
  const home = 'https://pf.kakao.com/_UjExmX';
  window.CanoemapChannel = Object.freeze({
    home,
    subscribeCard() {
      return '<div class="channel-subscribe"><div><strong>공지·행사를 카카오톡으로</strong><span>카누맵 채널을 추가하고 새 소식을 받아보세요.</span></div><a class="channel-action channel-add" href="' + home + '/friend" target="_blank" rel="noopener noreferrer">카누맵 채널 추가 ↗</a></div>';
    },
    message(kind, title, body) {
      const heading = String(title || '').trim(), content = String(body || '').trim();
      if (!heading || !content) return '';
      return '[카누맵 ' + (kind === '행사' ? '행사' : '공지') + '] ' + heading + '\n\n' + content + '\n\nhttps://canoe.crowdbase.kr/';
    }
  });
})();

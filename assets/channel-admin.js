/* Final delivery stays in Kakao's official console. No send API or delivery claim here. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const draftKey = 'mc_channel_message_draft_v1';
  let notices = [], loaded = false, loading = false;
  function preview() {
    $('messagePreview').value = CanoemapChannel.message($('messageKind').value, $('messageTitle').value, $('messageBody').value);
    $('messageCopy').disabled = !$('messagePreview').value;
  }
  function save() {
    preview();
    try {
      localStorage.setItem(draftKey, JSON.stringify({kind: $('messageKind').value, title: $('messageTitle').value, body: $('messageBody').value}));
    } catch (_) { $('messageStatus').textContent = '임시 저장을 사용할 수 없습니다. 창을 닫기 전에 내용을 복사해 주세요.'; }
  }
  try {
    const draft = JSON.parse(localStorage.getItem(draftKey) || 'null');
    if (draft && typeof draft === 'object') {
      $('messageKind').value = draft.kind === '행사' ? '행사' : '공지';
      $('messageTitle').value = String(draft.title || '').slice(0, 80);
      $('messageBody').value = String(draft.body || '').slice(0, 2000);
    }
  } catch (_) { /* A corrupt or unavailable local draft must not break admin tools. */ }
  preview();
  ['messageTitle', 'messageBody', 'messageKind'].forEach(id => $(id).addEventListener('input', save));
  async function load() {
    if (loading || !key) return;
    const requestedKey = key;
    loading = true;
    $('messageRefresh').disabled = true;
    $('messageLoadStatus').textContent = '공지를 불러오는 중…';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      // Public content only. No admin key or member list is sent to Kakao.
      const response = await fetch(API + '/notices', {cache: 'no-store', signal: controller.signal});
      if (!response.ok) throw new Error('notice-read');
      const data = await response.json();
      if (!Array.isArray(data)) throw new Error('notice-format');
      if (key !== requestedKey) return;
      notices = data.filter(n => n && typeof n === 'object');
      const select = $('messageNotice');
      select.replaceChildren(new Option('직접 작성', ''));
      notices.forEach((n, i) => select.add(new Option(String(n.title || '(제목 없음)'), String(i))));
      loaded = true;
      $('messageLoadStatus').textContent = notices.length ? '공지 ' + notices.length + '건' : '등록된 공지가 없습니다. 행사·공지 내용을 직접 작성할 수 있습니다.';
    } catch (_) {
      if (key === requestedKey) $('messageLoadStatus').textContent = '공지를 불러오지 못했습니다. 새로고침하거나 직접 작성해 주세요.';
    } finally {
      clearTimeout(timeout);
      loading = false;
      $('messageRefresh').disabled = false;
    }
  }
  $('messageNotice').onchange = function () {
    if (this.value === '') return;
    const notice = notices[Number(this.value)];
    if (!notice) return;
    if (($('messageTitle').value.trim() || $('messageBody').value.trim()) && !confirm('작성 중인 내용을 선택한 공지로 바꿀까요?')) { this.value = ''; return; }
    $('messageKind').value = '공지';
    $('messageTitle').value = String(notice.title || '').slice(0, 80);
    $('messageBody').value = String(notice.body || '').slice(0, 2000);
    $('messageStatus').textContent = '';
    save();
  };
  $('messageRefresh').onclick = load;
  $('messageCopy').onclick = async function () {
    if (!key) return;
    preview();
    const text = $('messagePreview').value;
    if (!text) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error('clipboard-unavailable');
      await navigator.clipboard.writeText(text);
      $('messageStatus').textContent = '복사했습니다. 카카오 발송 화면에서 붙여넣고 최종 발송해 주세요.';
    } catch (_) {
      $('messagePreview').focus();
      $('messagePreview').select();
      $('messageStatus').textContent = '자동 복사가 차단되었습니다. 선택된 내용을 직접 복사해 주세요.';
    }
  };
  window.CanoemapChannelAdmin = {open() { if (!loaded) load(); }};
  // login() can complete before this external script loads.
  if (key && !$('messagePanel').hidden) window.CanoemapChannelAdmin.open();
})();

(() => {
  const root = document.getElementById('eventWeather');
  if (!root) return;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const date = value => new Date(value + 'T12:00:00+09:00').toLocaleDateString('ko-KR', {month:'long', day:'numeric', weekday:'short', timeZone:'Asia/Seoul'});
  const stamp = value => new Date(value).toLocaleString('ko-KR', {year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false, timeZone:'Asia/Seoul'});
  const value = (n, unit='') => typeof n === 'number' && Number.isFinite(n) ? `${n.toFixed(1).replace(/\.0$/, '')}${unit}` : '미제공';
  const range = (models, field, unit) => {
    const values = models.map(m => m[field]).filter(n => typeof n === 'number' && Number.isFinite(n));
    if (!values.length) return '미제공';
    const min = Math.min(...values), max = Math.max(...values);
    return min === max ? value(min, unit) : `${value(min)} ~ ${value(max, unit)}`;
  };
  function eventHTML(event) {
    const name = `<h3>${esc(event.label)}</h3><p class="weather-dates">${date(event.dates[0])} ~ ${date(event.dates[1])}</p>`;
    const sourceTime = event.elapsed ? `<p class="muted">일정 경과 · 마지막 확인 ${esc(stamp(event.checked_at))}</p>` : '';
    if (event.stage === 'weekly') {
      const w = event.weekly;
      return `<article>${name}${sourceTime}<p><strong>주간 장기 전망</strong> · ${date(w.start)} ~ ${date(w.end)}</p><dl><div><dt>주간 평균기온</dt><dd>${value(w.temperature_2m_mean, '℃')}</dd></div><div><dt>모델평년 대비 기온</dt><dd>${w.temperature_2m_anomaly > 0 ? '+' : ''}${value(w.temperature_2m_anomaly, '℃')}</dd></div><div><dt>주간 강수량 · 앙상블 평균</dt><dd>${value(w.precipitation_mean, 'mm')}</dd></div></dl><p class="muted">주간 값은 행사 당일의 최저·최고기온이나 강수량을 뜻하지 않습니다. 날짜별 바람·돌풍 예보는 아직 제공되지 않습니다.</p></article>`;
    }
    const rows = event.daily.map(day => {
      if (!day.models.length) return `<tr><th scope="row">${date(day.date)}</th><td colspan="5">날짜별 예보 미제공</td></tr>`;
      return `<tr><th scope="row">${date(day.date)}</th><td>${range(day.models,'temperature_2m_min','℃')}<br>${range(day.models,'temperature_2m_max','℃')}</td><td>${range(day.models,'precipitation_sum','mm')}</td><td>${range(day.models,'snowfall_sum','cm')}</td><td>${range(day.models,'wind_speed_10m_max','m/s')}</td><td>${range(day.models,'wind_gusts_10m_max','m/s')}</td></tr>`;
    }).join('');
    return `<article>${name}${sourceTime}<p><strong>날짜별 예보</strong> · GFS·ECMWF 모델 비교</p><div class="weather-table-wrap"><table class="weather-table"><thead><tr><th>날짜</th><th>최저 / 최고</th><th>강수량</th><th>적설량</th><th>최대 풍속</th><th>최대 돌풍</th></tr></thead><tbody>${rows}</tbody></table></div><p class="muted">범위는 제공된 모델들의 예측 차이입니다. 바람은 지상 10m의 하루 최대 예측값이며 호수 수면 실측값이 아닙니다.</p></article>`;
  }
  fetch('weather.json', {cache:'no-store'})
    .then(response => { if (!response.ok) throw new Error('weather'); return response.json(); })
    .then(data => {
      if (data.schema !== 1 || !Array.isArray(data.events) || !Number.isFinite(Date.parse(data.checked_at))) throw new Error('weather schema');
      const ended = new Date() > new Date(data.tracking_until + 'T23:59:59+09:00');
      const stale = !ended && Date.now() - Date.parse(data.checked_at) > 36 * 3600000;
      const meta = root.querySelector('[data-weather-meta]');
      meta.textContent = `자료 확인: ${stamp(data.checked_at)} · 한국시간${ended ? ' · 추적 종료, 마지막 자료 보관' : stale ? ' · 갱신 지연: 최신 예보를 별도로 확인해 주세요' : ''}`;
      if (stale) meta.classList.add('weather-stale');
      root.querySelector('[data-weather-events]').innerHTML = data.events.map(eventHTML).join('');
      root.querySelector('[data-weather-history]').innerHTML = data.history.slice(0,20).map(entry => `<details><summary>${esc(stamp(entry.checked_at))}</summary><ul>${entry.changes.map(c=>`<li>${esc(c)}</li>`).join('')}</ul></details>`).join('') || '<p class="muted">이전 확인 이후 예보 수치 변동이 없습니다.</p>';
    })
    .catch(() => { root.querySelector('[data-weather-meta]').textContent = '예보 자료를 불러오지 못했습니다. 아래 원문에서 확인해 주세요.'; });
})();

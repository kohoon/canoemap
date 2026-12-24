import {REGIONS,STYLES,GEAR,EXPERIENCE,REGION_RANGE,normalizeWeekendProfile} from './schema.mjs';
export function mountForm(host,value={}){
 if(!document.querySelector('link[data-weekend-style]')){const css=document.createElement('link');css.rel='stylesheet';css.href='/assets/weekend/v2/style.css';css.dataset.weekendStyle='1';document.head.append(css);}
 host.classList.add('weekend-form');
 host.innerHTML='<h4>카누잉 위켄드</h4><p>사는 곳과 취향에 맞는 주말 물길 추천을 준비합니다.</p><div class="weekend-region"><label>사는 시·도 <span>필수</span><select data-w="province" aria-label="사는 시·도"><option value="">선택하세요</option></select></label><label>시·군 <span>필수</span><select data-w="city" aria-label="사는 시·군"><option value="">시·도를 먼저 선택하세요</option></select></label></div><p class="weekend-help">구·동·도로명·번지 등 상세주소는 받지 않습니다.</p><fieldset data-w="styles"><legend>선호하는 카누잉 스타일 <span>필수 · 복수 선택</span></legend></fieldset><fieldset data-w="gear"><legend>보유 보트 종류 <span>필수 · 복수 선택</span></legend></fieldset><div class="weekend-region"><label>수상레저 경력 (카누 포함) <span>선택</span><select data-w="experience"><option value="">선택 안 함</option></select></label><label>안내받고 싶은 지역 범위 <span>선택</span><select data-w="regionRange"><option value="">선택 안 함</option></select></label></div><p class="weekend-help">정보는 맞춤 추천에 사용하며 마이페이지에서 수정할 수 있습니다. 카카오톡 수신 신청은 별도이며, 현재 자동 발송은 준비 중입니다.</p>';
 const field=k=>host.querySelector('[data-w="'+k+'"]');
 const option=(key,label)=>{const o=document.createElement('option');o.value=key;o.textContent=label;return o;};
 for(const p of Object.keys(REGIONS))field('province').append(option(p,p));
 function cities(selected=''){const p=field('province').value,values=REGIONS[p]||[];field('city').replaceChildren(option('','선택하세요'),...values.map(c=>option(c,c)));field('city').value=values.includes(selected)?selected:(values.length===1?values[0]:'');}
 field('province').value=value.province||'';cities(value.city);field('province').onchange=()=>cities();
 for(const [key,options] of [['styles',STYLES],['gear',GEAR]])for(const [id,label] of Object.entries(options)){
  const wrap=document.createElement('label');wrap.className='weekend-choice';const box=document.createElement('input');box.type='checkbox';box.value=id;box.checked=(value[key]||[]).includes(id);wrap.append(box,document.createTextNode(label));field(key).append(wrap);
  box.onchange=()=>{if(!box.checked)return;field(key).querySelectorAll('input').forEach(other=>{if(other!==box&&(id==='none'||id==='any'||other.value==='none'||other.value==='any'))other.checked=false;});};
 }
 for(const [id,label] of Object.entries(EXPERIENCE))field('experience').append(option(id,label));
 for(const [id,label] of Object.entries(REGION_RANGE))field('regionRange').append(option(id,label));
 field('experience').value=value.experience||'';field('regionRange').value=value.regionRange||'';
 return {read(){return normalizeWeekendProfile({province:field('province').value,city:field('city').value,styles:[...field('styles').querySelectorAll('input:checked')].map(x=>x.value),gear:[...field('gear').querySelectorAll('input:checked')].map(x=>x.value),experience:field('experience').value,regionRange:field('regionRange').value});},focus(error){const el=field(error.field||'province');(el?.querySelector('input')||el)?.focus();}};
}
export async function openEditor({profile,save}){
 const modal=document.createElement('div');modal.className='weekend-modal';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-label','카누잉 위켄드 정보 수정');
 modal.innerHTML='<div class="weekend-card"><button class="weekend-close" aria-label="닫기" type="button">✕</button><div class="weekend-editor"></div><label class="weekend-editor-consent"><input type="checkbox"> [필수] 입력한 지역·스타일·보유 보트·선택 정보를 맞춤 추천 목적으로 탈퇴 시까지 보관하는 데 동의합니다.</label><p class="weekend-error" role="status"></p><div class="weekend-actions"><button class="weekend-cancel" type="button">취소</button><button class="weekend-save" type="button">저장</button></div></div>';
 document.body.append(modal);const before=document.activeElement,form=mountForm(modal.querySelector('.weekend-editor'),profile||{}),button=modal.querySelector('.weekend-save');let saving=false;
 function close(){if(saving)return;modal.remove();document.removeEventListener('keydown',key);before?.focus();}
 function key(e){if(e.key==='Escape'){e.stopPropagation();close();}if(e.key==='Tab'){const all=[...modal.querySelectorAll('button,input,select')].filter(x=>!x.disabled);if(e.shiftKey&&document.activeElement===all[0]){e.preventDefault();all.at(-1).focus();}else if(!e.shiftKey&&document.activeElement===all.at(-1)){e.preventDefault();all[0].focus();}}}
 document.addEventListener('keydown',key);modal.querySelector('.weekend-close').onclick=close;modal.querySelector('.weekend-cancel').onclick=close;
 button.onclick=async()=>{if(!modal.querySelector('.weekend-editor-consent input').checked){modal.querySelector('.weekend-error').textContent='맞춤 추천 정보 수집·이용에 동의해 주세요.';return;}let value;try{value=form.read();}catch(e){modal.querySelector('.weekend-error').textContent=e.message;form.focus(e);return;}saving=true;button.disabled=true;modal.querySelector('.weekend-error').textContent='저장 중…';try{await save(value);saving=false;close();}catch(e){modal.querySelector('.weekend-error').textContent=e.message||'저장하지 못했습니다.';}finally{saving=false;button.disabled=false;}};
 modal.querySelector('.weekend-close').focus();
}

export async function openCompletion({profile,save,privacyHtml}){
  return new Promise(resolve=>{
   const modal=document.createElement('div');modal.id='returningInfoModal';modal.className='weekend-modal';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-label','기존 회원 추가 정보 입력');
   modal.innerHTML='<div class="weekend-card"><h3>기존 회원 추가 정보 입력</h3><p class="returning-intro"></p><div class="returning-name"><span>기존 사용자명</span><b></b></div><div class="returning-form"></div><label class="signup-consent"><input id="returningPrivacyAgree" type="checkbox"><span><b>[필수] 개인정보 수집·이용 동의</b></span></label><details class="signup-privacy"><summary>내용 보기</summary><div class="returning-privacy-copy"></div></details><p class="returning-message" role="status"></p><button type="button" class="returning-save">저장하고 시작</button></div>';
   modal.querySelector('.returning-intro').textContent=profile.nick+'님, 주말 추천을 위한 정보를 입력해 주세요. 기존 가입 정보는 유지됩니다.';
   modal.querySelector('.returning-name b').textContent=profile.nick;
   modal.querySelector('.returning-name').style.cssText='display:flex;gap:20px;background:#eff7f4;padding:12px;border-radius:10px;margin:14px 0;color:#29554a;font:14px system-ui';
   const button=modal.querySelector('.returning-save');button.style.cssText='width:100%;padding:13px;border:0;border-radius:9px;background:#007f70;color:white;font:700 15px system-ui;cursor:pointer;margin-top:10px';
   document.body.append(modal);const form=mountForm(modal.querySelector('.returning-form'),profile.weekendProfile||{});
   modal.querySelector('.returning-privacy-copy').innerHTML=privacyHtml||'';
   button.onclick=async()=>{
    const message=modal.querySelector('.returning-message');let value;
    try{value=form.read();}catch(e){message.textContent=e.message;form.focus(e);return;}
    if(!modal.querySelector('#returningPrivacyAgree').checked){message.textContent='개인정보 수집·이용에 동의해 주세요.';return;}
    button.disabled=true;message.textContent='저장 중…';
    try{const result=await save(value);modal.remove();resolve(result);}
    catch(e){message.textContent=e.message;button.disabled=false;}
   };
   const trap=e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();return;}if(e.key==='Tab'){const items=[...modal.querySelectorAll('button,input,select,summary')].filter(x=>!x.disabled);if(e.shiftKey&&document.activeElement===items[0]){e.preventDefault();items.at(-1).focus();}else if(!e.shiftKey&&document.activeElement===items.at(-1)){e.preventDefault();items[0].focus();}}};
   modal.addEventListener('keydown',trap);
   modal.querySelector('[data-w="province"]').focus();
  });
 };

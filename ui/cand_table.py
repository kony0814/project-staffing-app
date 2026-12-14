"""인력 찾기의 후보 표(신규 프로젝트 추천·경험 조건 검색 공용). 행에 마우스를 올리면 후보 상세가 팝업으로 뜬다.
키보드로도 같다(2026-12-09 UX 검토): Tab으로 표에 들어가 ↑↓로 행을 옮기면 팝업, Space·Enter로 선택/해제, Esc로 팝업 닫기.

st.dataframe/st.data_editor(캔버스 표)는 셀에 마우스를 올렸을 때 정보를 띄울 수 없어서 st.components.v2 사용자 컴포넌트(HTML 표)로 만들었다.
칸 구성은 cols(칸 정의 목록)로 넘긴다. selectable=True(추천 화면)면 왼쪽에 선택 칸이 생기고,
선택 상태는 컴포넌트 state 'selected'(직원ID 목록)로 파이썬에 돌아온다. 파이썬 쪽 기준은 st.session_state['sel'][직무].

칸 정의: {"k": 행 키, "label": 머리글, "type": id|text|muted|proj|num|center|score|flag|avail|chips|dot, "group": 묶음 머리글, ...}
  flag  → 값이 참이면 {"tag": 색 이름, "text": 글자} 배지 / avail → 점+글자(색은 "tone" 키가 가리키는 행 값: ok·soon·no)
  chips → [[이름, 일치 여부], ...] 를 일치(파랑)/불일치(회색) 칩으로
  dot   → 참이면 ●(파랑, 일치), 거짓이면 ✕(회색, 불일치), None이면 ○(회색, 조건으로 고르지 않음).
          같은 "group"이 이어지는 칸은 머리글 두 줄(위: 묶음 이름, 아래: 칸 이름)로 묶는다.
          (2026-12-10 사용자 요청: 경험 조건 검색의 '일치 조건'을 행마다 '● 상품 ● 발주처…'로 되풀이하지 말고 머리글에 조건 이름, 칸에 ●/○.
           2026-12-13 사용자 요청: 상품·발주처·지역·공종 4칸을 고정하고 고른 조건 ●, 고르지 않은 조건 ○ → 고른 조건의 불일치는 ✕)
id 칸은 행의 name(가상 이름)을 앞에, 사번을 뒤에 작게 쓴다(2026-12-14). 팝업 머리에는 photo(가상 얼굴 일러스트 data URI)를 둔다.
팝업은 행의 id·name·photo·status·status_tone·job·role·long·avail_from·avail_note·run_months·key_roles·n_projects·ev_title·ev_project·ev_sub·exp를 쓴다.
"""
from __future__ import annotations

from typing import Any

import streamlit as st
import streamlit.components.v2  # noqa: F401  (st.components.v2)

_CSS = r"""
:host { display:block; font-family:inherit; }
.ct-wrap { overflow:auto; border:1px solid #E1E6EE; border-radius:10px; background:#fff; }
table.ct { border-collapse:separate; border-spacing:0; width:100%; font-size:13px; color:#0F1B2D; }
/* 머리글 고정은 thead 전체에(머리글이 두 줄일 때 아랫줄이 윗줄을 덮지 않게) */
.ct thead { position:sticky; top:0; z-index:1; }
.ct thead th { background:#F6F8FB; color:#5B6B82; font-weight:600; font-size:12px; text-align:center;
  padding:9px 6px; border-bottom:1px solid #E1E6EE; white-space:nowrap; }
.ct thead th.grp { padding:6px 6px 4px; color:#334155; }
.ct thead th.sub { padding:4px 6px 6px; font-size:11.5px; font-weight:500; }
.ct td.dot { padding-left:4px; padding-right:4px; }
/* ● 일치(파랑) · ✕ 불일치(진한 회색) · ○ 조건으로 고르지 않음(회색, 흰 바탕 대비 3:1 이상 #7F8C9E 약 3.4:1 — 그래픽 요소 기준) */
.dt { display:inline-block; width:14px; font-size:14px; line-height:1; color:#7F8C9E; }
.dt.on { color:#2563EB; }
.dt.x { color:#5F6E84; font-size:12px; font-weight:700; }
/* 정렬(2026-12-10 사용자 요청 "가운데 정렬 우선"): 기본 가운데, 프로젝트명·일치 조건 칩(.l)만 왼쪽 */
.ct tbody td { padding:8px 6px; border-bottom:1px solid #F0F3F7; white-space:nowrap; text-align:center; }
/* 칸 좌우 여백 10 → 6px(표 양 끝만 10px): 1366px 화면에서도 오른쪽 끝 '핵심직책 이력'까지 한 화면에 들게(2026-12-10 사용자 요청) */
.ct th:first-child, .ct td:first-child { padding-left:10px; }
.ct th:last-child, .ct td:last-child { padding-right:10px; }
.ct td.l, .ct th.l { text-align:left; }
.ct tbody tr { cursor:default; outline:none; }
.ct tbody tr:hover td { background:#F5F8FF; }
.ct tbody tr.on td { background:#EAF1FF; }
.ct tbody tr.pin td:first-child { box-shadow:inset 3px 0 0 #2563EB; }
/* 키보드로 행에 가면(Tab·↑↓) 마우스를 올린 것과 같이 보이고 팝업이 뜬다 */
.ct tbody tr:focus-visible td { background:#EEF4FF; box-shadow:inset 0 1px 0 #2563EB, inset 0 -1px 0 #2563EB; }
.ct tbody tr:focus-visible td:first-child { box-shadow:inset 3px 0 0 #2563EB, inset 0 1px 0 #2563EB, inset 0 -1px 0 #2563EB; }
.ct td.num { font-variant-numeric:tabular-nums; }
.ct .pid { font-weight:600; }
.ct .pid .sid { margin-left:5px; font-size:11.5px; font-weight:500; color:#5F6E84; }
/* 근거 프로젝트(프로젝트명) 칸: 표 폭의 20%까지(최소 120px), 남는 폭은 다른 칸에도 고르게 나눈다(예전: 최대 210px 고정).
   좁은 화면(1366px·메뉴 펼침)에서는 이 칸이 먼저 '…'로 줄어 오른쪽 끝 '핵심직책 이력'까지 한 화면에 든다.
   20% = 메뉴를 숨긴 1366px에서 약 246px로 프로젝트명 90%가 다 보이는 폭(이름 중간값 214px, 90% 232px, 13px 글꼴).
   2026-12-10 사용자 지적: 남는 폭을 모두 이 칸에 주면(width:100%) 메뉴를 숨겼을 때 이 칸만 넓고 다른 칸은 빽빽했다.
   전체 이름은 마우스를 올리면(title)·후보 상세 팝업에 나온다. (max-width:0 = 글자 폭을 칸 최소 폭에 안 셈) */
/* 2026-12-14: 첫 칸에 이름이 붙어(이름 · 사번) 1366px 추천 표가 18px 넘쳐 최소 폭 120 → 96px */
.ct td.proj { width:20%; max-width:0; min-width:70px; overflow:hidden; text-overflow:ellipsis; }
/* 선정 상태 배지 칸(2026-12-14): 배지가 둘이면 위아래로 쌓아 칸이 넓어지지 않게 */
.ct td.tg { white-space:normal; line-height:1.2; }
.ct td.tg .stg { margin:1px 0; }
.ct .muted { color:#5F6E84; }
.ct td.muted { font-size:12px; }
.ct-hint { font-size:11.5px; color:#5F6E84; margin-top:6px; }
.ct input[type=checkbox] { width:16px; height:16px; accent-color:#2563EB; cursor:pointer; margin:0; vertical-align:middle; }
/* 점수 칸 최소 폭 100 → 60px(막대 24 + 숫자 30): 막대는 크기 비교용이라 짧아도 된다 */
.score { display:flex; align-items:center; gap:6px; min-width:60px; }
.score .bar { flex:1; min-width:24px; height:6px; background:#EDF1F6; border-radius:999px; overflow:hidden; }
.score .bar i { display:block; height:100%; background:#2563EB; border-radius:999px; }
.score b { font-weight:600; width:30px; text-align:right; font-variant-numeric:tabular-nums; }
.tag { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11.5px; font-weight:600; }
.tag.sim { background:#E3F4EC; color:#0F6B45; }
.tag.long { background:#FFF1DB; color:#8A5300; }
.tag.key { background:#EAF1FF; color:#1D4ED8; }
.tag.succ { background:#F1ECFB; color:#5B3EA6; }
.av { display:inline-flex; align-items:center; gap:6px; }
.av i { width:8px; height:8px; border-radius:50%; display:inline-block; }
.av i { background:#94A3B8; } .av.ok i { background:#16A34A; } .av.soon i { background:#D97706; } .av.no i { background:#DC2626; }
.mc { display:inline-block; padding:1px 7px; border-radius:6px; font-size:11.5px; font-weight:600; margin-right:4px; background:#F1F4F9; color:#5F6E84; }
.mc.on { background:#EEF4FF; color:#1D4ED8; }
.empty { padding:28px; text-align:center; color:#5F6E84; font-size:13px; }
.stg { display:inline-flex; align-items:center; gap:2px; padding:1px 5px; border-radius:999px; font-size:11px; font-weight:600; white-space:nowrap; }
.stg i { font-style:normal; font-size:10.5px; }
.stg.ok { background:#E3F4EC; color:#0F6B45; } .stg.sel { background:#EAF1FF; color:#1D4ED8; }
.stg.delay { background:#FFF1DB; color:#8A5300; } .stg.review { background:#FDECEA; color:#B42318; }
.stg.none, .stg.out { background:#EEF2F7; color:#475569; }

/* 후보 상세 팝업 */
.ct-pop { position:fixed; z-index:100000; width:380px; background:#fff; border:1px solid #DDE3EC; border-radius:12px;
  box-shadow:0 14px 36px rgba(15,27,45,.20); padding:14px 16px 12px; font-size:12.5px; color:#334155; pointer-events:none; }
.ct-pop[hidden] { display:none; }
.ct-pop .hd { display:flex; align-items:center; gap:12px; }
.ct-pop .hd .ph { width:56px; height:56px; border-radius:12px; flex:none; border:1px solid #E1E6EE; background:#F6F8FB; }
.ct-pop .hd .who { flex:1; min-width:0; }
.ct-pop .hd .st { align-self:flex-start; }
.ct-pop .hd b { font-size:15px; color:#0F1B2D; font-weight:700; }
.ct-pop .hd .sid { margin-left:6px; font-size:12px; font-weight:600; color:#5F6E84; }
.ct-pop .sub { color:#5F6E84; font-size:12px; margin-top:2px; }
.ct-pop .st { display:inline-flex; align-items:center; gap:5px; font-size:11.5px; font-weight:600; padding:2px 8px; border-radius:999px;
  background:#F1F4F9; color:#334155; white-space:nowrap; }
.ct-pop .st i { width:7px; height:7px; border-radius:50%; background:#94A3B8; }
.ct-pop .st.ok i { background:#16A34A; } .ct-pop .st.soon i { background:#D97706; }
.ct-pop .grid { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin:10px 0 8px; }
.ct-pop .grid div { background:#F8FAFC; border:1px solid #E8EDF3; border-radius:8px; padding:7px 9px; min-width:0; }
.ct-pop .grid span { display:block; font-size:11px; color:#5F6E84; }
.ct-pop .grid b { display:block; font-size:13.5px; color:#0F1B2D; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.ct-pop .grid em { display:block; font-style:normal; font-size:11px; color:#5F6E84; margin-top:1px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.ct-pop .ev { background:#EEF4FF; border-radius:8px; padding:7px 9px; margin-bottom:8px; }
.ct-pop .ev span { display:block; font-size:11px; color:#1D4ED8; font-weight:600; }
.ct-pop .ev b { display:block; font-size:12.5px; color:#0F1B2D; font-weight:600; white-space:normal; }
.ct-pop .ev em { font-style:normal; font-size:11px; color:#5B6B82; }
.ct-pop .xh { font-size:11px; color:#5F6E84; font-weight:600; margin:2px 0 4px; }
.ct-pop table { width:100%; border-collapse:collapse; font-size:11.5px; }
.ct-pop td { padding:4px 0; border-top:1px solid #F0F3F7; vertical-align:top; }
.ct-pop td.p { max-width:190px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; padding-right:6px; color:#0F1B2D; }
.ct-pop td.r { color:#5B6B82; padding-right:6px; white-space:nowrap; }
.ct-pop td.m { white-space:nowrap; letter-spacing:1px; color:#2563EB; padding-right:6px; }
.ct-pop td.m .nx { color:#5F6E84; font-size:10px; font-weight:700; letter-spacing:3px; margin-left:1px; }
.ct-pop td.d { white-space:nowrap; color:#5F6E84; text-align:right; }
.ct-pop .ft { font-size:10.5px; color:#5F6E84; margin-top:6px; }
"""

_JS = r"""
// 키보드로 선택(Space)한 행: 파이썬 왕복 뒤 다시 그려질 때 포커스를 돌려준다. 다시 그리기가 두 번(옛 값 → 새 값) 올 수 있어
// 한 번 쓰고 지우지 않고 몇 초 동안 유지한다. 모듈 범위 변수라 다시 그려도 남는다.
let PENDING_FOCUS = null;
export default function (component) {
  const { data, parentElement, setStateValue } = component;
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let root = parentElement.querySelector('.ct-root');
  if (!root) { root = document.createElement('div'); root.className = 'ct-root'; parentElement.appendChild(root); }
  const rows = (data && data.rows) || [];
  const sel = new Set((data && data.selected) || []);
  const pinned = new Set((data && data.pinned) || []);
  const byId = {};
  rows.forEach((r) => { byId[r.id] = r; });

  const cols = (data && data.cols) || [];
  const selectable = !!(data && data.selectable);
  // 칸은 가운데 정렬이 기본(CSS). 길이가 제각각인 프로젝트명(proj)과 칩 묶음(chips)만 왼쪽(l).
  const cellCls = { id: 'pid', muted: 'muted', proj: 'proj l', num: 'num', chips: 'l', dot: 'dot', tags: 'tg' };
  const isLeft = (c) => c.type === 'proj' || c.type === 'chips';
  const cell = (c, r) => {
    const v = r[c.k];
    const cls = cellCls[c.type] || '';
    let inner;
    switch (c.type) {
      case 'score':
        inner = `<div class="score"><div class="bar"><i style="width:${Math.max(0, Math.min(100, Number(v) || 0))}%"></i></div><b>${Number(v || 0).toFixed(1)}</b></div>`;
        break;
      case 'flag':
        // 배지 글자: 칸 정의의 text, 없으면 행 값(예: 장기·핵심 인력 화면의 '핵심직책'·'승계 후보')
        // 배지 색: 칸 정의의 tag, 또는 tagk가 가리키는 행 값(행마다 다른 색)
        inner = v ? `<span class="tag ${esc(c.tagk ? r[c.tagk] : c.tag)}">${esc(c.text || v)}</span>` : '';
        break;
      case 'tags':
        // [글자, 색 구분] 목록 → 상태 배지들(선정 상태·현재 조건 미충족, 2026-12-14). 기호 + 글자(색만으로 알리지 않음)
        inner = (v || []).map((x) => `<span class="stg ${esc(x[1])}" title="${esc(x[3] || x[0])}"><i aria-hidden="true">${esc(x[2] || '')}</i>${esc(x[0])}</span>`).join('');
        break;
      case 'avail':
        inner = `<span class="av ${esc(r[c.tone || (c.k + '_tone')] || '')}"><i></i>${esc(v)}</span>`;
        break;
      case 'chips':
        inner = (v || []).map((x) => `<span class="mc ${x[1] ? 'on' : ''}">${x[1] ? '●' : '○'} ${esc(x[0])}</span>`).join('');
        break;
      case 'id':
        // 이름 · 사번(2026-12-14 사용자 요청: 사번에 가상 이름). 이름이 없으면 사번만.
        inner = r.name ? `${esc(r.name)}<span class="sid">${esc(v)}</span>` : esc(v);
        break;
      case 'dot': {
        // true = 고른 조건과 일치 ●, false = 고른 조건과 불일치 ✕, null = 조건으로 고르지 않음 ○
        const [cl, mk, tx] = v === true ? ['on', '●', '일치'] : v === false ? ['x', '✕', '불일치'] : ['na', '○', '조건 선택 안 함'];
        inner = `<span class="dt ${cl}" role="img" title="${esc(c.label)} ${tx}" aria-label="${esc(c.label)} ${tx}">${mk}</span>`;
        break;
      }
      default:
        inner = esc(v);
    }
    const title = c.type === 'proj' ? ` title="${esc(v)}"` : '';
    return `<td class="${cls}"${title}>${inner}</td>`;
  };
  // 머리글: "group"이 있는 칸은 두 줄(위: 묶음 이름 colspan, 아래: 칸 이름), 나머지 칸은 두 줄에 걸친다(rowspan).
  const hasGroup = cols.some((c) => c.group);
  let head;
  if (!hasGroup) {
    head = '<tr>' + (selectable ? '<th>선택</th>' : '')
      + cols.map((c) => `<th${isLeft(c) ? ' class="l"' : ''}>${esc(c.label)}</th>`).join('') + '</tr>';
  } else {
    let r1 = selectable ? '<th rowspan="2">선택</th>' : '', r2 = '';
    cols.forEach((c, i) => {
      if (!c.group) { r1 += `<th rowspan="2"${isLeft(c) ? ' class="l"' : ''}>${esc(c.label)}</th>`; return; }
      if (i === 0 || cols[i - 1].group !== c.group) {
        let n = 0;
        for (let j = i; j < cols.length && cols[j].group === c.group; j++) n++;
        r1 += `<th colspan="${n}" class="grp">${esc(c.group)}</th>`;
      }
      r2 += `<th class="sub">${esc(c.label)}</th>`;
    });
    head = `<tr>${r1}</tr><tr>${r2}</tr>`;
  }
  // 행은 키보드로도 다닐 수 있다(tabindex=0, ↑↓ 이동, Space·Enter 선택). 체크 칸은 행이 대신 받으므로 Tab 순서에서 뺀다.
  const body = rows.map((r) => {
    const on = sel.has(r.id);
    const trCls = [on ? 'on' : '', pinned.has(r.id) ? 'pin' : ''].join(' ').trim();
    return `<tr data-id="${esc(r.id)}" class="${trCls}" tabindex="0"${selectable ? ` aria-selected="${on}"` : ''}>`
      + (selectable ? `<td><input type="checkbox" tabindex="-1" data-id="${esc(r.id)}" ${on ? 'checked' : ''} aria-label="${esc(r.id)} 선택"></td>` : '')
      + cols.map((c) => cell(c, r)).join('') + '</tr>';
  }).join('');
  const h = (data && data.height) || 480;
  const hint = `<div class="ct-hint">키보드: Tab으로 표에 들어가 ↑↓로 이동하면 상세가 뜹니다${selectable ? ' · Space로 선택/해제' : ''}.</div>`;
  root.innerHTML = rows.length
    ? `<div class="ct-wrap" style="max-height:${h}px"><table class="ct"><thead>${head}</thead><tbody>${body}</tbody></table></div>${hint}<div class="ct-pop" hidden></div>`
    : `<div class="ct-wrap"><div class="empty">${esc((data && data.empty) || '조건에 맞는 후보가 없습니다.')}</div></div>`;
  if (!rows.length) return;

  // 선택: 체크할 때마다 전체 선택 목록을 파이썬으로 보낸다.
  root.querySelectorAll('input[type=checkbox]').forEach((cb) => {
    cb.addEventListener('change', () => {
      const id = cb.dataset.id;
      if (cb.checked) sel.add(id); else sel.delete(id);
      const tr = cb.closest('tr');
      tr.classList.toggle('on', cb.checked);
      tr.setAttribute('aria-selected', String(cb.checked));
      setStateValue('selected', Array.from(sel));
    });
  });

  // 후보 상세 팝업: 행에 마우스를 올리면 커서 옆에 뜬다.
  const pop = root.querySelector('.ct-pop');
  let timer = null, mx = 0, my = 0;
  const place = () => {
    const w = pop.offsetWidth, ht = pop.offsetHeight, vw = window.innerWidth, vh = window.innerHeight;
    let x = mx + 18, y = my + 16;
    if (x + w > vw - 8) x = Math.max(8, mx - w - 18);
    if (y + ht > vh - 8) y = Math.max(8, vh - ht - 8);
    pop.style.left = x + 'px'; pop.style.top = y + 'px';
  };
  // 관련 경험의 일치 표시: ● 일치 · ✕ 불일치(검색 표와 같은 기호. ○는 '조건으로 고르지 않음'이라 여기서는 쓰지 않는다, 2026-12-14)
  const dots = (m, n) => '●'.repeat(m) + (n > m ? `<span class="nx">${'✕'.repeat(n - m)}</span>` : '');
  const show = (r) => {
    const exp = (r.exp || []).map((e) => `<tr><td class="p" title="${esc(e[0])}">${esc(e[0])}</td><td class="r">${esc(e[1])}</td>`
      + `<td class="m" title="일치 ${e[2]}/${data.n_cond}">${dots(e[2], data.n_cond)}</td><td class="d">${esc(e[3])}</td></tr>`).join('');
    // 머리: 사진(가상 얼굴 일러스트) | 이름·사번 / 직무·직책 | 상태 (2026-12-14 사용자 요청: 팝업에 사진)
    pop.innerHTML = `<div class="hd">`
      + (r.photo ? `<img class="ph" src="${esc(r.photo)}" alt="${esc(r.name || r.id)} 사진(가상 일러스트)">` : '')
      + `<div class="who"><div><b>${esc(r.name || r.id)}</b>${r.name ? `<span class="sid">${esc(r.id)}</span>` : ''}</div>`
      + `<div class="sub">${esc(r.job)} · ${esc(r.role)}${r.long ? ' · 장기 근무자' : ''}</div></div>`
      + `<span class="st ${esc(r.status_tone)}"><i></i>${esc(r.status)}</span></div>`
      + `<div class="grid">`
      + `<div><span>가용 시점</span><b>${esc(r.avail_from || '-')}</b><em title="${esc(r.avail_note)}">${esc(r.avail_note || '') || '&nbsp;'}</em></div>`
      + `<div><span>연속 투입</span><b>${r.run_months == null ? '-' : esc(r.run_months) + '개월'}</b><em>${r.long ? '장기 근무자' : '&nbsp;'}</em></div>`
      + `<div><span>핵심직책 이력</span><b>${esc(r.key_roles || '없음')}</b></div>`
      + `<div><span>경험 프로젝트</span><b>${esc(r.n_projects)}건</b></div></div>`
      + (r.ev_project ? `<div class="ev"><span>${esc(r.ev_title)}</span><b>${esc(r.ev_project)}</b><em>${esc(r.ev_sub)}</em></div>` : '')
      + (exp ? `<div class="xh">${esc(data.exp_title || '관련 경험 (일치 조건 많은 순)')}</div><table>${exp}</table>` : '')
      + `<div class="ft">${esc(data.foot || '')}</div>`;
    pop.dataset.id = r.id;
    pop.hidden = false;
    place();
  };
  const hide = () => { clearTimeout(timer); timer = null; pop.hidden = true; };
  // 선택(체크) 칸 위에서는 팝업을 띄우지 않는다: 체크할 때 팝업이 가리지 않게.
  const onMove = (tr, e) => {
    mx = e.clientX; my = e.clientY;
    if (selectable && e.target.closest('td') === tr.firstElementChild) { hide(); return; }
    if (pop.hidden) {
      if (!timer) timer = setTimeout(() => { timer = null; const r = byId[tr.dataset.id]; if (r) show(r); }, 120);
    } else if (pop.dataset.id !== tr.dataset.id) {
      const r = byId[tr.dataset.id]; if (r) show(r);
    } else {
      place();
    }
  };
  // 키보드: 행에 포커스가 가면 행 아래쪽에 팝업을 띄운다(마우스 올림과 같은 내용).
  const showAtRow = (tr) => {
    const r = byId[tr.dataset.id];
    if (!r) return;
    const b = tr.getBoundingClientRect();
    mx = b.left + Math.min(260, b.width / 3); my = b.bottom - 6;
    clearTimeout(timer); timer = null;
    show(r);
  };
  // mouseenter는 쓰지 않는다: 대상이 행 전체라 체크 칸인지 알 수 없고, 다시 그린 직후(체크 후) 커서가 가만히 있어도 발생한다.
  // :focus-visible = 키보드로 온 포커스. 마우스로 행을 눌러 생긴 포커스에는 팝업을 붙여 두지 않는다.
  const kbdFocus = (tr) => tr.matches(':focus-visible');
  root.querySelectorAll('tbody tr').forEach((tr) => {
    tr.addEventListener('mousemove', (e) => onMove(tr, e));
    tr.addEventListener('mouseleave', () => { if (!kbdFocus(tr)) hide(); });
    tr.addEventListener('focus', () => { if (kbdFocus(tr)) showAtRow(tr); });
    tr.addEventListener('blur', hide);
    tr.addEventListener('keydown', (e) => {
      if (e.target !== tr) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        const n = e.key === 'ArrowDown' ? tr.nextElementSibling : tr.previousElementSibling;
        if (n) { e.preventDefault(); n.scrollIntoView({ block: 'nearest' }); n.focus({ preventScroll: true }); }
      } else if (selectable && (e.key === ' ' || e.key === 'Enter')) {
        const cb = tr.querySelector('input[type=checkbox]');
        if (cb) { e.preventDefault(); PENDING_FOCUS = { id: tr.dataset.id, at: Date.now() }; cb.click(); }
      } else if (e.key === 'Escape') {
        hide();
      }
    });
  });
  const wrap = root.querySelector('.ct-wrap');
  // 표 안을 스크롤하면 팝업을 닫는다. 단, 키보드로 행을 옮기는 중(행에 키보드 포커스)이면 그대로 둔다.
  wrap.addEventListener('scroll', () => {
    const a = root.getRootNode().activeElement || document.activeElement;
    if (!(a && a.matches && a.matches('tbody tr:focus-visible'))) hide();
  });
  // 키보드로 선택한 뒤 다시 그려지면(파이썬 왕복) 그 행에 포커스를 되돌린다.
  if (PENDING_FOCUS && Date.now() - PENDING_FOCUS.at < 4000) {
    const tr = Array.from(root.querySelectorAll('tbody tr')).find((x) => x.dataset.id === PENDING_FOCUS.id);
    if (tr) setTimeout(() => tr.focus({ preventScroll: true }), 0);
  } else {
    PENDING_FOCUS = null;
  }
}
"""

_COMPONENT = streamlit.components.v2.component("cand_table", css=_CSS, js=_JS)


def _noop() -> None:
    return None


def selection_from_frontend(key: str) -> list[str] | None:
    """직전 실행 이후 화면에서 바뀐 선택 목록(없으면 None). 컴포넌트를 그리기 전에 읽어야 체크가 되돌아가지 않는다."""
    state = st.session_state.get(key)
    if state is None:
        return None
    try:
        val = state["selected"]
    except (KeyError, TypeError):
        return None
    return None if val is None else list(val)


def reset_selection(key: str) -> None:
    """선택 초기화: 컴포넌트 쪽 선택 상태도 비운다(컴포넌트를 그리기 전에만 호출)."""
    state = st.session_state.get(key)
    if state is not None:
        try:
            state["selected"] = []
        except (KeyError, TypeError):
            pass


def candidate_table(rows: list[dict[str, Any]], cols: list[dict[str, Any]], key: str, *, selectable: bool = False,
                    selected: list[str] | None = None, pinned: list[str] | None = None, n_cond: int = 3,
                    height: int = 480, foot: str = "", empty: str = "조건에 맞는 후보가 없습니다.", exp_title: str = "") -> None:
    """후보 표를 그린다. rows 값은 JSON으로 보낼 수 있는 파이썬 기본형(str·int·float·bool·None·list)이어야 한다.
    exp_title: 팝업 아래 이력 표 제목(기본 '관련 경험 (일치 조건 많은 순)', 장기·핵심 인력 화면은 '최근 투입 이력')."""
    payload = {"rows": rows, "cols": cols, "selectable": selectable, "selected": selected or [], "pinned": pinned or [],
               "n_cond": n_cond, "height": height, "foot": foot, "empty": empty, "exp_title": exp_title}
    if selectable:
        _COMPONENT(data=payload, default={"selected": selected or []}, key=key, on_selected_change=_noop)
    else:
        _COMPONENT(data=payload, key=key)

/* Workspace page. All data comes from window.SELA_WS, which the Flask view renders
   from the database (members, busy_schedules, tasks, best_slots). Nothing is hardcoded. */
(function () {
  const W = window.SELA_WS;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const COLORS = ['#2F7BEF', '#E5566D', '#E0A030', '#17A673', '#7C72FF', '#0EA5E9'];
  const color = u => COLORS[Math.max(0, W.members.indexOf(u)) % COLORS.length];
  const t2m = t => { const p = String(t).split(':'); return (+p[0]) * 60 + (+p[1] || 0); };
  const m2t = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
  const DAY_START = 7 * 60, DAY_END = 22 * 60;
  const todayIdx = (new Date().getDay() + 6) % 7;

  let sel = new Set(W.members), commonOn = false, pick = null;

  /* ---------- views ---------- */
  const TITLES = { overview: 'Ringkasan', week: 'Jadwal Mingguan', add: 'Tambah Jadwal', tasks: 'Tugas & Tenggat', team: 'Tim' };
  const KEY = 'sela:view:' + W.id;
  function show(v) {
    if (!TITLES[v]) v = 'overview';
    $$('[data-view-pane]').forEach(p => { p.hidden = p.dataset.viewPane !== v; });
    $$('[data-nav]').forEach(b => b.classList.toggle('on', b.dataset.nav === v));
    $('#viewTitle').textContent = TITLES[v];
    $('#viewActions').hidden = !(v === 'overview' || v === 'week');
    try { sessionStorage.setItem(KEY, v); } catch (e) {}
  }
  $$('[data-nav]').forEach(b => b.addEventListener('click', () => show(b.dataset.nav)));
  $$('[data-nav-link]').forEach(b => b.addEventListener('click', () => show(b.dataset.navLink)));
  let start = 'overview'; try { start = sessionStorage.getItem(KEY) || 'overview'; } catch (e) {}
  show(start);

  /* ---------- availability maths (same rules as scheduler.py) ---------- */
  function merged(day, users, lo, hi) {
    const iv = [];
    W.schedules.forEach(s => {
      if (s.day === day && users.has(s.username)) {
        const a = Math.max(lo, t2m(s.start_time)), b = Math.min(hi, t2m(s.end_time));
        if (a < b) iv.push([a, b]);
      }
    });
    iv.sort((x, y) => x[0] - y[0]);
    const out = [];
    iv.forEach(([a, b]) => { if (!out.length || a > out[out.length - 1][1]) out.push([a, b]); else out[out.length - 1][1] = Math.max(out[out.length - 1][1], b); });
    return out;
  }
  function freeWindows(day, users, lo, hi, min) {
    const out = []; let cur = lo;
    merged(day, users, lo, hi).forEach(([a, b]) => { if (a - cur >= min) out.push([cur, a]); cur = Math.max(cur, b); });
    if (hi - cur >= min) out.push([cur, hi]);
    return out;
  }
  function commonFree() {
    if (!sel.size) return [];
    const out = [];
    W.days.forEach(d => freeWindows(d, sel, DAY_START, DAY_END, 30).forEach(([a, b]) => out.push({ day: d, s: a, e: b })));
    return out;
  }
  const dur = m => { const h = Math.floor(m / 60), r = m % 60; return h && r ? `${h}j ${r}m` : h ? `${h} jam` : `${r} menit`; };

  /* ---------- split activity text at opening parenthesis ---------- */
  function splitActivity(act) {
    const str = String(act || '').trim();
    const idx = str.indexOf('(');
    if (idx > 0) {
      return {
        title: str.slice(0, idx).trim(),
        detail: str.slice(idx).trim()
      };
    }
    return { title: str, detail: '' };
  }

  /* ---------- overlap layout helper for calendar blocks ---------- */
  function layoutDayEvents(items) {
    const sorted = [...items].sort((a, b) => t2m(a.start_time) - t2m(b.start_time) || t2m(a.end_time) - t2m(b.end_time));
    const placed = [];
    const groups = [];
    let curGroup = [], curMaxEnd = -1;

    sorted.forEach(item => {
      const s = t2m(item.start_time), e = t2m(item.end_time);
      if (e <= s) return;
      if (!curGroup.length || s < curMaxEnd) {
        curGroup.push({ item, s, e });
        curMaxEnd = Math.max(curMaxEnd, e);
      } else {
        groups.push(curGroup);
        curGroup = [{ item, s, e }];
        curMaxEnd = e;
      }
    });
    if (curGroup.length) groups.push(curGroup);

    groups.forEach(g => {
      const laneEnds = [];
      const entries = [];
      g.forEach(ev => {
        let lane = laneEnds.findIndex(end => end <= ev.s);
        if (lane === -1) { lane = laneEnds.length; laneEnds.push(ev.e); }
        else laneEnds[lane] = ev.e;
        entries.push({ ...ev, lane });
      });
      const cols = laneEnds.length;
      entries.forEach(ev => placed.push({ ...ev, cols }));
    });
    return placed;
  }

  /* ---------- Google Calendar + summary ---------- */
  function openGoogleCalendar(dayOrLabel, startMins, endMins) {
    let day = dayOrLabel, s = startMins, e = endMins;
    if (typeof s !== 'number' || typeof e !== 'number') {
      const m = String(dayOrLabel).match(/([A-Za-z']+)[,\s]+(\d{1,2}:\d{2})\s*[–-]\s*(\d{1,2}:\d{2})/);
      if (m) { day = m[1]; s = t2m(m[2]); e = t2m(m[3]); }
    }
    const label = (typeof s === 'number' && typeof e === 'number') ? `${day}, ${m2t(s)}–${m2t(e)}` : String(dayOrLabel);
    const title = encodeURIComponent(W.isSolo ? `Sesi Fokus / Belajar — ${W.name}` : `Rapat Tim — ${W.name}`);
    const details = encodeURIComponent(`Waktu pilihan: ${label}\nPeserta: ${W.members.join(', ')}\nDibuat melalui sela.id`);

    let dateQuery = '';
    const targetIdx = W.days.indexOf(day);
    if (targetIdx !== -1 && typeof s === 'number' && typeof e === 'number') {
      const now = new Date();
      const nowMins = now.getHours() * 60 + now.getMinutes();
      let diffDays = (targetIdx - todayIdx + 7) % 7;
      if (diffDays === 0 && e <= nowMins) diffDays = 7;
      const dt = new Date(now.getFullYear(), now.getMonth(), now.getDate() + diffDays);
      const pad = n => String(n).padStart(2, '0');
      const ymd = `${dt.getFullYear()}${pad(dt.getMonth() + 1)}${pad(dt.getDate())}`;
      const safeE = Math.min(e, 23 * 60 + 59);
      const startStr = `${ymd}T${pad(Math.floor(s / 60))}${pad(s % 60)}00`;
      const endStr = `${ymd}T${pad(Math.floor(safeE / 60))}${pad(safeE % 60)}00`;
      dateQuery = `&dates=${startStr}/${endStr}`;
    }

    window.open(`https://calendar.google.com/calendar/render?action=TEMPLATE&text=${title}${dateQuery}&details=${details}`, '_blank');
  }

  function fmtSlot(s) { return s.label ? (s.duration_label ? `${s.label} (${s.duration_label})` : s.label) : `${s.day} ${s.start_time}–${s.end_time}`; }
  $('#briefBtn').addEventListener('click', e => {
    const best = W.bestSlots.slice(0, 5), active = W.tasks.filter(t => t.status !== 'Done');
    const slots = best.length ? best.map((s, i) => `${i + 1}. ${fmtSlot(s)}`).join('\n') : '- Belum tersedia';
    const tasks = active.length ? active.map(t => W.isSolo
      ? `• ${t.title}${t.deadline ? ' (Tenggat: ' + t.deadline + ')' : ''}`
      : `• ${t.title} (PIC: ${t.assignee_name}${t.deadline ? ', Tenggat: ' + t.deadline : ''})`).join('\n') : '- Semua tugas sudah selesai';
    const text = `${W.isSolo ? '*Ringkasan Jadwal Pribadi' : '*Ringkasan Tim'} — ${W.name}*\n` +
      `Kode Undangan: ${W.code} | Anggota: ${W.members.join(', ')}\n\n` +
      `${W.isSolo ? '*Sela Waktu Luang:*' : '*Rekomendasi Waktu Rapat:*'}\n${slots}\n\n*Tugas Aktif:*\n${tasks}` +
      (W.isSolo ? '' : `\n\nRekomendasi PIC Berikutnya: ${W.recommendedPj}`);
    navigator.clipboard.writeText(text);
    const b = e.currentTarget, old = b.textContent; b.textContent = 'Tersalin ✓'; setTimeout(() => { b.textContent = old; }, 1800);
  });
  $('#inviteBtn').addEventListener('click', e => {
    navigator.clipboard.writeText(W.code);
    const b = e.currentTarget, old = b.textContent; b.textContent = 'Tersalin ✓'; setTimeout(() => { b.textContent = old; }, 1600);
  });

  /* ---------- render ---------- */
  function memberFilter() {
    $('#memberFilter').innerHTML = W.members.map(u =>
      `<label class="mem"><input type="checkbox" data-user="${esc(u)}" ${sel.has(u) ? 'checked' : ''}><i class="dot" style="background:${color(u)}"></i>${esc(u)}${u === W.me ? ' (saya)' : ''}</label>`).join('');
    $$('#memberFilter input').forEach(i => i.addEventListener('change', () => {
      i.checked ? sel.add(i.dataset.user) : sel.delete(i.dataset.user); pick = null; renderAll();
    }));
  }

  function teamAvail() {
    const users = W.members.filter(u => sel.has(u));
    const visibleScheds = W.schedules.filter(s => sel.has(s.username));
    const showOwner = users.length > 1;

    let startHr = 8, endHr = 17, pxPerHour = 54;
    if (visibleScheds.length) {
      const starts = visibleScheds.map(s => t2m(s.start_time)).filter(v => v >= 0);
      const ends = visibleScheds.map(s => t2m(s.end_time)).filter(v => v > 0);
      startHr = Math.max(0, Math.min(8, Math.floor(Math.min(...starts) / 60)));
      endHr = Math.min(24, Math.max(17, Math.ceil(Math.max(...ends) / 60)));
      if (endHr <= startHr) endHr = Math.min(24, startHr + 2);
    } else {
      startHr = 8; endHr = 16; pxPerHour = 36;
    }

    const rangeStart = startHr * 60;
    const rangeEnd = endHr * 60;
    const totalHours = endHr - startHr;
    const pxPerMin = pxPerHour / 60;
    const bodyHeight = totalHours * pxPerHour;
    const commonSlots = commonOn && users.length ? commonFree() : [];

    let axisHtml = '';
    for (let hr = startHr; hr <= endHr; hr++) {
      const y = (hr - startHr) * pxPerHour;
      axisHtml += `<span class="cal-tl-hr" style="top:${y}px">${String(hr).padStart(2, '0')}:00</span>`;
    }

    let h = `<div class="row sp"><h3>${W.isSolo ? 'Jadwal Saya' : 'Ketersediaan Tim'}</h3><div class="row">` +
      W.members.map(u => `<button type="button" class="chip ${sel.has(u) ? 'on' : ''}" data-chip="${esc(u)}"><i class="dot" style="background:${color(u)}"></i>${esc(u)}</button>`).join('') +
      `<button type="button" class="chip" data-select-all>Semua</button></div></div>`;

    if (!users.length) {
      h += `<div class="empty">Pilih minimal satu anggota.</div>`;
    } else {
      h += `<div class="cal-tl"><div class="cal-tl-head"><div class="cal-tl-corner"></div>` +
        W.days.map((d, i) => `<div class="cal-tl-day ${i === todayIdx ? 'today' : ''}"><span>${d.slice(0, 3)}</span></div>`).join('') +
        `</div><div class="cal-tl-body" style="height:${bodyHeight}px"><div class="cal-tl-axis">${axisHtml}</div>`;

      W.days.forEach(d => {
        const dayItems = visibleScheds.filter(s => s.day === d);
        const placed = layoutDayEvents(dayItems);

        const freeHtml = commonSlots.map((r, i) => {
          if (r.day !== d) return '';
          const fs = Math.max(rangeStart, r.s), fe = Math.min(rangeEnd, r.e);
          if (fe - fs < 15) return '';
          const top = (fs - rangeStart) * pxPerMin;
          const height = Math.max(18, (fe - fs) * pxPerMin - 2);
          return `<button type="button" class="cal-tl-free ${pick === i ? 'sel' : ''}" data-pick="${i}" style="top:${top + 1}px;height:${height}px" title="Waktu kosong ${m2t(r.s)}–${m2t(r.e)} (${dur(r.e - r.s)})"><span>${m2t(r.s)}–${m2t(r.e)}</span></button>`;
        }).join('');

        const evHtml = placed.map(ev => {
          const cs = Math.max(rangeStart, ev.s), ce = Math.min(rangeEnd, ev.e);
          if (ce <= cs) return '';
          const top = (cs - rangeStart) * pxPerMin;
          const height = Math.max(24, (ce - cs) * pxPerMin - 3);
          const leftPct = (ev.lane / ev.cols) * 100;
          const widthPct = 100 / ev.cols;
          const sizeCls = height < 36 ? ' compact' : (height < 56 ? ' mid' : '');
          const c = color(ev.item.username);
          const parts = splitActivity(ev.item.activity);
          const tip = `${ev.item.activity} (${ev.item.start_time}–${ev.item.end_time}) — ${ev.item.username}`;
          return `<div class="cal-tl-ev${sizeCls}" style="--c:${c};top:${top + 1}px;height:${height}px;left:calc(${leftPct}% + 3px);width:calc(${widthPct}% - 6px)" title="${esc(tip)}">` +
            `<b>${esc(parts.title)}</b>` +
            (parts.detail ? `<span class="ev-loc">${esc(parts.detail)}</span>` : '') +
            `<span class="ev-time">${ev.item.start_time}–${ev.item.end_time}${showOwner ? ' · ' + esc(ev.item.username) : ''}</span></div>`;
        }).join('');

        h += `<div class="cal-tl-col" style="--hr:${pxPerHour}px">${freeHtml}${evHtml}</div>`;
      });

      h += `</div></div>`;
    }

    $('#teamAvail').innerHTML = h;
    $$('#teamAvail [data-chip]').forEach(b => b.addEventListener('click', () => { const u = b.dataset.chip; sel.has(u) ? sel.delete(u) : sel.add(u); pick = null; renderAll(); }));
    $$('#teamAvail [data-select-all]').forEach(b => b.addEventListener('click', selectAll));
  }

  function commonList() {
    const c = commonFree();
    if (!commonOn) return `<p class="mu sm">Pilih anggota, lalu cari jam ketika semua kosong.</p><button type="button" class="btn w" data-find-common>Cari Waktu Kosong Bersama</button>`;
    if (sel.size < 1) return `<p class="mu sm">Pilih minimal satu anggota.</p>`;
    if (!c.length) return `<div class="panel"><p class="mu sm" style="margin:0">Tidak ada waktu kosong bersama untuk anggota terpilih.</p></div>`;
    return `<div class="slot-list">` + c.slice(0, 8).map((r, i) =>
      `<div class="slot-item pickrow"><button type="button" class="chip ${pick === i ? 'on' : ''}" data-pick="${i}">${r.day} ${m2t(r.s)}–${m2t(r.e)} <span class="dur">${dur(r.e - r.s)}</span></button><button type="button" class="btn o s" data-gcal="${i}" aria-label="Tambahkan ke Google Calendar" title="Tambahkan ke Google Calendar">＋</button></div>`).join('') + `</div>` +
      (c.length > 8 ? `<p class="mu xs">+${c.length - 8} slot lain di tab Jadwal Mingguan.</p>` : '');
  }
  function bindCommon(root) {
    $$('[data-find-common]', root).forEach(b => b.addEventListener('click', findCommon));
    $$('[data-pick]', root).forEach(b => b.addEventListener('click', () => { pick = +b.dataset.pick; renderAll(); }));
    $$('[data-gcal]', root).forEach(b => b.addEventListener('click', () => { const r = commonFree()[+b.dataset.gcal]; if (r) openGoogleCalendar(r.day, r.s, r.e); }));
  }
  function calendar() {
    const c = commonFree(), pk = pick !== null ? c[pick] : null, total = sel.size;
    let h = `<div class="grid"><div class="hd"></div>` + W.days.map((d, i) => `<div class="hd ${i === todayIdx ? 'today' : ''}"><b>${d.slice(0, 3)}</b></div>`).join('');
    W.hours.forEach(hr => {
      h += `<div class="tm">${String(hr).padStart(2, '0')}:00</div>`;
      W.days.forEach(d => {
        const s = hr * 60, e = s + 60;
        const busy = [...sel].filter(u => W.schedules.some(x => x.username === u && x.day === d && t2m(x.start_time) < e && t2m(x.end_time) > s));
        const partial = busy.length && freeWindows(d, sel, s, e, 1).length;
        const cls = !total ? '' : !busy.length ? (total > 1 ? 'all' : 'free') : busy.length === total ? 'busy' : 'part';
        const inPick = pk && pk.day === d && s >= pk.s && e <= pk.e;
        const mine = W.schedules.find(x => x.username === W.me && sel.has(W.me) && x.day === d && t2m(x.start_time) >= s && t2m(x.start_time) < e);
        h += `<div class="cell ${cls} ${inPick ? 'pick' : ''}" data-d="${d}" data-h="${hr}">` +
          (!busy.length && total > 1 ? '✓' : '') + busy.map(u => `<i class="dot" style="background:${color(u)}"></i>`).join('') +
          (partial ? `<span class="pdot">•</span>` : '') + (mine ? `<span class="ev">${esc(mine.activity)}</span>` : '') + `</div>`;
      });
    });
    $('#calGrid').innerHTML = h + `</div>`;
    $$('#calGrid .cell').forEach(c => c.addEventListener('click', () => slotPanel(c.dataset.d, +c.dataset.h)));
  }
  function slotPanel(day, hr) {
    const s = hr * 60, e = s + 60, users = W.members;
    const entries = W.schedules.filter(x => x.day === day && t2m(x.start_time) < e && t2m(x.end_time) > s);
    const busyNames = new Set(entries.map(x => x.username));
    const free = users.filter(u => !busyNames.has(u));
    const subRanges = freeWindows(day, new Set(W.members), s, e, 1);
    const sub = subRanges.map(([a, b]) => `${m2t(a)}–${m2t(b)}`);
    const label = `${day}, ${m2t(s)}–${m2t(e)}`;
    let h = `<div class="panel"><div class="row sp"><b>${label}</b><button type="button" class="btn o s" data-gcal-slot>Google Calendar</button></div>`;
    if (entries.length && sub.length) h += `<p class="sm" style="margin:8px 0 0">Menit luang untuk semua anggota: ${sub.join(', ')}</p>`;
    if (!W.isSolo) h += `<p class="sm" style="margin:8px 0 0">Kosong penuh (${free.length}): ${free.map(esc).join(', ') || '-'}</p>`;
    h += `<div class="slot-list">` + (entries.length ? entries.map(x => `<div class="slot-item"><div><b class="sm">${esc(x.username)} <span class="mu">(${x.start_time}–${x.end_time})</span></b><div class="mu xs">${esc(x.activity)}</div></div>` +
      (x.username === W.me ? `<form method="post" style="margin:0" data-confirm="Hapus jadwal ini?"><input type="hidden" name="form_type" value="delete_schedule"><input type="hidden" name="sched_id" value="${x.id}"><button class="btn o s">Hapus</button></form>` : '') + `</div>`).join('')
      : `<p class="mu sm" style="margin:0">${W.isSolo ? 'Tidak ada agenda pada jam ini.' : 'Semua anggota kosong pada jam ini.'}</p>`) + `</div>` +
      `<form method="post" class="row" style="margin-top:10px"><input type="hidden" name="form_type" value="add_schedule_manual"><input type="hidden" name="day" value="${day}"><input type="hidden" name="start_time" value="${m2t(s)}"><input type="hidden" name="end_time" value="${m2t(e)}">` +
      `<input type="text" name="activity" placeholder="Tandai saya sibuk: nama kegiatan" required style="flex:1;min-width:160px"><button class="btn s">Tandai Sibuk</button></form></div>`;
    $('#slotPanel').innerHTML = h;
    $('[data-gcal-slot]').addEventListener('click', () => {
      if (entries.length && subRanges.length) openGoogleCalendar(day, subRanges[0][0], subRanges[0][1]);
      else openGoogleCalendar(day, s, e);
    });
  }
  function renderAll() {
    memberFilter(); teamAvail(); calendar();
    $('#commonCard').innerHTML = commonList(); $('#commonSide').innerHTML = commonList();
    bindCommon($('#commonCard')); bindCommon($('#commonSide')); bindCommon($('#teamAvail'));
  }
  function selectAll() { sel = new Set(W.members); pick = null; renderAll(); }
  function findCommon() { commonOn = true; renderAll(); }
  $$('[data-find-common]').forEach(b => b.addEventListener('click', findCommon));
  $$('[data-select-all]').forEach(b => b.addEventListener('click', selectAll));
  renderAll();

  /* ---------- add-schedule tabs + image preview ---------- */
  $$('[data-add-tab]').forEach(b => b.addEventListener('click', () => {
    $$('[data-add-tab]').forEach(x => x.classList.toggle('on', x === b));
    $$('[data-add-pane]').forEach(p => { p.hidden = p.dataset.addPane !== b.dataset.addTab; });
  }));
  const img = $('#schedImg'), prev = $('#schedPreview'), clear = $('#clearImg');
  img.addEventListener('change', () => {
    if (img.files[0]) { prev.src = URL.createObjectURL(img.files[0]); prev.hidden = false; clear.hidden = false; }
  });
  clear.addEventListener('click', () => { img.value = ''; prev.hidden = true; clear.hidden = true; });

  /* ---------- kanban drag & drop (submits the real update_task form) ---------- */
  $$('[data-task]').forEach(c => {
    c.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', c.dataset.task); c.classList.add('dragging'); });
    c.addEventListener('dragend', () => c.classList.remove('dragging'));
  });
  $$('[data-status-col]').forEach(col => {
    col.addEventListener('dragover', e => { e.preventDefault(); col.classList.add('over'); });
    col.addEventListener('dragleave', () => col.classList.remove('over'));
    col.addEventListener('drop', e => {
      e.preventDefault(); col.classList.remove('over');
      const id = e.dataTransfer.getData('text/plain'); if (!id) return;
      const f = $('#moveForm'); f.elements.task_id.value = id; f.elements.status.value = col.dataset.statusCol; f.submit();
    });
  });
})();
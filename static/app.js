// Gather — Interactions, Live Wedding Features & Apple-Style Scroll Choreography

const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content || '';

let toastTimer = 0;
function showToast(message) {
  const el = document.querySelector('#toast');
  if (!el || !message) return;
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2800);
}

// Confirmation dialogs
document.querySelectorAll('form[data-confirm]').forEach(form => {
  form.addEventListener('submit', event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

// Print buttons
document.querySelectorAll('[data-print-page]').forEach(btn => {
  btn.addEventListener('click', () => window.print());
});

// Copy-to-clipboard buttons
document.addEventListener('click', async event => {
  const btn = event.target.closest('[data-copy-text]');
  if (!btn) return;
  const text = btn.dataset.copyText || '';
  const label = btn.dataset.copyLabel || '已複製';
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.className = 'motion-definitions';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    showToast(label);
  } catch {
    showToast('請手動複製連結');
  }
});

// Admin guest search & status filter pills
(() => {
  const search = document.querySelector('#guest-search');
  const filterBtns = [...document.querySelectorAll('[data-guest-filter]')];
  const rows = [...document.querySelectorAll('.guest-row[data-search]')];
  const empty = document.querySelector('#no-results');
  if (!rows.length && !search) return;
  let activeFilter = 'all';

  const apply = () => {
    const q = (search?.value || '').trim().toLocaleLowerCase();
    let count = 0;
    rows.forEach(row => {
      const matchesText = !q || row.dataset.search.toLocaleLowerCase().includes(q);
      const rsvp = row.dataset.rsvp || 'pending';
      const checked = row.dataset.checked === '1';
      let matchesFilter = true;
      if (activeFilter === 'attending' || activeFilter === 'pending' || activeFilter === 'declined') {
        matchesFilter = rsvp === activeFilter;
      } else if (activeFilter === 'checked_in') {
        matchesFilter = checked;
      } else if (activeFilter === 'unchecked') {
        matchesFilter = !checked;
      }
      row.hidden = !(matchesText && matchesFilter);
      if (!row.hidden) count++;
    });
    if (empty) empty.hidden = count > 0 || rows.length === 0;
  };

  search?.addEventListener('input', apply);
  filterBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      activeFilter = btn.dataset.guestFilter || 'all';
      filterBtns.forEach(b => b.classList.toggle('is-active', b === btn));
      apply();
    });
  });

  // One-click check-in toggle
  document.addEventListener('click', async event => {
    const btn = event.target.closest('[data-toggle-checkin]');
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    try {
      const res = await fetch(btn.dataset.toggleCheckin, {
        method: 'POST',
        headers: {
          'X-CSRF-Token': csrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
          'Accept': 'application/json',
        },
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showToast(data.error || '更新失敗，請重試');
        return;
      }
      const checked = Boolean(data.checked_in);
      btn.setAttribute('aria-pressed', String(checked));
      btn.textContent = checked ? '已簽到 ✓' : '簽到';
      btn.classList.toggle('button-jade', checked);
      btn.classList.toggle('secondary', !checked);
      const row = btn.closest('.guest-row');
      if (row) row.dataset.checked = checked ? '1' : '0';
      const counter = document.querySelector('#overview-checkin-count');
      if (counter && counter.firstChild) {
        const current = parseInt(counter.firstChild.textContent || '0', 10) || 0;
        counter.firstChild.textContent = String(Math.max(0, current + (checked ? 1 : -1)));
      }
      showToast(checked ? '已簽到' : '已取消簽到');
      apply();
    } catch {
      showToast('連線失敗，請稍後再試');
    } finally {
      btn.disabled = false;
    }
  });
})();

// Live wedding countdown
(() => {
  const el = document.querySelector('[data-countdown]');
  if (!el) return;
  const target = new Date(el.dataset.countdown).getTime();
  if (Number.isNaN(target)) return;
  const days = el.querySelector('[data-unit="days"]');
  const hours = el.querySelector('[data-unit="hours"]');
  const minutes = el.querySelector('[data-unit="minutes"]');
  const seconds = el.querySelector('[data-unit="seconds"]');
  const pad = n => String(Math.max(0, n)).padStart(2, '0');

  const render = () => {
    const diff = target - Date.now();
    if (diff <= 0) {
      const msg = diff > -24 * 3600 * 1000 ? '今日結婚啦！恭喜！' : '新婚快樂';
      el.replaceChildren();
      const box = document.createElement('div');
      box.className = 'countdown-status';
      box.textContent = msg;
      el.appendChild(box);
      return false;
    }
    const d = Math.floor(diff / 86400000);
    const h = Math.floor((diff % 86400000) / 3600000);
    const m = Math.floor((diff % 3600000) / 60000);
    const s = Math.floor((diff % 60000) / 1000);
    if (days) days.textContent = String(d);
    if (hours) hours.textContent = pad(h);
    if (minutes) minutes.textContent = pad(m);
    if (seconds) seconds.textContent = pad(s);
    return true;
  };
  if (render()) {
    const timer = setInterval(() => { if (!render()) clearInterval(timer); }, 1000);
  }
})();

// Guest RSVP interactive form
(() => {
  const form = document.querySelector('[data-ajax-rsvp]');
  if (!form) return;
  const details = form.querySelector('[data-rsvp-details]');
  const radios = [...form.querySelectorAll('input[name="rsvp_status"]')];
  const dietaryInput = form.querySelector('#rsvp-dietary');
  const feedback = form.querySelector('[data-feedback]');

  const syncDetails = () => {
    const selected = radios.find(r => r.checked)?.value || 'attending';
    if (details) details.hidden = selected === 'declined';
  };
  radios.forEach(r => r.addEventListener('change', syncDetails));
  syncDetails();

  form.querySelectorAll('[data-dietary-chip]').forEach(chip => {
    chip.addEventListener('click', () => {
      if (!dietaryInput) return;
      const val = chip.dataset.dietaryChip || '';
      if (!val) {
        dietaryInput.value = '';
        return;
      }
      const parts = dietaryInput.value.split(/[、,，]+/).map(s => s.trim()).filter(Boolean);
      const idx = parts.indexOf(val);
      if (idx >= 0) parts.splice(idx, 1);
      else parts.push(val);
      dietaryInput.value = parts.join('、');
    });
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const submitBtn = form.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    try {
      const res = await fetch(form.action, {
        method: 'POST',
        body: new FormData(form),
        headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' },
      });
      const data = await res.json();
      if (feedback) {
        feedback.hidden = false;
        feedback.classList.toggle('is-error', !res.ok || !data.ok);
        feedback.textContent = data.ok ? data.message : (data.error || '送出失敗');
      }
      if (res.ok && data.ok) {
        const passLabel = document.querySelector('#pass-rsvp-label');
        if (passLabel) {
          passLabel.className = `status-text status-${data.rsvp_status}`;
          passLabel.textContent = data.rsvp_status === 'attending' && data.party_size > 1
            ? `${data.rsvp_label}（${data.party_size} 位）`
            : data.rsvp_label;
        }
        showToast('已儲存回覆');
      }
    } catch {
      form.submit();
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
})();

// Guest Blessing Wall form
(() => {
  const form = document.querySelector('[data-ajax-wish]');
  if (!form) return;
  const feedback = form.querySelector('[data-feedback]');
  const grid = document.querySelector('#wish-grid');
  const empty = document.querySelector('#wish-empty');

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const submitBtn = form.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    try {
      const res = await fetch(form.action, {
        method: 'POST',
        body: new FormData(form),
        headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' },
      });
      const data = await res.json();
      if (feedback) {
        feedback.hidden = false;
        feedback.classList.toggle('is-error', !res.ok || !data.ok);
        feedback.textContent = data.ok ? data.message : (data.error || '送出失敗');
      }
      if (res.ok && data.ok) {
        const msgBox = form.querySelector('textarea[name="message"]');
        if (msgBox) msgBox.value = '';
        if (data.approved && data.wish && grid) {
          if (empty) empty.remove();
          const card = document.createElement('article');
          card.className = 'wish-card';
          const stamp = document.createElement('span');
          stamp.className = 'wish-stamp';
          stamp.textContent = data.wish.stamp;
          const p = document.createElement('p');
          p.className = 'wish-message';
          p.textContent = data.wish.message;
          const meta = document.createElement('div');
          meta.className = 'wish-meta';
          const strong = document.createElement('strong');
          strong.textContent = data.wish.author_name;
          const time = document.createElement('time');
          time.textContent = (data.wish.created_at || '').slice(0, 10);
          meta.append(strong, time);
          card.append(stamp, p, meta);
          grid.prepend(card);
        }
        showToast(data.approved ? '已送出祝福' : '已送出，待新人確認');
      }
    } catch {
      form.submit();
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
})();

// Guest Lottery live page
(() => {
  const root = document.querySelector('[data-lottery-guest]');
  if (!root) return;
  const statusUrl = root.dataset.statusUrl;
  const statusText = root.querySelector('#lottery-status-text');
  const statusDot = root.querySelector('.status-dot');
  const ticket = root.querySelector('#lottery-ticket');
  const luckyNumber = root.querySelector('#lottery-number');
  const enterForm = root.querySelector('[data-ajax-lottery-enter]');
  const closedNote = root.querySelector('#lottery-closed-note');
  const winBanner = root.querySelector('#lottery-win-banner');
  const winList = root.querySelector('#lottery-win-list');
  const winnersList = root.querySelector('#lottery-winners-list');
  let knownWins = winList ? winList.children.length : 0;

  const renderState = data => {
    if (statusDot) statusDot.className = `status-dot status-dot-${data.status}`;
    if (statusText) {
      statusText.replaceChildren(
        document.createTextNode(`${data.status_label} · 已有 `),
        Object.assign(document.createElement('strong'), { textContent: String(data.entry_count) }),
        document.createTextNode(' 人登記'),
      );
    }
    if (ticket) ticket.hidden = !data.entered;
    if (luckyNumber && data.lucky_number) luckyNumber.textContent = String(data.lucky_number);
    if (enterForm) enterForm.hidden = data.entered || data.status !== 'open';
    if (closedNote) {
      closedNote.hidden = data.entered || data.status === 'open';
      closedNote.textContent = data.status === 'waiting'
        ? '抽獎未開放登記，此頁會自動更新，請留意司儀公佈。'
        : '登記已截止，請留意大螢幕開獎。';
    }
    if (winBanner && winList) {
      const wins = data.my_wins || [];
      winBanner.hidden = wins.length === 0;
      winList.replaceChildren(...wins.map(w => {
        const p = document.createElement('p');
        p.className = 'win-item';
        p.textContent = `恭喜中獎！你獲得 ${w.prize_title}`;
        return p;
      }));
      if (wins.length > knownWins) showToast('恭喜你中獎了！🎉');
      knownWins = wins.length;
    }
    if (winnersList) {
      const winners = data.winners || [];
      if (!winners.length) {
        const p = document.createElement('p');
        p.className = 'muted-light';
        p.textContent = '未開獎，祝你好運！';
        winnersList.replaceChildren(p);
      } else {
        winnersList.replaceChildren(...winners.map(w => {
          const row = document.createElement('article');
          row.className = 'winner-row' + (w.is_me ? ' is-me' : '');
          const prize = document.createElement('span');
          prize.className = 'winner-prize';
          prize.textContent = w.prize_title;
          const name = document.createElement('strong');
          name.textContent = w.lucky_number ? `${w.guest_name} #${w.lucky_number}` : w.guest_name;
          const table = document.createElement('span');
          table.className = 'winner-table';
          table.textContent = w.table_name || '';
          row.append(prize, name, table);
          return row;
        }));
      }
    }
  };

  enterForm?.addEventListener('submit', async event => {
    event.preventDefault();
    const btn = enterForm.querySelector('button[type="submit"]');
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(enterForm.action, {
        method: 'POST',
        body: new FormData(enterForm),
        headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' },
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        renderState(data);
        showToast(data.message || '登記成功！');
      } else {
        showToast(data.error || '暫時未能登記');
      }
    } catch {
      enterForm.submit();
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  const poll = async () => {
    if (document.hidden || !statusUrl) return;
    try {
      const res = await fetch(statusUrl, { headers: { 'Accept': 'application/json' } });
      if (res.ok) renderState(await res.json());
    } catch { /* ignore transient network blips */ }
  };
  setInterval(poll, 3500);
})();

// Admin Big-Screen Lottery
(() => {
  const root = document.querySelector('[data-lottery-screen]');
  if (!root) return;
  const stateUrl = root.dataset.stateUrl;
  const drawUrl = root.dataset.drawUrl;
  const prizeSelect = root.querySelector('#screen-prize');
  const poolSelect = root.querySelector('#screen-pool');
  const eligibleCount = root.querySelector('#screen-eligible-count');
  const prizeTitle = root.querySelector('#screen-prize-title');
  const reelBox = root.querySelector('#reel-box');
  const reelNumber = root.querySelector('#reel-number');
  const reelName = root.querySelector('#reel-name');
  const reelTable = root.querySelector('#reel-table');
  const drawBtn = root.querySelector('#screen-draw-btn');
  const errorEl = root.querySelector('#screen-error');
  const winnersGrid = root.querySelector('#screen-winners-grid');
  const confettiLayer = document.querySelector('#confetti-layer');
  let candidates = [];
  let spinning = false;

  const burstConfetti = () => {
    if (!confettiLayer || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const classes = ['confetti-piece', 'confetti-piece c-red', 'confetti-piece c-gold'];
    const particles = [];
    for (let i = 0; i < 64; i++) {
      const el = document.createElement('span');
      el.className = classes[i % classes.length];
      confettiLayer.appendChild(el);
      particles.push({
        el,
        x: window.innerWidth * 0.5,
        y: window.innerHeight * 0.42,
        vx: (Math.random() - 0.5) * 900,
        vy: -Math.random() * 680 - 180,
        rot: Math.random() * 360,
        vr: (Math.random() - 0.5) * 520,
        life: 0,
      });
    }
    let last = performance.now();
    const step = now => {
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      let alive = false;
      particles.forEach(p => {
        p.life += dt;
        if (p.life > 2.8) { p.el.remove(); return; }
        alive = true;
        p.vy += 980 * dt;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.rot += p.vr * dt;
        p.el.style.opacity = String(Math.max(0, 1 - p.life / 2.8));
        p.el.style.transform = `translate3d(${p.x}px,${p.y}px,0) rotate(${p.rot}deg)`;
      });
      if (alive) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  const refreshState = async () => {
    if (spinning || document.hidden) return;
    const params = new URLSearchParams({
      pool: poolSelect?.value || 'entries',
      prize_id: prizeSelect?.value || '',
    });
    try {
      const res = await fetch(`${stateUrl}?${params}`, { headers: { 'Accept': 'application/json' } });
      if (!res.ok) return;
      const data = await res.json();
      candidates = data.candidates || [];
      if (eligibleCount) eligibleCount.textContent = String(candidates.length);
      if (prizeSelect) {
        const current = prizeSelect.value;
        const prizeList = data.prizes || [];
        if (!prizeList.length) {
          const emptyOpt = document.createElement('option');
          emptyOpt.value = '';
          emptyOpt.textContent = '請先於後台新增獎品';
          prizeSelect.replaceChildren(emptyOpt);
        } else {
          prizeSelect.replaceChildren(...prizeList.map(p => {
            const opt = document.createElement('option');
            opt.value = String(p.id);
            const rem = Math.max(0, p.quantity - p.won_count);
            opt.textContent = `${p.title}（餘 ${rem}/${p.quantity}）`;
            opt.disabled = rem === 0;
            if (String(p.id) === current && rem > 0) opt.selected = true;
            return opt;
          }));
        }
        if (!prizeSelect.value && prizeSelect.options.length) {
          const firstAvail = [...prizeSelect.options].find(o => !o.disabled);
          if (firstAvail) firstAvail.selected = true;
        }
        const chosenPrize = (data.prizes || []).find(p => String(p.id) === prizeSelect.value);
        if (prizeTitle) prizeTitle.textContent = chosenPrize ? chosenPrize.title : '全部獎品已抽出';
        if (drawBtn) drawBtn.disabled = !chosenPrize || (chosenPrize.quantity - chosenPrize.won_count) <= 0 || candidates.length === 0;
      }
      if (winnersGrid) {
        winnersGrid.replaceChildren(...(data.winners || []).map(w => {
          const card = document.createElement('article');
          card.className = 'screen-winner-card';
          const sp = document.createElement('span');
          sp.textContent = w.prize_title;
          const st = document.createElement('strong');
          st.textContent = w.guest_name;
          const sm = document.createElement('small');
          sm.textContent = `${w.lucky_number ? '#' + w.lucky_number + ' · ' : ''}${w.table_name || '現場賓客'}`;
          card.append(sp, st, sm);
          return card;
        }));
      }
    } catch { /* ignore */ }
  };

  prizeSelect?.addEventListener('change', refreshState);
  poolSelect?.addEventListener('change', refreshState);
  refreshState();
  setInterval(refreshState, 4000);

  drawBtn?.addEventListener('click', async () => {
    if (spinning || !prizeSelect?.value) return;
    spinning = true;
    drawBtn.disabled = true;
    if (errorEl) errorEl.hidden = true;
    reelBox?.classList.remove('is-winner');

    const spinStart = performance.now();
    const minSpinMs = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 200 : 2400;
    let resolvedWinner = null;
    let resolvedError = null;
    let tickIdx = 0;

    const drawPromise = fetch(drawUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrfToken(),
        'Accept': 'application/json',
      },
      body: JSON.stringify({ prize_id: prizeSelect.value, pool: poolSelect?.value || 'entries' }),
    }).then(async r => {
      const d = await r.json();
      if (!r.ok || !d.ok) resolvedError = d.error || '抽獎失敗';
      else resolvedWinner = d.winner;
    }).catch(() => { resolvedError = '連線失敗，請重試'; });

    const animateReel = now => {
      const elapsed = now - spinStart;
      if (candidates.length) {
        const speed = elapsed < minSpinMs * 0.7 ? 55 : 130;
        if (Math.floor(elapsed / speed) !== tickIdx) {
          tickIdx = Math.floor(elapsed / speed);
          const sample = candidates[tickIdx % candidates.length];
          if (reelNumber) reelNumber.textContent = sample.lucky_number ? `#${sample.lucky_number}` : '囍';
          if (reelName) reelName.textContent = sample.name;
          if (reelTable) reelTable.textContent = sample.table_name || '現場賓客';
        }
      }
      if (elapsed < minSpinMs || (!resolvedWinner && !resolvedError)) {
        requestAnimationFrame(animateReel);
        return;
      }
      spinning = false;
      if (resolvedError) {
        if (errorEl) { errorEl.textContent = resolvedError; errorEl.hidden = false; }
        refreshState();
        return;
      }
      if (reelNumber) reelNumber.textContent = resolvedWinner.lucky_number ? `#${resolvedWinner.lucky_number}` : '囍';
      if (reelName) reelName.textContent = resolvedWinner.guest_name;
      if (reelTable) reelTable.textContent = `${resolvedWinner.prize_title} · ${resolvedWinner.table_name || '現場賓客'}`;
      reelBox?.classList.add('is-winner');
      burstConfetti();
      refreshState();
    };
    requestAnimationFrame(animateReel);
    await drawPromise;
  });
})();

// Admin Big-Screen Wishes Wall
(() => {
  const root = document.querySelector('[data-wishes-screen]');
  if (!root) return;
  const feedUrl = root.dataset.feedUrl;
  const grid = root.querySelector('#wishes-wall-grid');
  const totalEl = root.querySelector('#wishes-total');
  const seen = new Set([...root.querySelectorAll('[data-wish-id]')].map(el => el.dataset.wishId));

  const poll = async () => {
    if (document.hidden || !feedUrl) return;
    try {
      const res = await fetch(feedUrl, { headers: { 'Accept': 'application/json' } });
      if (!res.ok) return;
      const data = await res.json();
      if (totalEl) totalEl.textContent = String(data.total || 0);
      const list = (data.wishes || []).slice().reverse();
      list.forEach(w => {
        const id = String(w.id);
        if (seen.has(id) || !grid) return;
        seen.add(id);
        const empty = grid.querySelector('#wall-empty');
        if (empty) empty.remove();
        const card = document.createElement('article');
        card.className = 'wall-card';
        card.dataset.wishId = id;
        ['lc-tl', 'lc-tr', 'lc-bl', 'lc-br'].forEach(cls => {
          const c = document.createElement('span');
          c.className = `lattice-corner ${cls}`;
          c.setAttribute('aria-hidden', 'true');
          card.appendChild(c);
        });
        const stamp = document.createElement('span');
        stamp.className = 'wish-stamp';
        stamp.textContent = w.stamp;
        const p = document.createElement('p');
        p.textContent = w.message;
        const strong = document.createElement('strong');
        strong.textContent = `— ${w.author_name}`;
        card.append(stamp, p, strong);
        grid.prepend(card);
      });
    } catch { /* ignore */ }
  };
  setInterval(poll, 5000);
})();

// Apple-style scroll choreography (one passive listener, one rAF loop; native touch scroll untouched)
(() => {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const progressBar = document.querySelector('.scroll-progress');
  const scenes = [...document.querySelectorAll('.art-scene')].map(scene => ({
    scene,
    art: scene.querySelector('.invitation-art'),
    button: scene.querySelector('.art-hint'),
    manual: false,
    progress: 0,
  })).filter(s => s.art && s.button);
  const vowStage = document.querySelector('.vow-stage');
  const vowLines = vowStage ? [...vowStage.querySelectorAll('.vow-line')] : [];
  const timeline = document.querySelector('[data-timeline]');
  const timelineItems = timeline ? [...timeline.querySelectorAll('li')] : [];
  const venueIllustration = document.querySelector('.venue-illustration');
  const parallaxCards = [...document.querySelectorAll('[data-parallax]')];
  const chapters = [...document.querySelectorAll('.chapter-transition')];
  const phaseSections = ['.hero', '#details', '#schedule', '#photos', '.guest-footer']
    .map(selector => document.querySelector(`.guest-page ${selector}`));
  const floatingObjects = [...document.querySelectorAll('.edge-object')];

  let frame = 0;
  let lastTime = 0;
  let visualScroll = window.scrollY;
  const objectSizes = new Map();
  const measureObjects = () => floatingObjects.forEach(object => {
    objectSizes.set(object, { width: object.clientWidth, height: object.clientHeight });
  });
  measureObjects();

  const clamp = v => Math.max(0, Math.min(1, v));
  const smooth = v => { const t = clamp(v); return t * t * (3 - 2 * t); };
  const bezier = (a, b, c, d, t) => (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * d;

  const update = timestamp => {
    frame = 0;
    const dt = lastTime ? Math.min(timestamp - lastTime, 64) : 16.67;
    lastTime = timestamp;
    visualScroll += (window.scrollY - visualScroll) * (1 - Math.exp(-dt / 105));
    if (reduceMotion.matches || Math.abs(window.scrollY - visualScroll) < 0.1) visualScroll = window.scrollY;

    const viewport = window.innerHeight;
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - viewport);
    if (progressBar) {
      progressBar.style.setProperty('--scroll-progress', String(clamp(visualScroll / maxScroll)));
    }

    let lettersMoving = false;
    scenes.forEach(item => {
      const rect = item.art.getBoundingClientRect();
      const personal = item.art.classList.contains('personal-invitation');
      const start = Math.max(0, rect.top + window.scrollY - viewport * (personal ? 0.85 : 0.62));
      const target = reduceMotion.matches || item.manual ? 1 : clamp(
        (window.scrollY - start) / Math.min(personal ? 240 : rect.height * 0.85, viewport * (personal ? 0.3 : 0.5))
      );
      let progress = personal && !reduceMotion.matches
        ? item.progress + (target - item.progress) * (1 - Math.exp(-dt / 130))
        : target;
      if (Math.abs(target - progress) < 0.001) progress = target;
      if (personal && progress !== target) lettersMoving = true;
      item.progress = progress;
      if (personal && progress >= 0.999) item.manual = true;
      const eased = smooth((progress - 0.38) / 0.62);
      item.art.classList.add('motion-ready');
      if (personal) {
        const letter = item.art.querySelector('.invitation-letter');
        const envelopeHeight = window.innerWidth <= 760 ? 210 : 270;
        const paperHeight = letter ? letter.offsetHeight : 390;
        item.art.style.setProperty('--letter-space', `${envelopeHeight + eased * (paperHeight + 52 - envelopeHeight)}px`);
        item.art.style.setProperty('--envelope-opacity', String(1 - smooth((eased - 0.35) / 0.65)));
        item.art.style.setProperty('--letter-rise', `${(1 - eased) * envelopeHeight * 0.72}px`);
      } else {
        item.art.style.setProperty('--letter-rise', `${-eased * rect.height * 0.48}px`);
      }
      item.art.style.setProperty('--flap-angle', `${-Math.min(1, progress * 2) * 175}deg`);
      item.art.style.setProperty('--letter-opacity', String(smooth((progress - 0.12) / 0.2)));
      item.art.style.setProperty('--seal-opacity', String(Math.max(0, 1 - progress * 4)));
      item.button.setAttribute('aria-expanded', String(progress > 0.7));
      if (item.button.firstChild) {
        item.button.firstChild.textContent = progress > 0.7 ? '已打開' : '打開請帖';
      }
    });

    if (reduceMotion.matches) return;

    // Batch geometry reads
    const vowRect = vowStage?.getBoundingClientRect();
    const timelineRect = timeline?.getBoundingClientRect();
    const venueRect = venueIllustration?.getBoundingClientRect();
    const parallaxRects = parallaxCards.map(c => c.getBoundingClientRect());
    const phaseRects = phaseSections.map(s => s?.getBoundingClientRect());
    const chapterRects = chapters.map(c => c.getBoundingClientRect());

    // Apple-style line-by-line illuminated vow stage
    if (vowStage && vowRect && vowLines.length) {
      const travel = Math.max(1, vowRect.height - viewport);
      const top = vowRect.top + window.scrollY - visualScroll;
      const p = clamp(-top / travel);
      vowStage.style.setProperty('--vow-mark-scale', String(0.9 + p * 0.22));
      const count = vowLines.length;
      vowLines.forEach((line, i) => {
        const start = i / (count + 0.35);
        const span = 1 / (count + 0.35);
        const lp = smooth((p - start) / span);
        line.style.setProperty('--line-opacity', String(0.18 + lp * 0.82));
        line.style.setProperty('--line-y', `${(1 - lp) * 20}px`);
        line.style.setProperty('--line-scale', String(0.96 + lp * 0.04));
      });
    }

    // Timeline scroll-filling golden rail
    if (timeline && timelineRect) {
      const top = timelineRect.top + window.scrollY - visualScroll;
      const p = clamp((viewport * 0.68 - top) / Math.max(1, timelineRect.height * 0.88));
      timeline.style.setProperty('--timeline-progress', String(p));
      const count = Math.max(1, timelineItems.length);
      timelineItems.forEach((li, i) => {
        const threshold = count === 1 ? 0.1 : i / (count - 1) * 0.92;
        li.classList.toggle('is-lit', p >= threshold);
      });
    }

    // Subtle arch zoom on venue card
    if (venueIllustration && venueRect) {
      const center = (venueRect.top + venueRect.height * 0.5) / viewport;
      const focus = 1 - clamp(Math.abs(center - 0.55) / 0.85);
      venueIllustration.style.setProperty('--arch-scale', String(0.93 + focus * 0.08));
    }

    // Subtle staggered parallax on story cards (desktop/tablet)
    const mobile = window.innerWidth <= 760;
    parallaxCards.forEach((card, i) => {
      if (mobile) { card.style.setProperty('--parallax-y', '0px'); return; }
      const rect = parallaxRects[i];
      const norm = (rect.top + rect.height * 0.5 - viewport * 0.5) / viewport;
      const dir = Number(card.dataset.parallax) || 1;
      card.style.setProperty('--parallax-y', `${Math.max(-22, Math.min(22, norm * dir * 24))}px`);
    });

    // Floating edge motifs
    floatingObjects.forEach(object => {
      const rect = phaseRects[Number(object.dataset.phase)];
      if (!rect) { object.style.opacity = '0'; return; }
      const order = Number(object.dataset.order);
      const top = rect.top + window.scrollY - visualScroll;
      const progress = (viewport - top) / (viewport + rect.height);
      const t = smooth((progress - 0.015 * order) / 0.96);
      const { width, height } = objectSizes.get(object) || { width: 80, height: 100 };
      const w = window.innerWidth, h = viewport;
      const margin = Math.max(width, height);
      const reach = mobile ? 0.16 : 0.12;
      const paths = {
        left: [[-margin, h * 0.6], [w * reach, h * 0.5], [w * reach, h * 0.28], [-margin, h * 0.16]],
        right: [[w + margin, h * 0.74], [w * (1 - reach), h * 0.64], [w * (1 - reach), h * 0.4], [w + margin, h * 0.28]],
        bottom: [[w * 0.14, h + margin], [w * 0.18, h * 0.74], [w * 0.36, h * 0.74], [w * 0.48, h + margin]],
      };
      const points = paths[object.dataset.edge] || paths.left;
      const x = bezier(...points.map(pt => pt[0]), t) - width / 2;
      const y = bezier(...points.map(pt => pt[1]), t) - height / 2;
      const angle = Math.sin(t * Math.PI * 2 + order * 0.6) * 8;
      const opacity = smooth(t / 0.18) * smooth((1 - t) / 0.18);
      object.style.opacity = String(opacity * 0.32);
      object.style.transform = `translate3d(${x}px,${y}px,0) rotate(${angle}deg)`;
    });

    // Chapter transitions
    chapters.forEach((chapter, i) => {
      const rect = chapterRects[i];
      if (rect.bottom < 0 || rect.top > viewport) return;
      const top = rect.top + window.scrollY - visualScroll;
      const p = clamp((viewport - top) / (viewport * 0.72 + rect.height));
      chapter.style.setProperty('--chapter-dash', String(1 - p));
      chapter.style.setProperty('--chapter-turn', `${-60 + p * 105}deg`);
      chapter.style.setProperty('--chapter-scale', String(0.35 + p * 0.65));
      chapter.style.setProperty('--chapter-opacity', String(clamp(p * 2)));
      chapter.style.setProperty('--chapter-wash', String(p * 0.55));
      chapter.style.setProperty('--chapter-wave-y', `${(1 - p) * 60}px`);
      chapter.style.setProperty('--chapter-label-y', `${(1 - p) * 18}px`);
    });

    if (visualScroll !== window.scrollY || lettersMoving) frame = requestAnimationFrame(update);
    else lastTime = 0;
  };

  const requestUpdate = () => { if (!frame) frame = requestAnimationFrame(update); };
  scenes.forEach(item => item.button.addEventListener('click', () => {
    item.art.classList.add('manually-opened');
    item.manual = true;
    requestUpdate();
  }));

  if (scenes.length || vowStage || timeline || progressBar) {
    window.addEventListener('scroll', requestUpdate, { passive: true });
    window.addEventListener('resize', () => { measureObjects(); requestUpdate(); }, { passive: true });
    if ('ResizeObserver' in window) {
      const ro = new ResizeObserver(requestUpdate);
      document.querySelectorAll('.invitation-letter').forEach(l => ro.observe(l));
    }
    reduceMotion.addEventListener('change', requestUpdate);
    requestUpdate();
  }

  // IntersectionObserver section reveals & active sticky nav
  if (!('IntersectionObserver' in window)) return;
  const revealEls = document.querySelectorAll(
    '.guest-page .guest-pass, .guest-page .venue-copy, .guest-page .venue-illustration, ' +
    '.guest-page .schedule-intro, .guest-page .timeline li, .guest-page .story-card, ' +
    '.guest-page .photo-header, .guest-page .photo-card, .guest-page .section-motif, ' +
    '.guest-page .guest-note, .guest-page .rsvp-card, .guest-page .wish-form, ' +
    '.guest-page .wish-card, .guest-page .cover-guide-card'
  );
  const observer = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add('is-visible');
      observer.unobserve(entry.target);
    });
  }, { threshold: 0.1, rootMargin: '0px 0px -20px 0px' });

  revealEls.forEach(el => {
    if (reduceMotion.matches) return;
    el.classList.add('reveal-ready');
    if (el.matches('.photo-card, .timeline li, .story-card, .wish-card')) {
      const idx = [...el.parentElement.children].indexOf(el);
      el.style.setProperty('--reveal-delay', `${Math.min(idx % 3, 2) * 80}ms`);
    }
    observer.observe(el);
  });

  reduceMotion.addEventListener('change', () => {
    if (reduceMotion.matches) {
      revealEls.forEach(el => el.classList.add('is-visible'));
      observer.disconnect();
    }
  });

  const nav = document.querySelector('.guest-nav');
  const navLinks = [...document.querySelectorAll('.guest-nav a')];
  if (navLinks.length) {
    const sectionObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        navLinks.forEach(link => {
          if (link.hash === `#${entry.target.id}`) {
            link.setAttribute('aria-current', 'location');
            if (nav && nav.scrollWidth > nav.clientWidth) {
              const targetLeft = link.offsetLeft - (nav.clientWidth - link.clientWidth) / 2;
              nav.scrollTo({ left: Math.max(0, targetLeft), behavior: 'smooth' });
            }
          } else {
            link.removeAttribute('aria-current');
          }
        });
      });
    }, { rootMargin: '-18% 0px -58% 0px', threshold: 0 });
    document.querySelectorAll('.guest-main section[id]').forEach(sec => sectionObserver.observe(sec));
  }
})();

// Scroll-triggered falling peony petals & gold leaf (reusable 32-SVG pool)
(() => {
  const pool = [...document.querySelectorAll('.falling-petal')];
  if (!pool.length) return;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const active = [];
  let frame = 0, previousTime = 0, lastScroll = window.scrollY;
  let distance = 0, credits = 0, lastActivity = -Infinity, nextRelease = 0;
  let viewportWidth = window.innerWidth;
  const random = (min, max) => min + Math.random() * (max - min);

  const clear = () => {
    cancelAnimationFrame(frame);
    frame = 0; previousTime = 0; distance = 0; credits = 0; nextRelease = 0;
    lastScroll = window.scrollY;
    active.splice(0).forEach(p => { p.element.style.opacity = '0'; });
  };

  const release = () => {
    const mobile = window.innerWidth <= 760;
    const lanes = mobile ? 5 : 9;
    const laneWidth = window.innerWidth / lanes;
    const cap = mobile ? 10 : 18;
    const available = Array.from({ length: lanes }, (_, lane) => lane)
      .filter(lane => !active.some(p => p.lane === lane && p.y < 160));
    const count = Math.min(available.length, 1, cap - active.length);
    for (let i = 0; i < count; i++) {
      const lane = available.splice(Math.floor(random(0, available.length)), 1)[0];
      const unused = pool.filter(el => !active.some(p => p.element === el));
      if (!unused.length) break;
      const element = unused[Math.floor(random(0, unused.length))];
      const size = element.clientWidth || 30;
      const anchor = (lane + 0.5) * laneWidth + random(-0.16, 0.16) * laneWidth;
      active.push({
        element, lane, size, anchor, x: anchor, y: -size - random(4, 60),
        vx: random(-8, 8), vy: random(28, 44), age: 0, angle: 0,
        gravity: random(95, 120), drag: random(1.08, 1.32),
        wind: Math.min(46, laneWidth * 0.6), frequency: random(1.3, 2.2), phase: random(0, Math.PI * 2),
      });
    }
  };

  const tick = now => {
    frame = 0;
    if (document.hidden || reduced.matches) { clear(); return; }
    const dt = previousTime ? Math.min((now - previousTime) / 1000, 0.04) : 1 / 60;
    previousTime = now;
    const scrolling = now - lastActivity < 180;
    if (!scrolling) credits = 0;
    if (scrolling && credits > 0 && now >= nextRelease) {
      release();
      credits--;
      nextRelease = now + random(260, 700);
    }
    for (let i = active.length - 1; i >= 0; i--) {
      const p = active[i];
      p.age += dt;
      const wind = Math.sin(p.age * p.frequency + p.phase) * p.wind;
      p.vx += (wind - p.vx * 2.4 - (p.x - p.anchor) * 1.8) * dt;
      p.vy += (p.gravity - p.drag * p.vy) * dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.angle += ((p.vx * 1.1 + Math.sin(p.age * 2 + p.phase) * 12) - p.angle) * dt * 2;
      if (p.y > window.innerHeight + p.size) {
        p.element.style.opacity = '0';
        active.splice(i, 1);
        continue;
      }
      p.element.style.opacity = String(Math.min(1, p.age * 2) * 0.82);
      p.element.style.transform = `translate3d(${p.x - p.size / 2}px,${p.y}px,0) rotate(${p.angle}deg) scaleX(${0.86 + Math.sin(p.age * 1.7 + p.phase) * 0.14})`;
    }
    if (active.length || (scrolling && credits > 0)) frame = requestAnimationFrame(tick);
    else previousTime = 0;
  };

  window.addEventListener('scroll', () => {
    const current = window.scrollY;
    const delta = Math.abs(current - lastScroll);
    lastScroll = current;
    if (document.hidden || reduced.matches || delta < 0.5) return;
    const now = performance.now();
    if (now - lastActivity > 180) {
      credits = 0;
      distance = 0;
      nextRelease = Math.max(nextRelease, now + random(60, 140));
    }
    lastActivity = now;
    distance += delta;
    if (distance >= 28) {
      credits = Math.min(3, credits + Math.floor(distance / 28));
      distance %= 28;
    }
    if (!frame && (credits || active.length)) frame = requestAnimationFrame(tick);
  }, { passive: true });

  window.addEventListener('resize', () => {
    const width = window.innerWidth;
    if (width === viewportWidth) return;
    const ratio = width / viewportWidth;
    active.forEach(p => { p.anchor *= ratio; p.x *= ratio; });
    viewportWidth = width;
  }, { passive: true });

  document.addEventListener('visibilitychange', () => { if (document.hidden) clear(); });
  reduced.addEventListener('change', clear);
})();

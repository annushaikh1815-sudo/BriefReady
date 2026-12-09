/* BriefReady front end. All user text is inserted with textContent / DOM nodes (never innerHTML),
   so pasted text can never inject markup. */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var SAMPLES = { samples: [], demo: [] };
  var S = null; // current project state from the server
  var UI = { tab: 'review', hl: null, selReq: null, selMsg: null, editing: null, lastDiff: null, started: 0, logged: false, filter: '' };
  var STATE = { confirmed: ['✓', 'Confirmed'], unclear: ['?', 'Unclear'], missing: ['✗', 'Missing'], usernote: ['✎', 'User note'], removed: ['–', 'Removed'], excluded: ['⊘', 'Not needed'] };

  // ---------------------------------------------------------------- helpers
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k.indexOf('on') === 0) n.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) n.setAttribute(k, v === true ? '' : v);
    });
    (kids || []).forEach(function (c) { if (c != null && c !== false) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return n;
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { } }
  function when(iso) { try { return new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }); } catch (e) { return iso || ''; } }

  function api(method, url, body) {
    var opt = { method: method, headers: {} };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return { ok: false, message: 'Unexpected reply from the server.' }; }).then(function (d) { d._status = r.status; return d; });
    }).catch(function () {
      return { ok: false, error: 'network', message: 'No connection to the BriefReady server. Your text is safe here. Check that it is still running, then try again.' };
    });
  }

  function toast(msg, opt) {
    opt = opt || {};
    var t = el('div', { class: 'toast' + (opt.error ? ' err' : ''), role: 'status' }, [el('span', { text: msg })]);
    if (opt.undo) t.appendChild(el('button', { text: 'Undo', onclick: function () { t.remove(); opt.undo(); } }));
    $('toasts').appendChild(t);
    setTimeout(function () { if (t.parentNode) t.remove(); }, opt.undo ? 9000 : (opt.error ? 7000 : 3500));
  }

  function copy(text, what) {
    function done() { toast((what || 'Text') + ' copied. Paste it anywhere.'); }
    function fallback() {
      var ta = el('textarea', { style: 'position:fixed;left:-999px' }); ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); done(); } catch (e) { toast('Could not copy automatically. Please select the text and copy it.', { error: true }); }
      ta.remove();
    }
    if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
  }

  function logAction() {
    if (!S || UI.logged) return; UI.logged = true;
    api('POST', '/api/project/' + S.id + '/metric', { event: 'seconds_to_action', value: Math.round((Date.now() - UI.started) / 1000) });
  }
  function metric(ev) { if (S) api('POST', '/api/project/' + S.id + '/metric', { event: ev, value: 1 }); }

  // ---------------------------------------------------------------- modal
  var lastFocus = null;
  function modal(title, content, opt) {
    opt = opt || {};
    lastFocus = document.activeElement;
    var bg = el('div', { class: 'modal-bg', role: 'presentation' });
    var box = el('div', { class: 'modal' + (opt.wide ? ' wide' : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': title });
    function close() { bg.remove(); document.removeEventListener('keydown', onKey); if (lastFocus && lastFocus.focus) lastFocus.focus(); if (opt.onClose) opt.onClose(); }
    function onKey(e) { if (e.key === 'Escape') close(); }
    box.appendChild(el('div', { class: 'modal-h' }, [el('h2', { text: title }), el('button', { class: 'btn sm', text: 'Close', onclick: close, 'aria-label': 'Close dialog' })]));
    box.appendChild(el('div', { class: 'modal-b' }, [content]));
    bg.appendChild(box);
    bg.addEventListener('mousedown', function (e) { if (e.target === bg) close(); });
    document.addEventListener('keydown', onKey);
    $('modalRoot').appendChild(bg);
    var f = box.querySelector('textarea,input,select,.btn.primary') || box.querySelector('button');
    if (f) f.focus();
    return { close: close };
  }
  function confirmBox(title, body, okLabel, onOk, danger) {
    var m;
    var content = el('div', {}, [typeof body === 'string' ? el('p', { text: body }) : body,
      el('div', { class: 'row', style: 'margin-top:16px;justify-content:flex-end' }, [
        el('button', { class: 'btn', text: 'Cancel', onclick: function () { m.close(); } }),
        el('button', { class: 'btn ' + (danger ? 'danger' : 'primary'), text: okLabel, onclick: function () { m.close(); onOk(); } })])]);
    m = modal(title, content);
  }

  // ---------------------------------------------------------------- views
  function show(which) {
    ['home', 'progress', 'project'].forEach(function (id) { $(id).classList.toggle('hide', id !== which); });
    if (which === 'home') loadRecent();
    window.scrollTo(0, 0);
  }
  function goHome() {
    if (S && S.messages && S.messages[0]) { $('pasteBox').value = S.messages[0].text || ''; onPasteInput(); }
    S = null; UI.hl = null; UI.selReq = null;
    history.replaceState({ view: 'home' }, '', location.pathname);
    show('home'); $('pasteBox').focus({ preventScroll: true });
  }

  function loadRecent() {
    api('GET', '/api/projects').then(function (d) {
      var box = $('recent'), list = $('recentList');
      if (!d.ok || !d.projects.length) { box.classList.add('hide'); return; }
      list.replaceChildren();
      var last = d.projects[0];
      list.appendChild(el('button', { class: 'btn primary big resume', onclick: function () { openProject(last.id); }, text: '↩ Resume: ' + (last.title || 'Untitled request') }));
      d.projects.forEach(function (p) {
        list.appendChild(el('button', { class: 'recent-item', onclick: function () { openProject(p.id); } }, [
          el('b', { text: p.title || 'Untitled request' }),
          el('span', { class: 'small muted grow', text: when(p.created_at) + (p.current_version ? ' · Approved v' + p.current_version : '') }),
          p.is_demo ? el('span', { class: 'badge ai', text: 'Demo' }) : null, el('span', { text: '›' })]));
      });
      box.classList.remove('hide');
    });
  }

  function openProject(id, tab, fromHistory) {
    return api('GET', '/api/project/' + id).then(function (d) {
      if (!d.ok) { toast(d.message || 'Could not open that project.', { error: true }); goHome(); return; }
      setState(d.state, tab || 'review', true); show('project');
      if (!fromHistory) history.pushState({ view: 'project', id: id }, '', '#p=' + id);
    });
  }
  function setState(st, tab, fresh) {
    S = st; if (tab) UI.tab = tab;
    if (fresh) { UI.hl = null; UI.selReq = null; UI.selMsg = null; UI.lastDiff = null; UI.started = Date.now(); UI.logged = false; UI.editing = null; }
    renderProject();
  }

  // ---------------------------------------------------------------- home
  var REDACT_EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
  var REDACT_PHONE = /(?:\+?\d[\d\s().-]{8,}\d)/g;
  function checkRedact() {
    var box = $('redactBox'), t = $('pasteBox').value;
    var e = t.match(REDACT_EMAIL) || [], p = (t.match(REDACT_PHONE) || []).filter(function (x) { return x.replace(/\D/g, '').length >= 9; });
    if (!e.length && !p.length) { box.classList.add('hide'); return; }
    box.replaceChildren(el('span', { text: 'We spotted ' + (e.length ? e.length + ' email address' + (e.length > 1 ? 'es' : '') : '') + (e.length && p.length ? ' and ' : '') + (p.length ? p.length + ' phone number' + (p.length > 1 ? 's' : '') : '') + '. Hide them before analysing? ' }),
      el('button', { class: 'btn sm', text: 'Mask them', onclick: function () {
        $('pasteBox').value = $('pasteBox').value.replace(REDACT_EMAIL, '[email]').replace(REDACT_PHONE, function (m) { return m.replace(/\D/g, '').length >= 9 ? '[phone]' : m; });
        onPasteInput();
      } }), el('span', { class: 'small', text: ' (or ignore this and continue)' }));
    box.classList.remove('hide');
  }
  function onPasteInput() {
    var v = $('pasteBox').value;
    $('charCount').textContent = v.length.toLocaleString() + ' characters';
    lsSet('br_draft', v); checkRedact(); $('homeErr').classList.add('hide');
  }

  var progTimer = null;
  function runProgress() {
    var names = ['Reading the request', 'Checking every quote', 'Building the questions'], i = 0, box = $('progSteps');
    function draw() {
      box.replaceChildren();
      names.forEach(function (n, k) { box.appendChild(el('div', { class: 'step ' + (k < i ? 'done' : (k === i ? 'on' : '')) }, [el('span', { class: 'dot', text: k < i ? '✓' : String(k + 1) }), n])); });
    }
    draw(); progTimer = setInterval(function () { if (i < 2) { i++; draw(); } }, 700);
  }
  function stopProgress() { clearInterval(progTimer); }

  function analyze(text, opts) {
    opts = opts || {};
    text = (text || '').trim();
    var err = $('homeErr');
    if (!text) { err.textContent = 'Please paste the client\'s message first, or pick one of the examples below.'; err.classList.remove('hide'); $('pasteBox').focus(); return Promise.resolve(); }
    $('btnAnalyze').disabled = true; show('progress'); runProgress();
    var t0 = Date.now();
    return api('POST', '/api/analyze', { text: text, use_ai: $('useAi').checked, demo: !!opts.demo }).then(function (d) {
      var wait = Math.max(0, 1500 - (Date.now() - t0)); // let the progress be readable, but never block
      return new Promise(function (res) { setTimeout(res, wait); }).then(function () { return d; });
    }).then(function (d) {
      stopProgress(); $('btnAnalyze').disabled = false;
      if (!d.ok) {
        show('home');
        err.replaceChildren(el('b', { text: d.message || 'Something went wrong.' }), d.hint ? el('div', { class: 'small', style: 'margin-top:6px', text: d.hint }) : null);
        err.classList.remove('hide'); return;
      }
      lsSet('br_draft', '');
      setState(d.state, 'review', true); show('project'); history.pushState({ view: 'project', id: d.id }, '', '#p=' + d.id);
    });
  }

  // ---------------------------------------------------------------- project: pieces
  function badge(state, extra) {
    var s = STATE[state] || [' ', state];
    return el('span', { class: 'badge ' + state }, [el('span', { 'aria-hidden': 'true', text: s[0] }), s[1] + (extra || '')]);
  }
  function currentMsg() {
    var m = S.messages.filter(function (x) { return x.id === UI.selMsg; })[0];
    return m || S.messages[0];
  }
  function selectReq(p, scroll) {
    UI.selReq = p.id;
    if (p.quote && p.quote_start != null) {
      UI.selMsg = p.message_id;
      UI.hl = { msg: p.message_id, s: p.quote_start, e: p.quote_end, s2: p.conflict_start, e2: p.conflict_end };
    } else { UI.hl = null; }
    renderOrig(true);
    document.querySelectorAll('.req').forEach(function (c) { c.classList.toggle('sel', Number(c.getAttribute('data-id')) === p.id); });
  }

  function renderOrig(scroll) {
    var host = $('origHost'); if (!host) return;
    var m = currentMsg(), text = m.text, box = el('div', { class: 'orig-text', id: 'origText', style: 'position:relative', tabindex: '0', 'aria-label': 'Original message text' });
    var ranges = [];
    if (UI.hl && UI.hl.msg === m.id) {
      ranges.push({ s: UI.hl.s, e: UI.hl.e, c: 'q' });
      if (UI.hl.s2 != null) ranges.push({ s: UI.hl.s2, e: UI.hl.e2, c: 'q2' });
    }
    var cnt = { confirmed: 0, unclear: 0, usernote: 0 };
    if (UI.xray !== false) {
      var sel = ranges.slice();
      (S.points || []).forEach(function (p) {
        if (p.message_id !== m.id || p.quote_start == null || !cnt.hasOwnProperty(p.state)) return;
        if (sel.some(function (r) { return r.s < p.quote_end && p.quote_start < r.e; })) return;
        ranges.push({ s: p.quote_start, e: p.quote_end, c: 'x x-' + p.state, p: p }); cnt[p.state]++;
      });
    }
    ranges = ranges.filter(function (r) { return r.s != null && r.e > r.s && r.e <= text.length; }).sort(function (a, b) { return a.s - b.s; });
    var pos = 0;
    ranges.forEach(function (r) {
      if (r.s < pos) return;
      if (r.s > pos) box.appendChild(document.createTextNode(text.slice(pos, r.s)));
      var mkAttrs = { class: r.c, text: text.slice(r.s, r.e) };
      if (r.p) { mkAttrs.title = r.p.label + ': ' + r.p.state + ' (click to open)'; mkAttrs.onclick = (function (pp) { return function () { selectReq(pp, true); }; })(r.p); }
      box.appendChild(el('mark', mkAttrs)); pos = r.e;
    });
    if (pos < text.length) box.appendChild(document.createTextNode(text.slice(pos)));
    var pills = el('div', { class: 'pillrow', role: 'group', 'aria-label': 'Choose a message' });
    if (S.messages.length > 1) S.messages.forEach(function (x) {
      pills.appendChild(el('button', { class: 'pill', 'aria-pressed': String(x.id === m.id), text: x.label, onclick: function () { UI.selMsg = x.id; renderOrig(); } }));
    });
    host.replaceChildren(el('div', { class: 'orig-head' }, [el('b', { text: S.messages.length > 1 ? 'Original messages' : 'Original message' }), S.messages.length > 1 ? pills : null,
      el('span', { class: 'small muted', style: 'margin-left:auto', text: when(m.received_at) })]),
      el('div', { class: 'xlegend' }, [
        el('button', { class: 'btn sm', 'aria-pressed': String(UI.xray !== false), text: UI.xray !== false ? '🔍 X-Ray: on' : '🔍 X-Ray: off', onclick: function () { UI.xray = UI.xray === false; renderOrig(); } }),
        UI.xray !== false ? el('span', { class: 'xk x-confirmed', text: '✓ Confirmed ' + cnt.confirmed }) : null,
        UI.xray !== false ? el('span', { class: 'xk x-unclear', text: '? Unclear ' + cnt.unclear }) : null,
        UI.xray !== false && cnt.usernote ? el('span', { class: 'xk x-usernote', text: '✎ Your note ' + cnt.usernote }) : null,
        UI.xray !== false ? el('span', { class: 'small muted', text: 'Every colored phrase is the client\'s own words.' }) : null]), box);
    var mk = box.querySelector('mark.q');
    if (mk && scroll) box.scrollTo({ top: Math.max(0, mk.offsetTop - box.clientHeight / 2), behavior: 'smooth' });
  }

  function reqCard(p) {
    var open = UI.editing === p.id;
    var card = el('article', { class: 'req ' + p.state + (UI.selReq === p.id ? ' sel' : ''), 'data-id': p.id, 'data-search': ((p.label || '') + ' ' + (p.value || '') + ' ' + (p.quote || '')).toLowerCase(), tabindex: '0',
      'aria-label': p.label + ', ' + (STATE[p.state] || [0, p.state])[1] });
    card.addEventListener('click', function (e) { if (e.target.closest('button,textarea,summary,details')) return; selectReq(p, true); });
    card.addEventListener('keydown', function (e) { if ((e.key === 'Enter' || e.key === ' ') && e.target === card) { e.preventDefault(); selectReq(p, true); } });
    var top = el('div', { class: 'req-top' }, [badge(p.state), el('span', { class: 'lab', text: p.label }),
      p.blocking && p.state !== 'confirmed' && p.state !== 'removed' ? el('span', { class: 'badge block', text: 'Blocks start' }) : null,
      p.source === 'ai' ? el('span', { class: 'badge ai', text: 'AI-suggested' }) : null]);
    card.appendChild(top);
    var val = p.state === 'usernote' ? p.value + '  (not confirmed by the client)' : p.value;
    if (val && !open) card.appendChild(el('div', { class: 'val', text: val }));
    if (p.quote && !open) {
      var q = el('div', { class: 'qt' }, [el('span', { text: '“' + p.quote + '” ' })]);
      if (p.verified) q.appendChild(el('span', { class: 'badge ver', title: 'Code found this exact wording in the message', text: '✓ Verified at characters ' + p.quote_start + '–' + p.quote_end }));
      card.appendChild(q);
      if (p.conflict_quote) card.appendChild(el('div', { class: 'qt' }, [el('span', { text: 'Conflicts with: “' + p.conflict_quote + '”' })]));
    }
    if (p.note && p.state !== 'usernote' && !open) card.appendChild(el('div', { class: 'warnbox', style: 'margin-top:8px', text: '⚠ ' + p.note + '. It cannot be treated as confirmed.' }));
    if (p.state !== 'confirmed' && p.state !== 'removed' && p.question && !open) card.appendChild(el('div', { class: 'ask', text: 'Ask the client: ' + p.question }));
    if (open) {
      var ta = el('textarea', { class: 'edit-box', 'aria-label': 'Edit ' + p.label }); ta.value = p.value || '';
      card.appendChild(ta);
      card.appendChild(el('div', { class: 'small muted', style: 'margin-top:4px', text: 'Your edit is saved as a User note. It will not count as confirmed by the client until they say so.' }));
      card.appendChild(el('div', { class: 'req-actions' }, [
        el('button', { class: 'btn sm primary', text: 'Save note', onclick: function () { saveEdit(p, ta.value); } }),
        el('button', { class: 'btn sm', text: 'Cancel', onclick: function () { UI.editing = null; renderProject(); } })]));
      setTimeout(function () { ta.focus(); }, 0);
    } else {
      card.appendChild(el('details', { class: 'small', style: 'margin-top:6px' }, [el('summary', { class: 'muted', style: 'cursor:pointer', text: 'How this was decided' }),
        el('div', { class: 'muted', style: 'margin-top:4px', text: p.how || (p.source === 'user' ? 'You wrote this note yourself.' : 'Found by BriefReady in the message.') })]));
      if (p.state !== 'removed') card.appendChild(el('div', { class: 'req-actions' }, [
        el('button', { class: 'linkbtn', text: 'Edit', onclick: function () { UI.editing = p.id; renderProject(); } }),
        el('button', { class: 'linkbtn', text: 'Proof & history', onclick: function () { passport(p); } })]));
    }
    return card;
  }
  function saveEdit(p, value) {
    api('POST', '/api/project/' + S.id + '/edit', { req_id: p.id, value: value }).then(function (d) {
      if (!d.ok) { toast(d.message || 'Could not save that.', { error: true }); return; }
      UI.editing = null; setState(d.state);
      toast('Saved as a User note.', { undo: function () {
        api('POST', '/api/project/' + S.id + '/undo', { history_id: d.history_id }).then(function (u) { if (u.ok) { setState(u.state); toast('Edit undone.'); } else toast(u.message, { error: true }); });
      } });
    });
  }

  function passport(p) {
    var hist = S.history.filter(function (h) { return h.requirement_id === p.id; });
    var msgLabel = (S.messages.filter(function (m) { return m.id === p.message_id; })[0] || {}).label || '';
    var body = el('div', {}, [
      el('div', { class: 'row' }, [badge(p.state), el('b', { text: p.label })]),
      p.value ? el('p', { style: 'margin-top:8px', text: p.value }) : null,
      el('h3', { style: 'margin-top:16px', text: 'Original proof' }),
      p.quote ? el('div', { class: 'qt req' }, [el('div', { text: '“' + p.quote + '”' }),
        el('div', { class: 'small muted', text: (msgLabel ? msgLabel + ' · ' : '') + (p.verified ? 'Verified ✓ at characters ' + p.quote_start + '–' + p.quote_end : 'Not verified') })])
        : el('p', { class: 'muted', text: 'No quote yet, because the client has not said anything about this.' }),
      p.question && p.state !== 'confirmed' ? el('div', { children: null }, [el('h3', { style: 'margin-top:16px', text: 'Open question' }), el('p', { text: p.question })]) : null,
      el('h3', { style: 'margin:16px 0 8px', text: 'History' })]);
    if (!hist.length) body.appendChild(el('p', { class: 'muted', text: 'No changes yet. This is how it was first found.' }));
    else {
      var tl = el('ul', { class: 'tl' });
      hist.forEach(function (h) {
        tl.appendChild(el('li', {}, [el('div', { class: 'small muted', text: when(h.changed_at) + ' · by ' + h.changed_by }),
          el('div', {}, [el('span', { class: 'old', text: h.old_value || h.old_quote || '(nothing)' }), ' → ', el('b', { text: h.new_value || h.new_quote || '(removed)' })]),
          h.new_quote ? el('div', { class: 'small muted', text: 'Proof: “' + h.new_quote + '”' }) : null]));
      });
      body.appendChild(tl);
    }
    modal('Requirement passport', body);
  }

  // ---------------------------------------------------------------- project: main render
  function modeBadge() {
    var m = S.mode;
    if (m === 'sample') return el('span', { class: 'badge ai', title: 'This is a built-in example with a pre-checked result', text: 'Sample' });
    if (m === 'ai') return el('span', { class: 'badge ai', text: 'AI + verified' });
    return el('span', { class: 'badge excluded', title: 'Rule-based analysis, no AI service used', text: 'Offline mode: simpler analysis' });
  }

  function renderProject() {
    var host = $('project'); host.replaceChildren();
    var r = S.readiness;
    var gate = S.approved ? el('div', { class: 'gate app' }, ['🔒 APPROVED · Version ' + S.current_version]) :
      (r.ready ? el('div', { class: 'gate yes' }, ['✓ READY TO START']) : el('div', { class: 'gate no' }, ['✋ NOT READY']));
    var h = S.health;
    var health = el('div', { class: 'health', role: 'list', 'aria-label': 'Brief health' }, [
      hc(h.clarity, 'Important items resolved', 'The important items (scope, deadline, deliverables, responsibilities, definition of done) that are confirmed'),
      hc(h.verified, 'Quotes verified', 'Confirmed points whose quote code found in the message'),
      hc(h.open_questions, 'Open questions'), hc(h.blockers, 'Blocking items'), hc(h.changes, 'Changes since approval')]);
    host.appendChild(el('div', { class: 'proj-title' }, [el('h2', { text: S.title }), el('span', { class: 'badge excluded', text: S.type_label }), modeBadge(),
      el('button', { class: 'btn sm primary', text: '← Back to requests', onclick: goHome })]));
    S.notices.forEach(function (n) { host.appendChild(el('div', { class: 'warnbox', style: 'margin-bottom:10px', role: 'note', text: 'ℹ ' + n })); });
    host.appendChild(el('div', { class: 'card status' }, [gate, health]));
    host.appendChild(el('div', { class: 'coach', role: 'region', 'aria-label': 'Next step' }, [el('span', { class: 'lbl', text: 'Next step' }), el('span', { class: 'txt', text: S.coach.text }),
      el('button', { class: 'btn sm primary', text: S.coach.button, onclick: function () { UI.tab = S.coach.tab; renderProject(); $('tabs').scrollIntoView({ behavior: 'smooth', block: 'start' }); } })]));

    var pend = S.changes.filter(function (c) { return c.status === 'pending'; }).length;
    var tabs = [['review', 'Review'], ['brief', 'Brief'], ['questions', 'Questions', S.questions.first_round.length], ['reply', S.approved ? 'Changes' : 'Client reply', pend], ['history', 'History'], ['export', 'Export & more']];
    var tabBar = el('div', { class: 'tabs', role: 'tablist', id: 'tabs' });
    tabs.forEach(function (t) {
      tabBar.appendChild(el('button', { class: 'tab', role: 'tab', 'aria-selected': String(UI.tab === t[0]), onclick: function () { UI.tab = t[0]; renderProject(); } }, [t[1], t[2] ? el('span', { class: 'count', text: String(t[2]) }) : null]));
    });
    var panel = el('div', { class: 'panel', role: 'tabpanel' });
    ({ review: tabReview, brief: tabBrief, questions: tabQuestions, reply: tabReply, history: tabHistory, export: tabExport })[UI.tab](panel);
    host.appendChild(el('div', { class: 'grid' }, [
      el('div', { class: 'sticky' }, [el('div', { class: 'card orig', id: 'origHost' })]),
      el('div', { class: 'card' }, [tabBar, panel])]));
    host.appendChild(feedbackCard());
    renderOrig(false);
    renderDock();
  }
  function hc(v, label, tip) { return el('div', { class: 'hcell', role: 'listitem', title: tip || label }, [el('b', { text: String(v) }), el('span', { text: label })]); }

  // ---------------------------------------------------------------- tab: review
  function tabReview(p) {
    var r = S.readiness, e = S.evidence;
    var gb = el('div', { class: 'gatebox ' + (r.ready || S.approved ? 'yes' : 'no') });
    if (S.approved) {
      gb.appendChild(el('b', { text: '🔒 Approved as Version ' + S.current_version + ' on ' + when(S.approved_at) }));
      gb.appendChild(el('p', { class: 'small', style: 'margin-top:4px', text: 'Earlier versions never change. New client messages are checked for scope changes in the Changes tab.' }));
    } else if (r.ready) {
      gb.appendChild(el('b', { text: '✓ Everything important is confirmed.' }));
      gb.appendChild(el('div', { class: 'row', style: 'margin-top:10px' }, [el('button', { class: 'btn primary', text: 'Approve brief (lock Version 1)', onclick: function () { doApprove(false); } })]));
    } else {
      gb.appendChild(el('b', { text: 'Not ready yet. ' + (r.total - r.resolved) + ' important item' + (r.total - r.resolved === 1 ? '' : 's') + ' to settle:' }));
      var ul = el('ul'); r.blockers.forEach(function (b) {
        ul.appendChild(el('li', {}, [badge(b.state), el('b', { text: b.label, style: 'flex:1' }),
          el('button', { class: 'btn sm', text: 'Fix this', onclick: function () { fixThis(b.req_id); } })]));
      });
      gb.appendChild(ul);
    }
    if (S.approved && r.blockers.length) gb.appendChild(el('p', { class: 'small', style: 'margin-top:6px', text: '⚠ Approved with ' + r.blockers.length + ' open item' + (r.blockers.length === 1 ? '' : 's') + '. The client sees them as “still to be confirmed”, not as agreed.' }));
    gb.appendChild(el('div', { class: 'meter', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': String(r.total), 'aria-valuenow': String(r.resolved), 'aria-label': 'Important items resolved' }, [el('i', { style: 'width:' + (r.total ? Math.round(r.resolved / r.total * 100) : 0) + '%' })]));
    gb.appendChild(el('div', { class: 'small', style: 'margin-top:4px', text: r.resolved + ' of ' + r.total + ' important items resolved' }));
    if (!r.ready && !S.approved) gb.appendChild(el('div', { class: 'row', style: 'margin-top:10px' }, [el('button', { class: 'btn sm', text: 'Approve anyway (with open items)', onclick: function () { doApprove(true); } })]));
    p.appendChild(gb);
    if (S.approved) p.appendChild(signoffCard());
    p.appendChild(el('div', { class: 'small row', style: 'margin-bottom:10px' }, [el('span', {}, [el('b', { text: 'Evidence check: ' }), e.verified + ' of ' + e.confirmed + ' confirmed points have a quote verified by code' + (e.downgraded ? ' · ' + e.downgraded + ' downgraded because the quote could not be verified' : '') + '.']), el('button', { class: 'btn sm', text: '🛡 Test the verifier', onclick: testVerifier })]));
    var search = el('input', { class: 'in', id: 'searchBox', type: 'search', placeholder: 'Search points (press / to jump here)', 'aria-label': 'Search points', value: UI.filter });
    search.addEventListener('input', function () { UI.filter = search.value; applyFilter(); });
    p.appendChild(search);
    var attention = S.points.filter(function (x) { return ['unclear', 'missing', 'usernote'].indexOf(x.state) >= 0; }).sort(function (a, b) { return (b.blocking - a.blocking) || (a.priority - b.priority) || (a.id - b.id); });
    var done = S.points.filter(function (x) { return x.state === 'confirmed' && x.category !== 'exclusion'; });
    var excl = S.points.filter(function (x) { return x.category === 'exclusion' && x.state === 'confirmed'; });
    var removed = S.points.filter(function (x) { return x.state === 'removed'; });
    function group(title, arr, note) {
      if (!arr.length) return;
      p.appendChild(el('div', { class: 'group-h', text: title + ' (' + arr.length + ')' }));
      if (note) p.appendChild(el('p', { class: 'small muted', style: 'margin:-4px 0 8px', text: note }));
      arr.forEach(function (x) { p.appendChild(reqCard(x)); });
    }
    group('Needs your attention', attention, 'Click a card to see the client\'s exact words highlighted on the left.');
    group('Confirmed with proof', done);
    group('Not needed (exclusions)', excl);
    group('Removed after approval', removed);
    applyFilter();
  }
  function applyFilter() {
    var f = (UI.filter || '').toLowerCase().trim();
    document.querySelectorAll('.req').forEach(function (c) { c.classList.toggle('hide', !!f && c.getAttribute('data-search').indexOf(f) < 0); });
  }
  function fixThis(rid) {
    UI.tab = 'review'; var p = S.points.filter(function (x) { return x.id === rid; })[0]; renderProject();
    var c = document.querySelector('.req[data-id="' + rid + '"]');
    if (c) { c.scrollIntoView({ behavior: 'smooth', block: 'center' }); if (p) selectReq(p, true); c.focus({ preventScroll: true }); }
  }
  function doApprove(force) {
    function go() {
      api('POST', '/api/project/' + S.id + '/approve', { force: force }).then(function (d) {
        if (!d.ok) { toast(d.message || 'Could not approve.', { error: true }); return; }
        logAction(); setState(d.state, 'reply'); toast('Approved. Version 1 is locked. Paste a new client message to check for changes.');
      });
    }
    if (!force) { go(); return; }
    var ul = el('ul'); S.readiness.blockers.forEach(function (b) { ul.appendChild(el('li', { text: b.label + ' (' + STATE[b.state][1] + ')' })); });
    confirmBox('Approve with open items?', el('div', {}, [el('p', { text: 'These important items are not confirmed yet. They will be recorded as open in Version 1:' }), ul]), 'Approve anyway', go);
  }

  // ---------------------------------------------------------------- tab: brief
  function tabBrief(p) {
    p.appendChild(el('div', { class: 'row', style: 'margin-bottom:10px' }, [el('h3', { class: 'grow', text: 'Editable brief' }),
      el('button', { class: 'btn sm primary', text: 'Copy brief', onclick: function () { logAction(); metric('copy_brief'); copy(S.brief_text, 'Brief'); } })]));
    p.appendChild(el('p', { class: 'small muted', style: 'margin-bottom:10px', text: 'Only confirmed items are stated as facts. Everything else says what is still to be confirmed. Your own edits are labelled “User note”.' }));
    S.brief.forEach(function (g) {
      p.appendChild(el('div', { class: 'group-h', text: g.field }));
      g.items.forEach(function (i) {
        p.appendChild(el('div', { class: 'row', style: 'margin-bottom:6px;align-items:flex-start' }, [badge(i.state), el('span', { class: 'grow', text: i.text }),
          i.state !== 'removed' ? el('button', { class: 'linkbtn', text: 'Edit', onclick: function () { UI.tab = 'review'; UI.editing = i.req_id; renderProject(); var c = document.querySelector('.req[data-id="' + i.req_id + '"]'); if (c) c.scrollIntoView({ block: 'center' }); } }) : null]));
      });
    });
    p.appendChild(el('div', { class: 'row', style: 'margin:22px 0 8px' }, [el('h3', { class: 'grow', text: 'Deliverables checklist' }),
      el('button', { class: 'btn sm', text: 'Copy checklist', onclick: function () { logAction(); metric('copy_checklist'); copy(S.checklist_text, 'Checklist'); } })]));
    if (!S.checklist.length) p.appendChild(el('p', { class: 'muted', text: 'Nothing is confirmed yet.' }));
    S.checklist.forEach(function (c) { p.appendChild(el('div', { style: 'margin-bottom:4px' }, [(c.state === 'excluded' ? '☒ ' : '☐ '), c.text])); });
  }

  // ---------------------------------------------------------------- tab: questions
  function tabQuestions(p) {
    var q = S.questions;
    p.appendChild(el('h3', { text: q.first_round.length ? 'Ask the client these first' : 'No open questions' }));
    if (!q.first_round.length) p.appendChild(el('p', { class: 'muted', style: 'margin-top:6px', text: 'Everything that matters is confirmed. 🎉' }));
    else p.appendChild(el('p', { class: 'small muted', style: 'margin:4px 0 12px', text: 'Ranked by what blocks the project most. Short and answerable, so the client replies quickly.' }));
    q.first_round.forEach(function (it, i) {
      p.appendChild(el('div', { class: 'q' }, [el('div', {}, [el('span', { class: 'n', text: String(i + 1) }), el('b', { text: it.question })]),
        it.example ? el('div', { class: 'ex', text: it.example }) : null,
        el('div', { class: 'why', text: 'Why it ranks here: ' + (it.why || 'Helps complete the brief') }),
        it.quote ? el('div', { class: 'why', text: 'You said: “' + it.quote + '”' }) : null]));
    });
    if (q.first_round.length) {
      p.appendChild(el('div', { class: 'msg-preview', text: S.questions_text }));
      p.appendChild(el('div', { class: 'row' }, [el('button', { class: 'btn primary', text: 'Copy message for the client', onclick: function () { logAction(); metric('copy_questions'); copy(S.questions_text, 'Questions'); } }),
        !S.approved ? el('button', { class: 'btn', text: S.share ? 'Show client link' : '🔗 Create client link', onclick: makeLink }) : null]));
      p.appendChild(el('p', { class: 'small muted', style: 'margin-top:8px', text: 'The client link opens a simple page the client can answer from a phone. No login needed.' }));
    }
    if (q.second_round.length) {
      p.appendChild(el('details', { style: 'margin-top:18px' }, [el('summary', { style: 'cursor:pointer;font-weight:600', text: 'More questions for later (' + q.second_round.length + ')' }),
        el('div', { style: 'margin-top:8px' }, q.second_round.map(function (it) { return el('div', { class: 'q' }, [el('b', { text: it.question }), it.example ? el('div', { class: 'ex', text: it.example }) : null]); }))]));
    }
  }

  // ---------------------------------------------------------------- client sign-off (proof of agreement)
  function signoffCard() {
    var so = S.signoff || {}, cur = so.current || [], older = so.older || [];
    var card = el('div', { class: 'signcard' + (cur.length ? ' ok' : ''), role: 'region', 'aria-label': 'Client sign-off' });
    if (cur.length) {
      card.appendChild(el('h3', { text: '✅ Client agreed to Version ' + so.version }));
      cur.forEach(function (a) { card.appendChild(el('div', { class: 'who', text: a.name + ' · ' + when(a.agreed_at) })); });
    } else {
      card.appendChild(el('h3', { text: '✍️ Get the client’s sign-off on Version ' + so.version }));
      card.appendChild(el('p', { class: 'small muted', text: so.token ? 'Waiting for the client to open the link and agree.' : 'Send a link where the client reads the approved brief, with their own words as proof, and taps “I agree”.' }));
      older.forEach(function (a) { card.appendChild(el('div', { class: 'who small muted', text: 'Earlier: ' + a.name + ' agreed to Version ' + a.version + ' · changes since then are not yet agreed' })); });
    }
    var row = el('div', { class: 'row', style: 'margin-top:10px' });
    row.appendChild(el('button', { class: 'btn' + (cur.length ? '' : ' primary'), text: so.token ? 'Show sign-off link' : '🔗 Create sign-off link', onclick: makeSignoffLink }));
    card.appendChild(row);
    return card;
  }
  function makeSignoffLink() {
    api('POST', '/api/project/' + S.id + '/signoff-link').then(function (d) {
      if (!d.ok) { toast(d.message || 'Could not create the link.', { error: true }); return; }
      S = d.state; logAction();
      var url = location.origin + d.path;
      var text = 'Hi! Please read the agreed brief for "' + S.title + '" and tap "I agree" if it is right: ' + url;
      var body = el('div', {}, [el('p', { text: 'Send this link to the client. They see what was agreed (with their own words as proof) and what is still open, then record “I agree”.' }),
        el('input', { class: 'in', readonly: true, value: url, 'aria-label': 'Sign-off link', style: 'margin:10px 0', onfocus: function (e) { e.target.select(); } }),
        el('div', { class: 'row' }, [el('button', { class: 'btn primary', text: 'Copy message + link', onclick: function () { copy(text, 'Message'); } }),
          el('a', { class: 'btn', href: 'https://wa.me/?text=' + encodeURIComponent(text), target: '_blank', rel: 'noopener', text: 'Send on WhatsApp' }),
          el('button', { class: 'btn', text: 'Preview as the client (phone)', onclick: function () { phone(d.path); } }),
          el('button', { class: 'btn danger', text: 'Revoke link', onclick: function () { api('POST', '/api/project/' + S.id + '/signoff-link/revoke').then(function (x) { if (x.ok) { setState(x.state); toast('Link revoked. It no longer works.'); } }); } })]),
        el('p', { class: 'small muted', style: 'margin-top:10px', text: 'Refresh this page after the client agrees. Every agreement is saved with the date and a fingerprint of the approved version.' })]);
      modal('Client sign-off link', body);
      renderProject();
    });
  }
  function makeLink() {
    api('POST', '/api/project/' + S.id + '/share').then(function (d) {
      if (!d.ok) { toast(d.message || 'Could not create the link.', { error: true }); return; }
      S = d.state; logAction(); metric('client_link');
      var url = location.origin + d.path;
      var body = el('div', {}, [el('p', { text: 'Send this link to the client. It shows only the questions, in plain language.' }),
        el('input', { class: 'in', readonly: true, value: url, 'aria-label': 'Client link', style: 'margin:10px 0', onfocus: function (e) { e.target.select(); } }),
        el('div', { class: 'row' }, [el('button', { class: 'btn primary', text: 'Copy link', onclick: function () { copy(url, 'Link'); } }),
          el('button', { class: 'btn', text: 'Preview as the client (phone)', onclick: function () { phone(d.path); } }),
          el('button', { class: 'btn danger', text: 'Revoke link', onclick: function () { api('POST', '/api/project/' + S.id + '/share/revoke').then(function (x) { if (x.ok) { setState(x.state); toast('Link revoked. It no longer works.'); } }); } })]),
        el('p', { class: 'small muted', style: 'margin-top:10px', text: 'When the client answers, their answers appear in the History tab and update the brief automatically. Open this page again after they reply (use refresh).' })]);
      modal('Client review link', body);
      renderProject();
    });
  }
  function phone(path) { modal('Client view (phone size)', el('div', { class: 'phone' }, [el('iframe', { src: path, title: 'Client view' })]), { wide: false }); }

  // ---------------------------------------------------------------- tab: reply / changes
  function diffNode(d) {
    var wrap = el('div', { class: 'diff', 'aria-live': 'polite' });
    function sect(title, arr, mark) {
      if (!arr || !arr.length) return;
      wrap.appendChild(el('div', { class: 'group-h', text: title + ' (' + arr.length + ')' }));
      arr.forEach(function (x) {
        wrap.appendChild(el('div', { class: 'd' }, [el('b', { text: mark + ' ' + x.label }), el('div', { class: 'arrow' }, [x.old != null ? el('span', { class: 'old', text: x.old }) : null, x.old != null ? ' → ' : null, el('b', { text: x.new || '' })]),
          x.quote ? el('div', { class: 'small muted', text: 'Proof: “' + x.quote + '”' }) : null]));
      });
    }
    sect('Resolved', d.resolved, '✓'); sect('Updated', d.updated, '↻'); sect('New', d.new, '＋');
    wrap.appendChild(el('p', { style: 'margin-top:6px', text: d.still_open ? d.still_open + ' important item' + (d.still_open === 1 ? '' : 's') + ' still open.' : '🎉 No important items left open.' }));
    return wrap;
  }
  function tabReply(p) {
    if (!S.approved) {
      p.appendChild(el('h3', { text: 'Paste the client\'s reply' }));
      p.appendChild(el('p', { class: 'small muted', style: 'margin:4px 0 8px', text: 'BriefReady matches their answers to the open items, checks every quote, and keeps the old wording in history.' }));
      var ta = el('textarea', { class: 'in', style: 'min-height:120px', placeholder: 'e.g. "Please launch by 15 January. Customers should pay by UPI and card."', 'aria-label': 'Client reply' });
      var btn = el('button', { class: 'btn primary', text: 'Add reply', onclick: function () { sendReply(ta, btn); } });
      ta.addEventListener('keydown', function (e) { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) sendReply(ta, btn); });
      p.appendChild(ta); p.appendChild(el('div', { class: 'row', style: 'margin-top:10px' }, [btn, SAMPLES.demo[0] ? el('button', { class: 'btn ghost sm', text: 'Use example reply', onclick: function () { ta.value = SAMPLES.demo[0].text; } }) : null]));
      if (UI.lastDiff) { p.appendChild(el('h3', { style: 'margin-top:18px', text: 'What changed' })); p.appendChild(diffNode(UI.lastDiff)); }
      return;
    }
    // approved: change alerts
    p.appendChild(el('h3', { text: 'Check a new client message for scope changes' }));
    p.appendChild(el('p', { class: 'small muted', style: 'margin:4px 0 8px', text: 'Phrases like “add X”, “remove Y” or “move the deadline to 20 Feb” are flagged. Nothing changes until you accept it.' }));
    var ta2 = el('textarea', { class: 'in', style: 'min-height:100px', placeholder: 'e.g. "Add order tracking and remove customer login."', 'aria-label': 'New client message' });
    var b2 = el('button', { class: 'btn primary', text: 'Check for changes', onclick: function () { sendChange(ta2, b2); } });
    p.appendChild(ta2); p.appendChild(el('div', { class: 'row', style: 'margin-top:10px' }, [b2, SAMPLES.demo[1] ? el('button', { class: 'btn ghost sm', text: 'Use example message', onclick: function () { ta2.value = SAMPLES.demo[1].text; } }) : null]));
    var pend = S.changes.filter(function (c) { return c.status === 'pending'; });
    if (pend.length) p.appendChild(el('div', { class: 'group-h', text: 'Waiting for your decision (' + pend.length + ')' }));
    pend.forEach(function (c) { p.appendChild(changeCard(c, true)); });
    var sc = S.scope;
    p.appendChild(el('div', { class: 'group-h', text: 'Scope creep meter' }));
    p.appendChild(el('div', { class: 'meter-grid' }, [mg(sc.base_features, 'Features at approval'), mg('+' + sc.added, 'Added'), mg('−' + sc.removed, 'Removed'), mg(sc.changed, 'Changed')]));
    p.appendChild(el('p', { class: 'small', text: sc.base_features ? 'Net scope change since approval: ' + (sc.net_percent > 0 ? '+' : '') + sc.net_percent + '% (' + sc.added + ' added, ' + sc.removed + ' removed, based on ' + sc.base_features + ' confirmed features at Version 1).' : 'Version 1 had no confirmed features, so a percentage is not shown.' }));
    changeRequest(p);
    var decided = S.changes.filter(function (c) { return c.status !== 'pending'; });
    if (decided.length) { p.appendChild(el('div', { class: 'group-h', text: 'Decided' })); decided.forEach(function (c) { p.appendChild(changeCard(c, false)); }); }
  }
  function mg(v, l) { return el('div', {}, [el('b', { text: String(v) }), el('span', { class: 'small muted', text: l })]); }
  function changeCard(c, pending) {
    var p = [el('span', { class: 'kind', text: c.kind }), ' ', el('b', { text: c.label })];
    var card = el('div', { class: 'chg ' + c.kind }, [el('div', {}, p),
      c.kind === 'CHANGED' ? el('div', {}, [el('span', { class: 'old', text: c.old_value || '' }), ' → ', el('b', { text: c.new_value || '' })]) : null,
      el('div', { class: 'small muted', style: 'margin-top:4px', text: 'Client wrote: “' + c.quote + '”' }),
      el('button', { class: 'linkbtn', text: 'Show in message', onclick: function () { UI.selMsg = c.message_id; UI.hl = { msg: c.message_id, s: c.quote_start, e: c.quote_end }; renderOrig(true); } })]);
    if (pending) card.appendChild(el('div', { class: 'row', style: 'margin-top:6px' }, [
      el('button', { class: 'btn sm primary', text: 'Accept (new version)', onclick: function () { changeAct(c, 'accept'); } }),
      el('button', { class: 'btn sm', text: 'Dismiss', onclick: function () { changeAct(c, 'dismiss'); } })]));
    else card.appendChild(el('div', { class: 'small', style: 'margin-top:4px', text: c.status === 'accepted' ? '✓ Accepted' : 'Dismissed' }));
    return card;
  }
  function changeAct(c, act) {
    api('POST', '/api/project/' + S.id + '/changes/' + c.id + '/' + act).then(function (d) {
      if (!d.ok) { toast(d.message, { error: true }); return; }
      setState(d.state); toast(act === 'accept' ? 'Accepted. Version ' + d.state.current_version + ' created. Earlier versions are unchanged.' : 'Dismissed.');
    });
  }
  function sendReply(ta, btn) {
    var t = ta.value.trim(); if (!t) { toast('Please paste the client\'s reply first.', { error: true }); ta.focus(); return; }
    btn.disabled = true; btn.textContent = 'Reading…';
    return api('POST', '/api/project/' + S.id + '/reply', { text: t, use_ai: $('useAi').checked }).then(function (d) {
      btn.disabled = false; btn.textContent = 'Add reply';
      if (!d.ok) { toast(d.message || 'Could not add the reply.', { error: true }); return; }
      UI.lastDiff = d.diff; UI.hl = null; setState(d.state, 'reply');
      if (d.empty) toast(d.message, { error: true }); else toast('Reply added. See what changed below.');
    });
  }
  function sendChange(ta, btn) {
    var t = ta.value.trim(); if (!t) { toast('Please paste the new message first.', { error: true }); ta.focus(); return; }
    btn.disabled = true;
    return api('POST', '/api/project/' + S.id + '/changes', { text: t }).then(function (d) {
      btn.disabled = false;
      if (!d.ok) { toast(d.message || 'Could not check the message.', { error: true }); return; }
      setState(d.state, 'reply'); toast(d.count ? d.count + ' change' + (d.count > 1 ? 's' : '') + ' flagged for your decision.' : d.message);
    });
  }
  function changeRequest(p) {
    var added = S.changes.filter(function (c) { return c.status === 'accepted' && c.kind === 'ADDED'; });
    var removed = S.changes.filter(function (c) { return c.status === 'accepted' && c.kind === 'REMOVED'; });
    p.appendChild(el('div', { class: 'group-h', text: 'Change request note' }));
    if (!added.length) { p.appendChild(el('p', { class: 'muted small', text: 'Accept an “Added” change to prepare a ready-to-send note with extra time and cost.' })); return; }
    p.appendChild(el('p', { class: 'small muted', style: 'margin-bottom:8px', text: 'The numbers below are YOUR own inputs (not AI estimates).' }));
    var cur = el('input', { class: 'in', value: lsGet('br_cur') || '₹', 'aria-label': 'Currency symbol', maxlength: '4' });
    var rate = el('input', { class: 'in', type: 'number', min: '0', value: lsGet('br_rate') || '', placeholder: 'e.g. 500', 'aria-label': 'Hourly rate' });
    p.appendChild(el('div', { class: 'grid2' }, [el('label', { class: 'f' }, ['Currency', cur]), el('label', { class: 'f' }, ['Rate per hour', rate])]));
    var hours = {}, out = el('pre', { class: 'out' });
    added.forEach(function (c) {
      var inp = el('input', { class: 'in', type: 'number', min: '0', step: '0.5', placeholder: 'hours', 'aria-label': 'Hours for ' + c.label, style: 'max-width:120px' });
      hours[c.id] = inp; inp.addEventListener('input', gen);
      p.appendChild(el('div', { class: 'row', style: 'margin-top:8px' }, [el('span', { class: 'grow', text: c.label }), inp, el('span', { class: 'small muted', text: 'hours' })]));
    });
    function gen() {
      var r = parseFloat(rate.value) || 0, c = cur.value || '', th = 0, lines = [];
      lsSet('br_cur', cur.value); lsSet('br_rate', rate.value);
      added.forEach(function (x) {
        var h = parseFloat(hours[x.id].value) || 0; th += h;
        lines.push('- ' + x.label + ' (client wrote: "' + x.quote + '"): ' + h + ' h' + (r ? ' × ' + c + r + ' = ' + c + (h * r).toLocaleString() : ''));
      });
      var txt = ['Change request: ' + S.title, '', 'Since Version 1 was approved, the following was requested:', ''].concat(lines);
      if (removed.length) txt = txt.concat(['', 'Also removed from scope: ' + removed.map(function (x) { return x.label; }).join(', ') + ' (any credit to be discussed).']);
      txt = txt.concat(['', 'Estimated extra: ' + th + ' hours' + (r ? ', ' + c + (th * r).toLocaleString() : ''), 'These figures are estimates entered by me. Please reply to approve this change.']);
      out.textContent = txt.join('\n');
    }
    cur.addEventListener('input', gen); rate.addEventListener('input', gen); gen();
    p.appendChild(out);
    p.appendChild(el('button', { class: 'btn sm', style: 'margin-top:8px', text: 'Copy change request', onclick: function () { copy(out.textContent, 'Change request'); } }));
  }

  // ---------------------------------------------------------------- tab: history
  function tabHistory(p) {
    p.appendChild(el('h3', { text: 'Versions' }));
    if (!S.versions.length) p.appendChild(el('p', { class: 'muted', style: 'margin:6px 0 14px', text: 'No version yet. Version 1 is created when you approve the brief.' }));
    else {
      var tl = el('ul', { class: 'tl', style: 'margin-top:10px' });
      S.versions.forEach(function (v) {
        tl.appendChild(el('li', {}, [el('b', { text: 'Version ' + v.number }), el('span', { class: 'small muted', text: ' · ' + when(v.approved_at) + ' · ' + v.reason }),
          el('details', { class: 'small' }, [el('summary', { style: 'cursor:pointer;color:var(--brand)', text: 'View snapshot (' + v.snapshot.length + ' items)' }),
            el('ul', {}, v.snapshot.filter(function (s) { return s.state === 'confirmed' || s.state === 'usernote'; }).map(function (s) { return el('li', { text: s.label + ': ' + (s.value || s.quote || '') }); }))])]));
      });
      p.appendChild(tl);
    }
    p.appendChild(el('h3', { style: 'margin:18px 0 8px', text: 'Messages' }));
    S.messages.forEach(function (m) {
      p.appendChild(el('div', { class: 'q' }, [el('div', { class: 'small muted', text: m.label + ' · ' + when(m.received_at) }), el('div', { style: 'white-space:pre-wrap;margin-top:4px', text: m.text.length > 280 ? m.text.slice(0, 280) + '…' : m.text }),
        m.diff && (m.diff.resolved.length || m.diff.updated.length || m.diff.new.length) ? el('details', { class: 'small' }, [el('summary', { style: 'cursor:pointer;color:var(--brand)', text: 'What this message changed' }), diffNode(m.diff)]) : null]));
    });
    p.appendChild(el('h3', { style: 'margin:18px 0 8px', text: 'Activity' }));
    var hist = S.history.slice().reverse();
    if (!hist.length) p.appendChild(el('p', { class: 'muted', text: 'No changes yet.' }));
    else {
      var t2 = el('ul', { class: 'tl' });
      hist.slice(0, 40).forEach(function (h) {
        t2.appendChild(el('li', {}, [el('div', { class: 'small muted', text: when(h.changed_at) + ' · ' + h.changed_by }), el('b', { text: h.label }),
          el('div', {}, [el('span', { class: 'old', text: h.old_value || h.old_quote || '(nothing)' }), ' → ', el('span', { text: h.new_value || h.new_quote || '(removed)' })])]));
      });
      p.appendChild(t2);
    }
  }

  // ---------------------------------------------------------------- tab: export & more
  function tabExport(p) {
    p.appendChild(el('h3', { text: 'Take it with you' }));
    p.appendChild(el('div', { class: 'row', style: 'margin:10px 0' }, [
      el('button', { class: 'btn primary', text: 'Copy brief', onclick: function () { logAction(); metric('copy_brief'); copy(S.brief_text, 'Brief'); } }),
      el('button', { class: 'btn', text: 'Copy checklist', onclick: function () { logAction(); copy(S.checklist_text, 'Checklist'); } }),
      el('a', { class: 'btn', href: '/api/project/' + S.id + '/export.md', text: 'Download Markdown', onclick: function () { metric('export'); } }),
      el('a', { class: 'btn', href: '/api/project/' + S.id + '/export.html', target: '_blank', rel: 'noopener', text: 'Printable page', onclick: function () { metric('export'); } })]));
    p.appendChild(el('p', { class: 'small muted', text: 'Exports include a verification appendix: every quote, its position in the original message and the versions.' }));
    p.appendChild(el('h3', { style: 'margin:22px 0 8px', text: 'Coming soon (not built yet)' }));
    p.appendChild(el('ul', { class: 'small muted', style: 'margin:0;padding-left:18px' }, ['Voice dictation and WhatsApp export import', 'Translate questions into the client\'s language', 'Statement of Work draft', 'Timeline feasibility and user stories', 'Slack, email and Notion integrations'].map(function (t) { return el('li', { text: t }); })));
    p.appendChild(el('h3', { style: 'margin:22px 0 8px', text: 'Your data' }));
    p.appendChild(el('div', { class: 'row' }, [
      el('button', { class: 'btn danger', text: 'Delete this project', onclick: function () { confirmBox('Delete this project?', 'The request, brief, history and client link are permanently removed from this app.', 'Delete', function () { api('DELETE', '/api/project/' + S.id).then(function () { toast('Project deleted.'); goHome(); }); }, true); } }),
      el('button', { class: 'btn danger', text: 'Delete all my data', onclick: deleteAll })]));
  }
  function deleteAll() {
    confirmBox('Delete all data?', 'Every project, reply, version and feedback entry is permanently removed from this app. This cannot be undone.', 'Delete everything', function () {
      api('POST', '/api/delete-all').then(function (d) { lsSet('br_draft', ''); toast('Deleted ' + (d.deleted || 0) + ' project(s).'); goHome(); $('pasteBox').value = ''; onPasteInput(); });
    }, true);
  }

  // ---------------------------------------------------------------- feedback
  function feedbackCard() {
    var rating = 0, useful = null, stars = el('div', { class: 'stars', role: 'group', 'aria-label': 'Rating from 1 to 5' });
    var starBtns = [1, 2, 3, 4, 5].map(function (n) { return el('button', { class: 'star', type: 'button', 'aria-label': n + ' out of 5', 'aria-pressed': 'false', text: '★', onclick: function () { rating = n; starBtns.forEach(function (b, i) { b.setAttribute('aria-pressed', String(i < n)); }); } }); });
    starBtns.forEach(function (b) { stars.appendChild(b); });
    var yes = el('button', { class: 'btn sm', type: 'button', text: '👍 Yes', 'aria-pressed': 'false' }), no = el('button', { class: 'btn sm', type: 'button', text: '👎 Not really', 'aria-pressed': 'false' });
    yes.addEventListener('click', function () { useful = true; yes.classList.add('primary'); no.classList.remove('primary'); });
    no.addEventListener('click', function () { useful = false; no.classList.add('primary'); yes.classList.remove('primary'); });
    var missed = el('textarea', { class: 'in', placeholder: 'What did we miss? What confused you?', 'aria-label': 'What did we miss' });
    var role = el('select', { class: 'in', 'aria-label': 'Your role' }, ['freelancer', 'student', 'team member', 'other'].map(function (r) { return el('option', { value: r, text: r }); }));
    var qok = el('input', { type: 'checkbox', id: 'qok' });
    var send = el('button', { class: 'btn primary', text: 'Send feedback', onclick: function () {
      if (!rating) { toast('Please tap a star rating first.', { error: true }); return; }
      api('POST', '/api/project/' + S.id + '/feedback', { rating: rating, useful: useful, missed: missed.value, role: role.value, quote_ok: qok.checked }).then(function (d) { if (d.ok) { toast('Thank you! Feedback saved on this computer.'); det.removeAttribute('open'); } else toast(d.message || 'Could not save.', { error: true }); });
    } });
    var det = el('details', { class: 'card pad', style: 'margin-top:14px' }, [el('summary', { style: 'cursor:pointer;font-weight:700', text: 'Was this brief useful? Tell us what we missed' }),
      el('div', { style: 'display:grid;gap:10px;margin-top:12px' }, [stars, el('div', { class: 'row' }, [yes, no]), missed, el('label', { class: 'f' }, ['Your role', role]),
        el('label', { class: 'row small' }, [qok, ' You may quote me (without my name)']), send])]);
    return det;
  }

  // ---------------------------------------------------------------- verifier demo
  function testVerifier() {
    var m = S && S.messages ? S.messages.filter(function (x) { return x.type === 'request'; })[0] : null;
    verifierLab(m ? m.text : '');
  }

  // ---------------------------------------------------------------- verifier test (works with no project)
  function verifierLab(text) {
    var ta = el('textarea', { class: 'in', style: 'min-height:90px', 'aria-label': 'Message to test against' });
    ta.value = text || '';
    var out = el('div', { 'aria-live': 'polite' });
    function run() {
      out.replaceChildren(el('p', { class: 'muted', text: 'Checking…' }));
      api('POST', '/api/verifier-demo', { text: ta.value }).then(function (d) {
        if (!d.ok) { out.replaceChildren(el('div', { class: 'errbox', text: d.message || 'Could not run the test.' })); return; }
        if (!ta.value.trim()) ta.value = d.source;
        var rows = d.results.map(function (r) {
          var good = r.result === 'confirmed' && r.verified;
          return el('div', { class: 'vrow ' + (good ? 'okv' : 'rej') }, [
            el('b', { text: r.label }),
            el('div', { class: 'small', text: 'A pretend AI claims (state CONFIRMED): “' + r.quote + '”' }),
            el('div', { class: 'res', text: good ? '✓ Found in the message at characters ' + r.start + '–' + r.end + '. Stays CONFIRMED.' : '✗ Not found in the message. Downgraded to ' + r.result.toUpperCase() + '.' })]);
        });
        out.replaceChildren.apply(out, rows.concat([el('div', { class: d.passed ? 'okbox' : 'errbox', style: 'margin-top:10px', text: d.passed ? 'PASS: invented and paraphrased quotes cannot become Confirmed; only the genuine quote can. This check is ordinary code, not AI.' : 'FAIL: please report this.' })]));
      });
    }
    var body = el('div', {}, [
      el('p', { text: 'We pretend an AI made things up, then let the checking code look for each quote inside the client\'s real message. Edit the message below to try your own.' }),
      el('label', { class: 'f' }, ['Client message', ta]),
      el('div', { class: 'row', style: 'margin:8px 0' }, [el('button', { class: 'btn primary', text: 'Run the test', onclick: run })]), out]);
    modal('Test the verifier', body, { wide: true });
    run();
  }

  // ---------------------------------------------------------------- evidence lab and about
  function lab() {
    api('GET', '/api/evidence').then(function (d) {
      if (!d.ok) { toast('Could not load the Evidence Lab.', { error: true }); return; }
      var s = d.summary, body = el('div', {});
      body.appendChild(el('p', { class: 'muted', text: 'For the team. Shows only what this app actually recorded. Nothing here is estimated or invented.' }));
      if (!s.feedback_count && !s.projects_real) {
        body.appendChild(el('div', { class: 'warnbox', text: 'No data yet. Analyse a real client request and ask testers to send feedback. Samples and the demo are not counted.' }));
      }
      function k(v, l) { return el('div', {}, [el('b', { text: v == null ? 'n/a' : String(v) }), el('span', { class: 'small muted', text: l })]); }
      body.appendChild(el('div', { class: 'kpi' }, [k(s.projects_real, 'Real requests analysed'), k(s.feedback_count, 'Feedback responses'), k(s.avg_rating, 'Average rating (1–5)'), k(s.useful_yes + ' of ' + s.feedback_count, 'Said it was useful'),
        k(s.median_seconds_to_action, 'Median seconds to first action'), k(s.avg_analysis_ms == null ? null : s.avg_analysis_ms + ' ms', 'Avg analysis time'), k(s.questions_copied, 'Questions copied'), k(s.points_edited, 'Points edited by users'),
        k(s.quotes_rejected, 'Quotes rejected by the verifier'), k(s.evidence_integrity_violations, 'Integrity violations (must be 0)')]));
      body.appendChild(el('p', { class: 'small muted', text: 'Also tried: ' + s.projects_sample + ' sample request(s), ' + s.projects_demo + ' demo project(s) (excluded above).' }));
      if (s.quotes.length) { body.appendChild(el('h3', { text: 'Tester quotes (permission given)' })); s.quotes.forEach(function (q) { body.appendChild(el('div', { class: 'qt req', style: 'cursor:default', text: '“' + q.text + '”  · ' + q.role + ', ' + q.rating + '/5' })); }); }
      body.appendChild(el('div', { class: 'row', style: 'margin-top:14px' }, [el('a', { class: 'btn primary', href: '/api/evidence.md', text: 'Export evidence summary (Markdown)' })]));
      modal('Evidence Lab', body, { wide: true });
    });
  }
  function about() {
    var li = function (a) { return el('ul', { style: 'margin:6px 0 14px;padding-left:20px' }, a.map(function (t) { return el('li', { text: t }); })); };
    modal('About BriefReady', el('div', {}, [
      el('p', { text: 'BriefReady turns a vague client request into a Proof-Carrying Brief: every confirmed point has a quote that code verified in the original text, every gap becomes a question, and every later change is flagged. “No proof, no promise.”' }),
      el('h3', { style: 'margin-top:14px', text: 'Why it exists' }),
      el('p', { text: 'PMI’s Pulse of the Profession reports that 47% of unsuccessful projects fail to meet goals due to inaccurate requirements management, and the NaPiRE survey (228 companies, 10 countries) found incomplete or hidden requirements the most frequently reported problem. These studies cover organisations and software teams, not freelancers specifically. Our own user research is reported in the Evidence Lab only when it is real.' }),
      el('h3', { style: 'margin-top:14px', text: 'Known limits (honest)' }),
      li(['Quote checking proves the wording exists in the message, not that it was understood.', 'Change matching can be wrong, so you confirm every change.', 'Offline mode is rule-based and simpler than the AI service. It handles English best; mixed-language text needs human review.', 'Estimates, suggestions and samples are always labelled.']),
      el('h3', { text: 'Privacy' }),
      el('p', { text: 'Your projects are saved by this app and can only be opened from your own browser (a private random id is kept in a cookie). Anyone you send a client or sign-off link to can open that one page. Text is sent to an AI service only if you switch it on and a key is configured. You can delete everything at any time.' }),
      el('h3', { style: 'margin-top:14px', text: 'AI disclosure' }),
      el('p', { text: 'This app was built with AI assistance (Claude). Libraries: Flask and SQLite. The optional analysis service is Google Gemini.' }),
      el('div', { class: 'row', style: 'margin-top:16px' }, [el('button', { class: 'btn danger', text: 'Delete all my data', onclick: deleteAll })])]), { wide: true });
  }

  // ---------------------------------------------------------------- onboarding
  function onboarding() {
    if (lsGet('br_onboarded')) return;
    var steps = [['1 · Paste', 'Paste the message your client sent. Chat, email or voice-note text all work.'], ['2 · Review', 'See what is confirmed, unclear or missing. Click any point to see the client\'s exact words.'], ['3 · Ask and approve', 'Send the questions, paste the reply, then approve. After that, new requests are flagged as changes.']];
    var i = 0, m, wrap = el('div'), title = el('h3'), txt = el('p', { style: 'margin:8px 0 16px' });
    var next = el('button', { class: 'btn primary', onclick: function () { if (i < 2) { i++; draw(); } else finish(true); } });
    function draw() { title.textContent = steps[i][0]; txt.textContent = steps[i][1]; next.textContent = i < 2 ? 'Next' : 'Try an example'; }
    function finish(example) { lsSet('br_onboarded', '1'); m.close(); if (example && SAMPLES.samples[0]) { $('pasteBox').value = SAMPLES.samples[0].text; onPasteInput(); $('pasteBox').focus(); } }
    wrap.appendChild(title); wrap.appendChild(txt); wrap.appendChild(el('div', { class: 'row' }, [next, el('button', { class: 'btn ghost', text: 'Skip', onclick: function () { finish(false); } })]));
    draw(); m = modal('Welcome to BriefReady', wrap, { onClose: function () { lsSet('br_onboarded', '1'); } });
  }

  // ---------------------------------------------------------------- guided demo
  var DEMO = { on: false, step: -1 };
  var demoSteps = [
    { t: 'The client\'s vague message', x: 'A client wrote: "modern… completed ASAP… customers make payments". BriefReady reads it. Notice NOT READY and the list of what blocks the start.',
      act: function () { return api('POST', '/api/demo/reset').then(function (d) { if (!d.ok) throw new Error(d.message); setState(d.state, 'review', true); show('project'); history.pushState({ view: 'project', id: d.id }, '', '#p=' + d.id); }); } },
    { t: 'Proof for every point', x: 'Each confirmed point has the client\'s exact words, highlighted on the left, with a Verified ✓ badge from code (not AI).',
      act: function () { var p = S.points.filter(function (x) { return x.state === 'confirmed' && x.quote && x.category === 'feature'; })[0]; UI.tab = 'review'; renderProject(); if (p) { selectReq(p, true); } } },
    { t: 'Invented quotes are rejected', x: 'If an AI invents something, the code cannot find it in the message, so it can never become Confirmed.', act: function () { testVerifier(); } },
    { t: 'Questions and the client link', x: 'Gaps become ranked questions. The client link is a simple phone page the client can answer without a login.',
      act: function () { UI.tab = 'questions'; renderProject(); return api('POST', '/api/project/' + S.id + '/share').then(function (d) { if (d.ok) { S = d.state; renderProject(); phone(d.path); } }); } },
    { t: 'The client replies', x: 'The reply is matched to the open items. "ASAP" becomes "15 January" and the old wording stays in history.',
      act: function () { UI.tab = 'reply'; renderProject(); var ta = document.querySelector('[aria-label="Client reply"]'); if (ta) ta.value = SAMPLES.demo[0].text; return sendReply(ta, document.querySelector('.panel .btn.primary')); } },
    { t: 'Approve Version 1', x: 'Approving locks Version 1. A few items are still open, and this is recorded honestly as "approved with open items".',
      act: function () { return api('POST', '/api/project/' + S.id + '/approve', { force: true }).then(function (d) { if (d.ok) { setState(d.state, 'reply'); } }); } },
    { t: 'A new request arrives', x: 'After approval, new messages are checked. "Add order tracking and remove customer login" is flagged for YOUR decision.',
      act: function () { UI.tab = 'reply'; renderProject(); var ta = document.querySelector('[aria-label="New client message"]'); if (ta) ta.value = SAMPLES.demo[1].text; return sendChange(ta, document.querySelector('.panel .btn.primary')); } },
    { t: 'Accept and measure the scope creep', x: 'Accepting creates Version 2 and the scope meter shows the growth, ready for a change request with your own rate and hours.',
      act: function () { var pend = S.changes.filter(function (c) { return c.status === 'pending'; }); return pend.reduce(function (pr, c) { return pr.then(function () { return api('POST', '/api/project/' + S.id + '/changes/' + c.id + '/accept').then(function (d) { if (d.ok) setState(d.state, 'reply'); }); }); }, Promise.resolve()); } },
    { t: 'The result', x: 'Every point has proof, every gap had a question, every change was flagged. Check the health bar and the evidence figure at the top.',
      act: function () { UI.tab = 'review'; renderProject(); window.scrollTo({ top: 0, behavior: 'smooth' }); } }];
  function renderDock() {
    var dock = $('dock'); dock.replaceChildren(); if (!DEMO.on) return;
    var s = demoSteps[DEMO.step];
    dock.appendChild(el('div', { class: 'dock', role: 'region', 'aria-label': 'Guided demo' }, [
      el('h3', {}, ['▶ Step ' + (DEMO.step + 1) + ' of ' + demoSteps.length + ': ' + s.t]),
      el('div', { class: 'bar' }, [el('i', { style: 'width:' + Math.round((DEMO.step + 1) / demoSteps.length * 100) + '%' })]),
      el('p', { class: 'small', text: s.x }),
      el('div', { class: 'row', style: 'margin-top:10px' }, [
        el('button', { class: 'btn sm primary', id: 'demoNext', text: DEMO.step < demoSteps.length - 1 ? 'Next ▶' : 'Finish', onclick: demoNext }),
        el('button', { class: 'btn sm', text: 'Stop demo', onclick: function () { DEMO.on = false; renderDock(); } })])]));
  }
  function runDemoStep() {
    var btn = $('demoNext'); if (btn) btn.disabled = true;
    var done = function () { renderDock(); };
    try {
      var r = demoSteps[DEMO.step].act();
      if (r && r.then) r.then(done, function (e) { toast('Demo step failed: ' + (e.message || 'please try again'), { error: true }); done(); }); else done();
    } catch (e) { toast('Demo step failed. You can press Next to continue.', { error: true }); done(); }
  }
  function demoNext() {
    if (DEMO.step >= demoSteps.length - 1) { DEMO.on = false; renderDock(); return; }
    DEMO.step++; renderDockText(); runDemoStep();
  }
  function renderDockText() { renderDock(); }
  function startDemo() {
    if (!SAMPLES.demo.length) { toast('Demo data is still loading. Try again in a second.', { error: true }); return; }
    DEMO.on = true; DEMO.step = -1; demoNext();
  }

  // ---------------------------------------------------------------- init
  function init() {
    $('goHome').addEventListener('click', goHome);
    $('btnAbout').addEventListener('click', about);
    $('btnDemo').addEventListener('click', startDemo);
    $('homeDemo').addEventListener('click', startDemo);
    $('btnVerify').addEventListener('click', function () { verifierLab($('pasteBox').value.trim()); });
    $('homeVerify').addEventListener('click', function () { verifierLab($('pasteBox').value.trim()); });
    $('btnLab').addEventListener('click', lab);
    $('homeLab').addEventListener('click', lab);
    $('footAbout').addEventListener('click', function (e) { e.preventDefault(); about(); });
    $('btnTheme').addEventListener('click', function () {
      var cur = document.documentElement.getAttribute('data-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
      var nx = cur === 'dark' ? 'light' : 'dark'; document.documentElement.setAttribute('data-theme', nx); lsSet('br_theme', nx);
    });
    $('privacyClose').addEventListener('click', function () { $('privacy').classList.add('hide'); lsSet('br_privacy', '1'); });
    if (lsGet('br_privacy')) $('privacy').classList.add('hide');
    var pb = $('pasteBox'); pb.value = lsGet('br_draft') || ''; pb.addEventListener('input', onPasteInput); onPasteInput();
    pb.addEventListener('keydown', function (e) { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); analyze(pb.value); } });
    $('btnAnalyze').addEventListener('click', function () { analyze(pb.value); });
    $('btnClear').addEventListener('click', function () { pb.value = ''; onPasteInput(); pb.focus(); });
    document.addEventListener('keydown', function (e) {
      if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '')) { var sb = $('searchBox'); if (sb) { e.preventDefault(); sb.focus(); } }
    });
    window.addEventListener('popstate', function () {
      var m = /#p=(\d+)/.exec(location.hash);
      if (m) { if (!S || S.id !== Number(m[1])) openProject(Number(m[1]), 'review', true); }
      else { if (S && S.messages && S.messages[0]) { $('pasteBox').value = S.messages[0].text || ''; onPasteInput(); } S = null; show('home'); }
    });
    if (!window.BR_AI) {
      var cb = $('useAi'); cb.checked = false; cb.classList.add('hide');
      $('aiToggleWrap').replaceChildren(cb, el('span', { class: 'small muted', text: 'Offline mode (no AI key set): simpler rule-based analysis' }));
    }
    else { $('useAi').checked = lsGet('br_ai') !== '0'; $('useAi').addEventListener('change', function () { lsSet('br_ai', $('useAi').checked ? '1' : '0'); }); }
    api('GET', '/api/samples').then(function (d) {
      if (!d.ok && !d.samples) return;
      SAMPLES = d; var chips = $('sampleChips');
      d.samples.forEach(function (s) { chips.appendChild(el('button', { class: 'chip', type: 'button', text: s.title, onclick: function () { pb.value = s.text; onPasteInput(); pb.focus(); } })); });
      onboarding();
    });
    var m = /#p=(\d+)/.exec(location.hash);
    if (m) openProject(Number(m[1])); else loadRecent();
  }
  init();
})();

/* Client review page: plain language, no login, big tap targets, works on a phone. */
(function () {
  var root = document.getElementById('root');
  var token = root.getAttribute('data-token');
  var KEY = 'br_client_' + token;

  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'class') n.className = attrs[k];
      else if (k === 'text') n.textContent = attrs[k];
      else if (k.indexOf('on') === 0) n.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] !== false && attrs[k] != null) n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c != null) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return n;
  }
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { return {}; } }
  function save(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { } }

  function msg(title, body) {
    root.replaceChildren(el('div', { class: 'card done' }, [
      el('div', { class: 'tick', text: '🔗' }), el('h2', { text: title }), el('p', { class: 'muted', text: body, style: 'margin-top:8px' })]));
  }

  fetch('/api/client/' + encodeURIComponent(token)).then(function (r) { return r.json().then(function (d) { return { s: r.status, d: d }; }); })
    .then(function (x) {
      if (x.s === 410 || !x.d.ok) return msg('This link is no longer active', 'Please ask the person who sent it for a new link.');
      render(x.d);
    }).catch(function () { msg('We could not load the questions', 'Please check your internet connection and try again.'); });

  function render(d) {
    var items = d.first_round.concat(d.second_round);
    var firstCount = d.first_round.length || items.length;
    var answers = load();
    var boxes = {};
    if (!items.length) return msg('Nothing to answer right now', 'Everything important is already clear. Thank you!');
    var counter = el('div', { class: 'progressline', 'aria-live': 'polite' });
    function upd() {
      var n = Object.keys(boxes).filter(function (k) { return boxes[k].value.trim(); }).length;
      counter.textContent = n + ' answered. Start with the first ' + firstCount + '; skip anything you are unsure about.';
    }
    var list = el('div');
    var more = el('details', { style: 'margin-bottom:14px' }, [el('summary', { style: 'cursor:pointer;font-weight:700;padding:10px 0', text: 'A few more (optional, you can skip these)' })]);
    items.forEach(function (it, i) {
      var ta = el('textarea', { class: 'big-in', id: 'q' + it.req_id, 'aria-label': it.question, placeholder: 'Type your answer here' });
      ta.value = answers[it.req_id] || '';
      ta.addEventListener('input', function () { answers[it.req_id] = ta.value; save(answers); upd(); });
      boxes[it.req_id] = ta;
      var sugBox = el('div', { class: 'sug hide', 'aria-live': 'polite' });
      var help = el('button', { class: 'btn sm', type: 'button', text: "I'm not sure, help me decide", onclick: function () {
        sugBox.classList.toggle('hide');
      } });
      sugBox.appendChild(el('p', { class: 'small muted', style: 'width:100%', text: 'Suggestions only (not facts). Tap one to use it, then edit if you like:' }));
      (it.suggestions || []).forEach(function (s) {
        sugBox.appendChild(el('button', { class: 'chip', type: 'button', text: s, onclick: function () { ta.value = s; ta.dispatchEvent(new Event('input')); ta.focus(); } }));
      });
      (i < firstCount ? list : more).appendChild(el('div', { class: 'card cq' }, [
        el('h3', { text: (i + 1) + '. ' + it.question }),
        it.example ? el('div', { class: 'ex', text: it.example }) : null,
        ta, el('div', { style: 'margin-top:8px' }, [help]), sugBox]));
    });
    var err = el('div', { class: 'errbox hide', role: 'alert' });
    var send = el('button', { class: 'btn primary big', type: 'button', text: 'Send my answers', style: 'width:100%' });
    send.addEventListener('click', function () {
      var out = {};
      Object.keys(boxes).forEach(function (k) { if (boxes[k].value.trim()) out[k] = boxes[k].value.trim(); });
      if (!Object.keys(out).length) { err.textContent = 'Please answer at least one question, or tap a suggestion.'; err.classList.remove('hide'); return; }
      err.classList.add('hide'); send.disabled = true; send.textContent = 'Sending…';
      fetch('/api/client/' + encodeURIComponent(token) + '/answer', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answers: out }) })
        .then(function (r) { return r.json().then(function (j) { return { s: r.status, j: j }; }); })
        .then(function (x) {
          if (x.j.ok) { save({}); msg('Thank you!', 'Your answers were sent. You can close this page.'); root.querySelector('.tick').textContent = '✅'; return; }
          send.disabled = false; send.textContent = 'Send my answers';
          if (x.s === 410) return msg('This link is no longer active', 'Please ask the person who sent it for a new link.');
          err.textContent = (x.j.message || 'Something went wrong.') + ' Your answers are still here, so you can try again.'; err.classList.remove('hide');
        }).catch(function () {
          send.disabled = false; send.textContent = 'Send my answers';
          err.textContent = 'No internet connection. Your answers are saved on this phone, so you can try again.'; err.classList.remove('hide');
        });
    });
    root.replaceChildren(
      el('h1', { text: 'A few quick questions', style: 'font-size:26px;margin:8px 0' }),
      el('p', { class: 'muted', text: 'About: ' + d.title + '. Short answers are fine. There are no wrong answers.' }),
      counter, list, firstCount < items.length ? more : null, err, send,
      el('p', { class: 'small muted', style: 'text-align:center;margin-top:14px', text: 'Your answers go only to the person who sent you this link.' }));
    upd();
  }
})();

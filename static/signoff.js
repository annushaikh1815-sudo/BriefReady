/* Client sign-off page: plain language, no login, phone friendly. The client reads the approved brief
   (with their own words as proof) and records "I agree". This is a simple record, not a legal signature. */
(function () {
  var root = document.getElementById('root');
  var token = root.getAttribute('data-token');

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
  function when(iso) { try { return new Date(iso).toLocaleString(); } catch (e) { return iso; } }
  function msg(icon, title, body) {
    root.replaceChildren(el('div', { class: 'card done' }, [el('div', { class: 'tick', text: icon }), el('h2', { text: title }), el('p', { class: 'muted', style: 'margin-top:8px', text: body })]));
  }

  fetch('/api/signoff/' + encodeURIComponent(token)).then(function (r) { return r.json().then(function (d) { return { s: r.status, d: d }; }); })
    .then(function (x) {
      if (x.s === 410 || !x.d.ok) return msg('🔗', 'This link is no longer active', 'Please ask the person who sent it for a new link.');
      render(x.d);
    }).catch(function () { msg('⚠️', 'We could not load the brief', 'Please check your internet connection and try again.'); });

  function render(d) {
    var kids = [
      el('div', { class: 'so-head' }, [el('span', { class: 'so-badge', text: 'Version ' + d.version }), el('h1', { text: d.title }),
        el('p', { class: 'muted', text: 'Please read what was agreed. Under each point is your own message, as proof.' })])
    ];
    var sec = el('section', { class: 'card pad so-sec' }, [el('h2', { text: '✅ What we will build' })]);
    d.agreed.forEach(function (a) {
      sec.appendChild(el('div', { class: 'so-item' }, [el('b', { text: a.label + (a.value && a.value !== a.label ? ': ' + a.value : '') }),
        a.quote ? el('div', { class: 'so-quote', text: '“' + a.quote + '”' }) : null]));
    });
    if (!d.agreed.length) sec.appendChild(el('p', { class: 'muted', text: 'Nothing has been confirmed yet.' }));
    kids.push(sec);
    if (d.excluded.length) kids.push(el('section', { class: 'card pad so-sec' }, [el('h2', { text: '🚫 Not included' }), el('p', { text: d.excluded.join(', ') })]));
    if (d.open_items.length) kids.push(el('section', { class: 'card pad so-sec so-open' }, [el('h2', { text: '❓ Still to be confirmed' }),
      el('p', { class: 'muted', text: 'These are not part of this agreement yet. We will ask you about them separately.' }),
      el('ul', {}, d.open_items.map(function (x) { return el('li', { text: x }); }))]));

    var name = el('input', { class: 'big-in so-name', type: 'text', id: 'soName', placeholder: 'Type your full name', autocomplete: 'name', maxlength: '80', 'aria-label': 'Your full name' });
    var chk = el('input', { type: 'checkbox', id: 'soChk' });
    var btn = el('button', { class: 'btn primary big', type: 'button', text: 'I agree to Version ' + d.version });
    var errBox = el('div', { class: 'errbox hide', role: 'alert' });
    function sync() { btn.disabled = !(chk.checked && name.value.trim().length >= 2); }
    chk.addEventListener('change', sync); name.addEventListener('input', sync); sync();
    btn.addEventListener('click', function () {
      btn.disabled = true; btn.textContent = 'Saving…'; errBox.classList.add('hide');
      fetch('/api/signoff/' + encodeURIComponent(token) + '/agree', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name.value }) })
        .then(function (r) { return r.json(); }).then(function (o) {
          if (!o.ok) { errBox.textContent = o.message || 'Something went wrong.'; errBox.classList.remove('hide'); btn.textContent = 'I agree to Version ' + d.version; sync(); return; }
          msg('✅', 'Thank you, ' + name.value.trim().split(' ')[0] + '!', 'Your agreement to Version ' + d.version + ' is recorded. You can close this page.');
        }).catch(function () { errBox.textContent = 'Could not save. Please check your connection and try again.'; errBox.classList.remove('hide'); btn.textContent = 'I agree to Version ' + d.version; sync(); });
    });
    kids.push(el('section', { class: 'card pad so-sign' }, [
      el('h2', { text: '✍️ Your agreement' }),
      el('label', { class: 'small', for: 'soName', text: 'Your name' }), name,
      el('label', { class: 'so-check' }, [chk, el('span', { text: 'I have read this and agree it is what we will build, and that anything marked “still to be confirmed” is not yet agreed.' })]),
      errBox, btn,
      el('p', { class: 'small muted', style: 'margin-top:10px', text: 'This is a simple record of agreement for both sides, not a legal signature. Later changes need a new agreement.' })]));
    if (d.agreements.length) kids.push(el('p', { class: 'small muted', style: 'text-align:center', text: 'Already agreed to this version: ' + d.agreements.map(function (a) { return a.name + ' (' + when(a.agreed_at) + ')'; }).join(', ') }));
    root.replaceChildren.apply(root, kids);
  }
})();

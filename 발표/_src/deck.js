(function () {
  var stage = document.getElementById('stage');
  var slides = Array.prototype.slice.call(stage.querySelectorAll('.slide'));
  var N = slides.length;
  var mq = window.matchMedia('(prefers-reduced-motion: reduce)');
  var ALL = /[?&]all\b/.test(location.search);
  var maxs = slides.map(function (s) {
    var m = 0;
    s.querySelectorAll('[data-step]').forEach(function (e) { m = Math.max(m, +e.getAttribute('data-step')); });
    return m;
  });
  var idx = 0, cur = 0;
  var counter = document.getElementById('counter');

  function fit() {
    var bar = 0; // 막대는 아래쪽 여백 위에 겹친다
    var s = Math.min(window.innerWidth / 1280, (window.innerHeight - bar) / 720);
    var x = (window.innerWidth - 1280 * s) / 2, y = (window.innerHeight - 720 * s) / 2;
    stage.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + s + ')';
    stage.setAttribute('data-scale', s);
  }
  function render() {
    var full = mq.matches || ALL;
    slides.forEach(function (s, i) {
      s.setAttribute('data-state', i < idx ? 'before' : i > idx ? 'after' : 'active');
      s.setAttribute('aria-hidden', i === idx ? 'false' : 'true');
      var c = full || i < idx ? 999 : i === idx ? cur : 0;
      s.querySelectorAll('[data-step]').forEach(function (e) {
        e.classList.toggle('on', +e.getAttribute('data-step') <= c);
      });
    });
    var mx = maxs[idx];
    counter.textContent = (idx + 1) + ' / ' + N + (mx && !full ? ' · 단계 ' + cur + '/' + mx : '');
    counter.setAttribute('data-slide', idx + 1);
    counter.setAttribute('data-step', cur);
    counter.setAttribute('data-max', full ? 0 : mx);
    document.title = 'FMC 발표 — ' + (idx + 1) + ' / ' + N;
    try { history.replaceState(null, '', '#' + (idx + 1)); } catch (e) {}
    var cards = document.querySelectorAll('#grid button');
    cards.forEach(function (b, i) { b.classList.toggle('cur', i === idx); });
  }
  function go(i, step) {
    idx = Math.max(0, Math.min(N - 1, i));
    cur = step === undefined ? 0 : step;
    render();
  }
  function next() {
    var full = mq.matches || ALL;
    if (!full && cur < maxs[idx]) { cur++; render(); }
    else if (idx < N - 1) go(idx + 1, 0);
  }
  function prev() {
    var full = mq.matches || ALL;
    if (!full && cur > 0) { cur--; render(); }
    else if (idx > 0) go(idx - 1, maxs[idx - 1]);
  }
  var ov = document.getElementById('ov'), help = document.getElementById('help'), grid = document.getElementById('grid');
  slides.forEach(function (s, i) {
    var b = document.createElement('button');
    b.type = 'button';
    b.innerHTML = '<b>' + (i + 1) + ' · ' + (s.getAttribute('data-sec') || '표지') + '</b>' + s.getAttribute('data-title');
    b.addEventListener('click', function () { closeAll(); go(i, 0); });
    grid.appendChild(b);
  });
  function closeAll() { ov.hidden = true; help.hidden = true; }
  function toggleOv() { var o = ov.hidden; closeAll(); ov.hidden = !o; if (o) { var c = grid.children[idx]; if (c) c.focus(); } }
  function toggleHelp() { var o = help.hidden; closeAll(); help.hidden = !o; }

  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var k = e.key;
    if (k === 'Escape') { e.preventDefault(); if (!help.hidden) help.hidden = true; else toggleOv(); return; }
    if (k === '?') { e.preventDefault(); toggleHelp(); return; }
    if (!ov.hidden || !help.hidden) { if (k === 'Enter' || k === ' ') return; return; }
    if (k === 'ArrowRight' || k === ' ' || k === 'PageDown') { e.preventDefault(); next(); }
    else if (k === 'ArrowLeft' || k === 'PageUp') { e.preventDefault(); prev(); }
    else if (k === 'Home') { e.preventDefault(); go(0, 0); }
    else if (k === 'End') { e.preventDefault(); go(N - 1, maxs[N - 1]); }
  });
  document.getElementById('prev').addEventListener('click', prev);
  document.getElementById('next').addEventListener('click', next);
  document.getElementById('ovb').addEventListener('click', toggleOv);
  document.getElementById('hb').addEventListener('click', toggleHelp);
  help.addEventListener('click', function () { help.hidden = true; });
  window.addEventListener('resize', fit);
  if (mq.addEventListener) mq.addEventListener('change', render);
  window.__deck = { go: go, next: next, prev: prev, N: N, maxs: maxs };
  fit();
  var h = parseInt((location.hash || '').slice(1), 10);
  go(h > 0 ? h - 1 : 0, 0);
})();

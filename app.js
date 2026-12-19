(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';
  var MINUS = '\u2212';
  var NBSP = '\u00a0';
  var payload;
  try {
    payload = JSON.parse(document.getElementById('data').textContent);
  } catch (err) {
    return; // les tableaux « Voir les données » restent disponibles
  }

  /* ---------- Formatage français ---------- */
  function fmtNum(x, dec, signed) {
    var r = Number(x.toFixed(dec));
    if (r === 0) r = 0;
    var s = Math.abs(r).toFixed(dec).replace('.', ',');
    if (r < 0) return MINUS + s;
    return signed && r > 0 ? '+' + s : s;
  }
  function fmtPct(x, dec) { return fmtNum(x, dec) + NBSP + '%'; }
  function fmtPts(x, dec, signed) {
    var r = Number(x.toFixed(dec));
    return fmtNum(x, dec, signed) + NBSP + (Math.abs(r) < 2 ? 'pt' : 'pts');
  }

  /* ---------- Échelle ---------- */
  function niceStep(span, n) {
    var raw = span / n;
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var steps = [1, 2, 5, 10]; // pas « ronds » : des graduations lisibles, sans 2,5 ni 7,5
    for (var i = 0; i < steps.length; i++) {
      if (steps[i] * mag >= raw * 0.8) return steps[i] * mag;
    }
    return 10 * mag;
  }
  function round6(v) { return Math.round(v * 1e6) / 1e6; }

  function makeScale(values, target, minSpan) {
    var all = values.slice();
    if (target !== null) all.push(target);
    var lo = Math.min.apply(null, all);
    var hi = Math.max.apply(null, all);
    if (minSpan && hi - lo < minSpan) { // évite qu'une variation infime remplisse tout le graphique
      var mid = (lo + hi) / 2;
      lo = mid - minSpan / 2;
      hi = mid + minSpan / 2;
    }
    var span = hi - lo || 1;
    var pad = span * 0.15;
    var step = niceStep(span + 2 * pad, 4);
    var min = round6(Math.floor((lo - pad) / step) * step);
    var max = round6(Math.ceil((hi + pad) / step) * step);
    var ticks = [];
    for (var v = min; v <= max + step / 1000; v = round6(v + step)) ticks.push(v);
    return { min: min, max: max, ticks: ticks, step: step };
  }

  /* ---------- SVG ---------- */
  function el(name, attrs, parent, text) {
    var node = document.createElementNS(NS, name);
    for (var k in attrs) if (Object.prototype.hasOwnProperty.call(attrs, k)) node.setAttribute(k, attrs[k]);
    if (text !== undefined) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  }
  function div(cls, parent) {
    var d = document.createElement('div');
    d.className = cls;
    if (parent) parent.appendChild(d);
    return d;
  }

  function drawChart(host, ind) {
    var width = Math.max(260, Math.round(host.clientWidth));
    var height = Math.max(200, Math.round(host.clientHeight));
    host.textContent = '';

    var pts = ind.serie;
    var dec = ind.decimales;
    var obj = ind.objectif;
    var target = obj ? obj.valeur : null;
    var m = { top: 14, right: 64, bottom: 28, left: 50 };
    var pl = m.left, pr = width - m.right, pt = m.top, pb = height - m.bottom;
    var inset = 10;
    var y0 = pts[0][0], y1 = pts[pts.length - 1][0];
    var scale = makeScale(pts.map(function (p) { return p[1]; }), target, ind.etendue_min);

    function X(year) { return pl + inset + (year - y0) / (y1 - y0 || 1) * (pr - pl - 2 * inset); }
    function Y(v) { return pb - (v - scale.min) / (scale.max - scale.min) * (pb - pt); }

    var svg = el('svg', {
      viewBox: '0 0 ' + width + ' ' + height, width: width, height: height,
      role: 'img', tabindex: '0', 'aria-label': ind.aria + ' Flèches gauche et droite pour parcourir les années.'
    }, host);

    // grille et axe des ordonnées
    var tickDec = scale.step % 1 === 0 ? 0 : 1;
    scale.ticks.forEach(function (v, i) {
      var y = Y(v);
      el('line', { x1: pl, x2: pr, y1: y, y2: y, 'class': i === 0 ? 'axis-line' : 'grid-line' }, svg);
      el('text', { x: pl - 8, y: y + 4, 'text-anchor': 'end', 'class': 'tick' }, svg, fmtNum(v, tickDec) + NBSP + '%');
    });

    // axe des abscisses
    var every = (pr - pl) / pts.length < 44 ? 2 : 1;
    pts.forEach(function (p, i) {
      if (i % every !== 0 && i !== pts.length - 1) return;
      el('text', { x: X(p[0]), y: height - 8, 'text-anchor': 'middle', 'class': 'tick' }, svg, String(p[0]));
    });

    // ligne de référence : pleine largeur, étiquette nommée et chiffrée
    if (obj) {
      var ry = Y(obj.valeur);
      el('line', { x1: pl, x2: pr, y1: ry, y2: ry, 'class': 'ref-line' }, svg);
      el('text', { x: pr, y: ry - 9, 'text-anchor': 'end', 'class': 'ref-label' }, svg, obj.etiquette);
    }

    // série
    var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1); }).join(' ');
    el('path', { d: d, 'class': 'line' }, svg);

    // repère de départ (anneau) puis dernier chiffre (point plein, étiqueté)
    pts.forEach(function (p) {
      if (ind.depart !== null && p[0] === ind.depart && p[0] !== y1) {
        el('circle', { cx: X(p[0]), cy: Y(p[1]), r: 4.5, 'class': 'dot-start' }, svg);
      }
    });
    var last = pts[pts.length - 1];
    el('circle', { cx: X(last[0]), cy: Y(last[1]), r: 4.5, 'class': 'dot-end' }, svg);
    el('text', { x: X(last[0]) + 10, y: Y(last[1]) + 4, 'text-anchor': 'start', 'class': 'end-label' }, svg, fmtPct(last[1], dec));

    // couche de survol
    var cross = el('line', { y1: pt, y2: pb, 'class': 'cross', visibility: 'hidden' }, svg);
    var hover = el('circle', { r: 5, 'class': 'dot-hover', visibility: 'hidden' }, svg);
    var hit = el('rect', { x: 0, y: 0, width: width, height: pb + 4, fill: 'transparent' }, svg);

    var tip = div('tip', host);
    tip.hidden = true;
    tip.setAttribute('aria-hidden', 'true');
    var tYear = div('t-year', tip), tVal = div('t-val', tip), tNote = div('t-note', tip), tGap = div('t-gap', tip);
    var active = -1;

    function show(i) {
      i = Math.max(0, Math.min(pts.length - 1, i));
      active = i;
      var p = pts[i], x = X(p[0]), y = Y(p[1]);
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('visibility', 'visible');
      hover.setAttribute('cx', x); hover.setAttribute('cy', y); hover.setAttribute('visibility', 'visible');
      tYear.textContent = String(p[0]);
      tVal.textContent = fmtPct(p[1], dec);
      tNote.textContent = p[2] ? p[2].charAt(0).toUpperCase() + p[2].slice(1) : '';
      tNote.style.display = p[2] ? '' : 'none';
      if (obj) {
        tGap.textContent = obj.libelle_ecart + ' : ' + fmtPts(p[1] - obj.valeur, dec, true);
        tGap.style.display = '';
      } else {
        tGap.style.display = 'none';
      }
      tip.hidden = false;
      var w = tip.offsetWidth, h = tip.offsetHeight;
      var left = x + 14;
      if (left + w > width) left = x - 14 - w;
      tip.style.left = Math.max(0, left) + 'px';
      tip.style.top = Math.max(0, Math.min(pb - h, y - h / 2)) + 'px';
    }
    function hide() {
      active = -1;
      cross.setAttribute('visibility', 'hidden');
      hover.setAttribute('visibility', 'hidden');
      tip.hidden = true;
    }
    function nearest(clientX) {
      var box = svg.getBoundingClientRect();
      var px = (clientX - box.left) * (width / box.width);
      var best = 0, bestDist = Infinity;
      pts.forEach(function (p, i) {
        var dist = Math.abs(X(p[0]) - px);
        if (dist < bestDist) { bestDist = dist; best = i; }
      });
      return best;
    }

    hit.addEventListener('pointermove', function (e) { show(nearest(e.clientX)); });
    hit.addEventListener('pointerdown', function (e) { show(nearest(e.clientX)); });
    hit.addEventListener('pointerleave', function (e) { if (e.pointerType === 'mouse') hide(); });
    svg.addEventListener('focus', function () { if (active < 0) show(pts.length - 1); });
    svg.addEventListener('blur', hide);
    svg.addEventListener('keydown', function (e) {
      var key = e.key;
      if (key === 'ArrowRight' || key === 'ArrowUp') show(active < 0 ? pts.length - 1 : active + 1);
      else if (key === 'ArrowLeft' || key === 'ArrowDown') show(active < 0 ? pts.length - 1 : active - 1);
      else if (key === 'Home') show(0);
      else if (key === 'End') show(pts.length - 1);
      else if (key === 'Escape') hide();
      else return;
      e.preventDefault();
    });
  }

  /* ---------- Initialisation et redimensionnement ---------- */
  var byId = {};
  payload.indicateurs.forEach(function (ind) { byId[ind.id] = ind; });

  document.querySelectorAll('.chart[data-chart]').forEach(function (host) {
    var ind = byId[host.getAttribute('data-chart')];
    if (!ind) return;
    var lastWidth = 0;
    function render() {
      var w = Math.round(host.clientWidth);
      if (w === lastWidth || w === 0) return;
      lastWidth = w;
      drawChart(host, ind);
    }
    render();
    if (typeof ResizeObserver !== 'undefined') {
      new ResizeObserver(render).observe(host);
    } else {
      window.addEventListener('resize', render);
    }
  });
})();

/* Filtre de l'échéancier (amélioration progressive : sans JavaScript, tout reste affiché). */
(function () {
  'use strict';
  document.documentElement.classList.add('js');
  var bar = document.querySelector('.filters');
  if (!bar) return;
  var items = [].slice.call(document.querySelectorAll('.tl-item'));
  var groups = [].slice.call(document.querySelectorAll('.tl-group'));
  var todays = [].slice.call(document.querySelectorAll('.tl-today'));
  var status = document.getElementById('filter-status');
  var active = null;
  function apply() {
    var shown = 0;
    items.forEach(function (li) {
      var hide = !!active && li.getAttribute('data-state') !== active;
      li.hidden = hide;
      if (!hide) shown++;
    });
    todays.forEach(function (t) { t.hidden = !!active; });
    groups.forEach(function (g) { g.hidden = !!active && !g.querySelector('.tl-item:not([hidden])'); });
    [].forEach.call(bar.querySelectorAll('.fchip'), function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-filter') === active));
    });
    if (status) status.textContent = active ? shown + (shown > 1 ? ' engagements affichés' : ' engagement affiché') : 'Tous les engagements sont affichés';
  }
  bar.addEventListener('click', function (e) {
    var btn = e.target.closest ? e.target.closest('.fchip') : null;
    if (!btn) return;
    var f = btn.getAttribute('data-filter');
    active = active === f ? null : f;
    apply();
  });
})();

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
  // valeur selon le format de l'indicateur : pourcentage ou nombre avec unité
  function fmtVal(ind, x) {
    return ind.format.type === 'nombre'
      ? fmtNum(x, ind.decimales) + NBSP + ind.format.unite
      : fmtPct(x, ind.decimales);
  }
  function fmtGap(ind, x) {
    return ind.format.type === 'nombre'
      ? fmtNum(x, ind.decimales, true) + NBSP + ind.format.unite
      : fmtPts(x, ind.decimales, true);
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

  /* Une seule lecture de valeur à la fois dans la page. Sur écran tactile, elle disparaît
     dès qu'on fait défiler la page ou qu'on touche ailleurs. */
  var current = null;
  window.addEventListener('scroll', function () {
    if (current && current.touch) current.hide();
  }, { passive: true });
  document.addEventListener('pointerdown', function (e) {
    if (current && !current.host.contains(e.target)) current.hide();
  });

  function drawChart(host, ind) {
    var width = Math.max(260, Math.round(host.clientWidth));
    var height = Math.max(200, Math.round(host.clientHeight));
    host.textContent = '';

    var coarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
    var pts = ind.serie;
    var obj = ind.objectif;
    var isNum = ind.format.type === 'nombre';
    var target = obj ? obj.valeur : null;
    var lastPt = pts[pts.length - 1];
    var endText = fmtVal(ind, lastPt[1]);
    var m = {
      top: coarse ? 52 : 14,                       // sur tactile : bande réservée à la lecture
      right: Math.max(60, Math.ceil(endText.length * 7.2) + 16),
      bottom: 28,
      left: isNum ? 44 : 52
    };
    var pl = m.left, pr = width - m.right, pt = m.top, pb = height - m.bottom;
    var inset = 10;
    var y0 = pts[0][0], y1 = lastPt[0];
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
      el('text', { x: pl - 8, y: y + 4, 'text-anchor': 'end', 'class': 'tick' }, svg,
        fmtNum(v, tickDec) + (isNum ? '' : NBSP + '%'));
    });

    // axe des abscisses
    var every = (pr - pl) / pts.length < 44 ? 2 : 1;
    pts.forEach(function (p, i) {
      if ((pts.length - 1 - i) % every !== 0) return; // on ancre sur la dernière année, la plus importante
      el('text', { x: X(p[0]), y: height - 8, 'text-anchor': 'middle', 'class': 'tick' }, svg, String(p[0]));
    });

    // voile léger sous la courbe
    var line = pts.map(function (p, i) { return (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1); }).join(' ');
    el('path', {
      d: line + ' L' + X(lastPt[0]).toFixed(1) + ' ' + pb + ' L' + X(pts[0][0]).toFixed(1) + ' ' + pb + ' Z',
      'class': 'area'
    }, svg);

    // points d'échantillonnage de la courbe, pour éviter que les étiquettes ne la recouvrent
    var samples = [];
    for (var s = 0; s < pts.length - 1; s++) {
      var ax = X(pts[s][0]), ay = Y(pts[s][1]), bx = X(pts[s + 1][0]), by = Y(pts[s + 1][1]);
      var n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / 3));
      for (var k = 0; k <= n; k++) samples.push([ax + (bx - ax) * k / n, ay + (by - ay) * k / n]);
    }

    // ligne de référence + raccord pointillé entre le dernier point et l'objectif
    if (obj) {
      var ry = Y(obj.valeur);
      el('line', { x1: pl, x2: pr, y1: ry, y2: ry, 'class': 'ref-line' }, svg);
      var ly = Y(lastPt[1]);
      if (Math.abs(ly - ry) > 18) {
        var dir = ry > ly ? 1 : -1;
        var cx = X(lastPt[0]);
        el('line', { x1: cx, x2: cx, y1: ly + dir * 8, y2: ry - dir * 2, 'class': 'connector' }, svg);
        for (var c = ly; dir > 0 ? c <= ry : c >= ry; c += dir * 3) samples.push([cx, c]);
      }
      placeRefLabel(obj.etiquette, ry);
    }

    function placeRefLabel(text, refY) {
      var node = el('text', { 'text-anchor': 'end', 'class': 'ref-label' }, svg, text);
      var w;
      try { w = node.getBBox().width; } catch (err) { w = 0; }
      if (!w) w = text.length * 6.3;
      var cands = [
        { anchor: 'end', x: pr, dy: -8 },
        { anchor: 'end', x: pr, dy: 17 },
        { anchor: 'start', x: pl + 6, dy: -8 },
        { anchor: 'start', x: pl + 6, dy: 17 }
      ];
      var best = null;
      cands.forEach(function (cd) {
        var x0 = cd.anchor === 'end' ? cd.x - w : cd.x, x1 = x0 + w;
        var base = refY + cd.dy, top = base - 11, bottom = base + 3;
        var outside = top < pt - 2 || bottom > pb + 1;
        var hits = 0;
        samples.forEach(function (sp) {
          if (sp[0] >= x0 - 4 && sp[0] <= x1 + 4 && sp[1] >= top - 3 && sp[1] <= bottom + 3) hits++;
        });
        var score = hits + (outside ? 1000 : 0);
        if (!best || score < best.score) best = { score: score, cd: cd, base: base };
      });
      node.setAttribute('x', best.cd.x);
      node.setAttribute('y', best.base);
      node.setAttribute('text-anchor', best.cd.anchor);
    }

    // série
    el('path', { d: line, 'class': 'line' }, svg);

    // repère de départ (anneau, seulement s'il diffère du dernier chiffre) puis dernier chiffre (point plein, étiqueté)
    pts.forEach(function (p) {
      if (ind.depart !== null && p[0] === ind.depart && p[0] !== y1) {
        el('circle', { cx: X(p[0]), cy: Y(p[1]), r: 4.5, 'class': 'dot-start' }, svg);
      }
    });
    el('circle', { cx: X(lastPt[0]), cy: Y(lastPt[1]), r: 4.5, 'class': 'dot-end' }, svg);
    el('text', { x: X(lastPt[0]) + 10, y: Y(lastPt[1]) + 4, 'text-anchor': 'start', 'class': 'end-label' }, svg, endText);

    // couche de survol
    var cross = el('line', { y1: pt, y2: pb, 'class': 'cross', visibility: 'hidden' }, svg);
    var hover = el('circle', { r: 5, 'class': 'dot-hover', visibility: 'hidden' }, svg);
    var hitTop = Math.max(0, pt - 8);
    var hit = el('rect', { x: 0, y: hitTop, width: width, height: height - hitTop, fill: 'transparent' }, svg);

    var tip = div('tip', host);
    tip.hidden = true;
    tip.setAttribute('aria-hidden', 'true');
    var tYear = div('t-year', tip), tVal = div('t-val', tip), tNote = div('t-note', tip), tGap = div('t-gap', tip);
    var hint = null;
    if (coarse) {
      hint = div('hint on', host);
      hint.textContent = 'Touchez le graphique pour lire une valeur';
      hint.setAttribute('aria-hidden', 'true');
    }
    var active = -1, timer = null;
    var api = { host: host, touch: false, hide: hide };

    function show(i, how, auto) {
      i = Math.max(0, Math.min(pts.length - 1, i));
      active = i;
      var p = pts[i], x = X(p[0]), y = Y(p[1]);
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('visibility', 'visible');
      hover.setAttribute('cx', x); hover.setAttribute('cy', y); hover.setAttribute('visibility', 'visible');
      tYear.textContent = String(p[0]);
      tVal.textContent = fmtVal(ind, p[1]);
      tNote.textContent = p[2] ? p[2].charAt(0).toUpperCase() + p[2].slice(1) : '';
      tNote.style.display = p[2] ? '' : 'none';
      if (obj) {
        tGap.textContent = obj.libelle_ecart + ' : ' + fmtGap(ind, p[1] - obj.valeur);
        tGap.style.display = '';
      } else {
        tGap.style.display = 'none';
      }
      tip.className = how === 'band' ? 'tip band' : 'tip';
      tip.hidden = false;
      if (hint) hint.classList.remove('on');
      if (how === 'band') {
        tip.style.left = ''; tip.style.top = '';
      } else {
        var w = tip.offsetWidth, h = tip.offsetHeight;
        var left = x + 14;
        if (left + w > width) left = x - 14 - w;
        tip.style.left = Math.max(0, left) + 'px';
        tip.style.top = Math.max(0, Math.min(pb - h, y - h / 2)) + 'px';
      }
      if (current && current !== api) current.hide();
      current = api;
      api.touch = !!auto;
      clearTimeout(timer);
      if (auto) timer = setTimeout(hide, 5000);
    }
    function hide() {
      active = -1;
      clearTimeout(timer);
      cross.setAttribute('visibility', 'hidden');
      hover.setAttribute('visibility', 'hidden');
      tip.hidden = true;
      if (hint) hint.classList.add('on');
      if (current === api) current = null;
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

    /* Souris et stylet : lecture au survol.
       Doigt : rien ne s'affiche quand on fait défiler la page. La lecture n'apparaît que sur
       une pression brève et immobile, ou en glissant horizontalement sur le graphique ;
       elle s'affiche dans la bande au-dessus du tracé, jamais sur la courbe. */
    var gesture = null;
    hit.addEventListener('pointerdown', function (e) {
      if (e.pointerType === 'touch') {
        gesture = { x: e.clientX, y: e.clientY, t: Date.now(), scrub: false };
      } else {
        show(nearest(e.clientX), 'float', false);
      }
    });
    hit.addEventListener('pointermove', function (e) {
      if (e.pointerType !== 'touch') { show(nearest(e.clientX), 'float', false); return; }
      if (!gesture) return;
      var dx = e.clientX - gesture.x, dy = e.clientY - gesture.y;
      if (!gesture.scrub && Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy)) gesture.scrub = true;
      if (gesture.scrub) show(nearest(e.clientX), 'band', true);
    });
    hit.addEventListener('pointerup', function (e) {
      if (e.pointerType !== 'touch' || !gesture) return;
      var moved = Math.hypot(e.clientX - gesture.x, e.clientY - gesture.y);
      if (!gesture.scrub && moved < 8 && Date.now() - gesture.t < 500) show(nearest(e.clientX), 'band', true);
      gesture = null;
    });
    hit.addEventListener('pointercancel', function () { // le navigateur a pris le geste : c'est un défilement
      gesture = null;
      if (api.touch) hide();
    });
    hit.addEventListener('pointerleave', function (e) { if (e.pointerType !== 'touch') hide(); });

    /* Clavier */
    svg.addEventListener('focus', function () {
      var viaKeyboard = false;
      try { viaKeyboard = svg.matches(':focus-visible'); } catch (err) { viaKeyboard = false; }
      if (viaKeyboard && active < 0) show(pts.length - 1, coarse ? 'band' : 'float', false);
    });
    svg.addEventListener('blur', hide);
    svg.addEventListener('keydown', function (e) {
      var key = e.key, how = coarse ? 'band' : 'float';
      if (key === 'ArrowRight' || key === 'ArrowUp') show(active < 0 ? pts.length - 1 : active + 1, how, false);
      else if (key === 'ArrowLeft' || key === 'ArrowDown') show(active < 0 ? pts.length - 1 : active - 1, how, false);
      else if (key === 'Home') show(0, how, false);
      else if (key === 'End') show(pts.length - 1, how, false);
      else if (key === 'Escape') hide();
      else return;
      e.preventDefault();
    });
  }

  /* ---------- Comparaison avec les autres pays ---------- */
  function drawCompare(host, ind) {
    var cmp = ind.comparaison;
    var width = Math.max(260, Math.round(host.clientWidth));
    var height = Math.max(200, Math.round(host.clientHeight));
    host.textContent = '';

    var coarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
    var isNum = cmp.format.type === 'nombre';
    var dec = cmp.decimales;
    function cell(x) { return isNum ? fmtNum(x, dec) : fmtPct(x, dec); }
    var narrow = width < 560;                       // codes courts (BE, FR…) quand la place manque
    function nameOf(c) { return narrow ? c.court : c.nom; }
    function cls(c) { return 'c-' + c.court.toLowerCase() + (c.agrege ? ' agrege' : ''); }

    var list = cmp.pays, years = [], seen = {}, vals = [];
    list.forEach(function (c) {
      c.serie.forEach(function (p) {
        vals.push(p[1]);
        if (!seen[p[0]]) { seen[p[0]] = true; years.push(p[0]); }
      });
    });
    years.sort(function (a, b) { return a - b; });
    var y0 = years[0], y1 = years[years.length - 1];
    var longest = 0;
    list.forEach(function (c) {
      var last = c.serie[c.serie.length - 1];
      longest = Math.max(longest, (nameOf(c) + ' ' + cell(last[1])).length);
    });
    var m = { top: coarse ? 52 : 14, right: Math.ceil(longest * 6.6) + 22, bottom: 28, left: isNum ? 40 : 52 };
    var pl = m.left, pr = width - m.right, pt = m.top, pb = height - m.bottom, inset = 10;
    var scale = makeScale(vals, null, 0);
    function X(year) { return pl + inset + (year - y0) / (y1 - y0 || 1) * (pr - pl - 2 * inset); }
    function Y(v) { return pb - (v - scale.min) / (scale.max - scale.min) * (pb - pt); }

    var svg = el('svg', {
      viewBox: '0 0 ' + width + ' ' + height, width: width, height: height,
      role: 'img', tabindex: '0',
      'aria-label': 'Comparaison : ' + cmp.titre + '. Flèches gauche et droite pour parcourir les années.'
    }, host);

    var tickDec = scale.step % 1 === 0 ? 0 : 1;
    scale.ticks.forEach(function (v, i) {
      var y = Y(v);
      el('line', { x1: pl, x2: pr, y1: y, y2: y, 'class': i === 0 ? 'axis-line' : 'grid-line' }, svg);
      el('text', { x: pl - 8, y: y + 4, 'text-anchor': 'end', 'class': 'tick' }, svg,
        fmtNum(v, tickDec) + (isNum ? '' : NBSP + '%'));
    });
    var every = (pr - pl) / years.length < 44 ? 2 : 1;
    years.forEach(function (yr, i) {
      if ((years.length - 1 - i) % every !== 0) return;
      el('text', { x: X(yr), y: height - 8, 'text-anchor': 'middle', 'class': 'tick' }, svg, String(yr));
    });

    // la Belgique est dessinée en dernier, donc au-dessus des autres pays
    var order = list.slice().reverse();
    order.forEach(function (c) {
      var d = c.serie.map(function (p, i) { return (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1); }).join(' ');
      el('path', { d: d, 'class': 'cl ' + cls(c) }, svg);
    });
    order.forEach(function (c) {
      var last = c.serie[c.serie.length - 1];
      el('circle', { cx: X(last[0]), cy: Y(last[1]), r: c.court === 'BE' ? 4.5 : 3.5, 'class': 'cd ' + cls(c) }, svg);
    });

    // étiquettes directes dans la marge de droite, écartées pour ne pas se chevaucher
    var labels = list.map(function (c) {
      var last = c.serie[c.serie.length - 1];
      return { c: c, x: X(last[0]), y: Y(last[1]), ty: Y(last[1]), v: last[1] };
    }).sort(function (a, b) { return a.y - b.y; });
    var gap = 14, k;
    for (k = 1; k < labels.length; k++) {
      if (labels[k].ty - labels[k - 1].ty < gap) labels[k].ty = labels[k - 1].ty + gap;
    }
    var over = labels[labels.length - 1].ty - (pb + 2);
    if (over > 0) {
      labels[labels.length - 1].ty -= over;
      for (k = labels.length - 2; k >= 0; k--) {
        if (labels[k + 1].ty - labels[k].ty < gap) labels[k].ty = labels[k + 1].ty - gap;
      }
    }
    var lx = pr - inset + 12;
    labels.forEach(function (l) {
      if (Math.abs(l.ty - l.y) > 1.5 || l.x < lx - 14) {
        el('path', { d: 'M' + (l.x + 5) + ' ' + l.y + ' L' + (lx - 3) + ' ' + l.ty, 'class': 'leader' }, svg);
      }
      el('line', { x1: lx - 3, x2: lx + 5, y1: l.ty, y2: l.ty, 'class': 'cl ' + cls(l.c) }, svg);
      el('text', { x: lx + 9, y: l.ty + 4, 'text-anchor': 'start',
        'class': 'end-label' + (l.c.court === 'BE' ? '' : ' plain') }, svg, nameOf(l.c) + ' ' + cell(l.v));
    });

    // lecture au survol : une seule date, tous les pays
    var cross = el('line', { y1: pt, y2: pb, 'class': 'cross', visibility: 'hidden' }, svg);
    var hdots = list.map(function (c) {
      return el('circle', { r: 4, 'class': 'cd ' + cls(c), visibility: 'hidden' }, svg);
    });
    var hitTop = Math.max(0, pt - 8);
    var hit = el('rect', { x: 0, y: hitTop, width: width, height: height - hitTop, fill: 'transparent' }, svg);
    var tip = div('tip cmp-tip', host);
    tip.hidden = true;
    tip.setAttribute('aria-hidden', 'true');
    var hint = null;
    if (coarse) {
      hint = div('hint on', host);
      hint.textContent = 'Touchez le graphique pour lire une valeur';
      hint.setAttribute('aria-hidden', 'true');
    }
    var active = -1, timer = null;
    var api = { host: host, touch: false, hide: hide };

    function show(i, how, auto) {
      i = Math.max(0, Math.min(years.length - 1, i));
      active = i;
      var yr = years[i], x = X(yr), rows = [], topY = Infinity;
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('visibility', 'visible');
      list.forEach(function (c, n) {
        var p = null;
        c.serie.forEach(function (q) { if (q[0] === yr) p = q; });
        if (p) {
          hdots[n].setAttribute('cx', x); hdots[n].setAttribute('cy', Y(p[1]));
          hdots[n].setAttribute('visibility', 'visible');
          rows.push({ c: c, v: p[1] });
          topY = Math.min(topY, Y(p[1]));
        } else {
          hdots[n].setAttribute('visibility', 'hidden');
        }
      });
      rows.sort(function (a, b) { return b.v - a.v; });
      tip.textContent = '';
      div('t-year', tip).textContent = String(yr);
      var box = div('t-rows', tip);
      rows.forEach(function (r) {
        var row = div('t-row', box);
        var sw = document.createElement('span');
        sw.className = 'k k-line ' + cls(r.c);
        row.appendChild(sw);
        var nm = document.createElement('span');
        nm.className = 't-name' + (r.c.court === 'BE' ? ' be' : '');
        nm.textContent = how === 'band' ? r.c.court : r.c.nom;  // codes courts dans la bande tactile
        row.appendChild(nm);
        var vv = document.createElement('span');
        vv.className = 't-v';
        vv.textContent = cell(r.v);
        row.appendChild(vv);
      });
      tip.className = how === 'band' ? 'tip cmp-tip band' : 'tip cmp-tip';
      tip.hidden = false;
      if (hint) hint.classList.remove('on');
      if (how === 'band') {
        tip.style.left = ''; tip.style.top = '';
      } else {
        var w = tip.offsetWidth, h = tip.offsetHeight;
        var left = x + 14;
        if (left + w > pr + 4) left = x - 14 - w;
        tip.style.left = Math.max(0, left) + 'px';
        tip.style.top = Math.max(0, Math.min(pb - h, topY - h / 2)) + 'px';
      }
      if (current && current !== api) current.hide();
      current = api;
      api.touch = !!auto;
      clearTimeout(timer);
      if (auto) timer = setTimeout(hide, 5000);
    }
    function hide() {
      active = -1;
      clearTimeout(timer);
      cross.setAttribute('visibility', 'hidden');
      hdots.forEach(function (d) { d.setAttribute('visibility', 'hidden'); });
      tip.hidden = true;
      if (hint) hint.classList.add('on');
      if (current === api) current = null;
    }
    function nearest(clientX) {
      var b = svg.getBoundingClientRect();
      var px = (clientX - b.left) * (width / b.width);
      var best = 0, bestDist = Infinity;
      years.forEach(function (yr, i) {
        var dist = Math.abs(X(yr) - px);
        if (dist < bestDist) { bestDist = dist; best = i; }
      });
      return best;
    }

    // mêmes gestes que le graphique principal : survol à la souris ; au doigt, pression brève ou glissement horizontal
    var gesture = null;
    hit.addEventListener('pointerdown', function (e) {
      if (e.pointerType === 'touch') gesture = { x: e.clientX, y: e.clientY, t: Date.now(), scrub: false };
      else show(nearest(e.clientX), 'float', false);
    });
    hit.addEventListener('pointermove', function (e) {
      if (e.pointerType !== 'touch') { show(nearest(e.clientX), 'float', false); return; }
      if (!gesture) return;
      var dx = e.clientX - gesture.x, dy = e.clientY - gesture.y;
      if (!gesture.scrub && Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy)) gesture.scrub = true;
      if (gesture.scrub) show(nearest(e.clientX), 'band', true);
    });
    hit.addEventListener('pointerup', function (e) {
      if (e.pointerType !== 'touch' || !gesture) return;
      var moved = Math.hypot(e.clientX - gesture.x, e.clientY - gesture.y);
      if (!gesture.scrub && moved < 8 && Date.now() - gesture.t < 500) show(nearest(e.clientX), 'band', true);
      gesture = null;
    });
    hit.addEventListener('pointercancel', function () { gesture = null; if (api.touch) hide(); });
    hit.addEventListener('pointerleave', function (e) { if (e.pointerType !== 'touch') hide(); });
    svg.addEventListener('focus', function () {
      var viaKeyboard = false;
      try { viaKeyboard = svg.matches(':focus-visible'); } catch (err) { viaKeyboard = false; }
      if (viaKeyboard && active < 0) show(years.length - 1, coarse ? 'band' : 'float', false);
    });
    svg.addEventListener('blur', hide);
    svg.addEventListener('keydown', function (e) {
      var key = e.key, how = coarse ? 'band' : 'float';
      if (key === 'ArrowRight' || key === 'ArrowUp') show(active < 0 ? years.length - 1 : active + 1, how, false);
      else if (key === 'ArrowLeft' || key === 'ArrowDown') show(active < 0 ? years.length - 1 : active - 1, how, false);
      else if (key === 'Home') show(0, how, false);
      else if (key === 'End') show(years.length - 1, how, false);
      else if (key === 'Escape') hide();
      else return;
      e.preventDefault();
    });
  }

  /* ---------- Initialisation et redimensionnement ---------- */
  var byId = {};
  payload.indicateurs.forEach(function (ind) { byId[ind.id] = ind; });

  function mount(selector, attr, draw, needs) {
    document.querySelectorAll(selector).forEach(function (host) {
      var ind = byId[host.getAttribute(attr)];
      if (!ind || (needs && !ind[needs])) return;
      var lastWidth = 0;
      function render() {
        var w = Math.round(host.clientWidth);
        if (w === lastWidth || w === 0) return;
        lastWidth = w;
        draw(host, ind);
      }
      render();
      if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(render).observe(host);
      } else {
        window.addEventListener('resize', render);
      }
    });
  }
  mount('.chart[data-chart]', 'data-chart', drawChart);
  mount('.chart[data-compare]', 'data-compare', drawCompare, 'comparaison');
})();

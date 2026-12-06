// Full-Canvas 1080x1920 Stage + Topic-Specific Custom Canvas 2D Host (v7)
const TPL_PAL = {
  gold: [255, 214, 0],
  white: [255, 255, 255],
  gray: [155, 165, 185],
  steel: [195, 205, 220],
  navy: [11, 17, 36],
  card: [20, 29, 58],
  green: [74, 214, 118],
  red: [242, 82, 74],
  cyan: [72, 220, 245],
  orange: [255, 148, 52],
  blue: [64, 156, 255],
};

function _hexToRgb(hex, fallback) {
  if (!hex || typeof hex !== 'string') return fallback;
  const h = hex.replace('#', '').trim();
  if (h.length === 3) {
    return [parseInt(h[0]+h[0],16), parseInt(h[1]+h[1],16), parseInt(h[2]+h[2],16)];
  }
  if (h.length === 6) {
    const n = parseInt(h, 16);
    if (!Number.isNaN(n)) return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  return fallback;
}

function _fitLab(g, txt, x, y, maxSize, maxW, col, alpha = 1) {
  if (!txt) return;
  const s = String(txt).toUpperCase();
  let fz = maxSize;
  g.save();
  g.font = `700 ${fz}px Pop, sans-serif`;
  while (g.measureText(s).width > maxW && fz > 18) {
    fz -= 2;
    g.font = `700 ${fz}px Pop, sans-serif`;
  }
  g.restore();
  lab(g, s, x, y, fz, col, alpha);
}

// --- DOMAIN-NEUTRAL ENGINEERING & PHYSICS PRIMITIVES ---
function drawTank(g, x, y, w, h, fill01, fillCol = TPL_PAL.blue, strokeCol = TPL_PAL.steel, label = '') {
  const f = Math.max(0, Math.min(1, fill01));
  g.save();
  g.fillStyle = 'rgba(12, 20, 42, 0.88)';
  g.beginPath();
  g.roundRect(x, y, w, h, 20);
  g.fill();

  if (f > 0.01) {
    const fh = (h - 12) * f;
    const fy = y + h - 6 - fh;
    g.save();
    g.beginPath();
    g.roundRect(x + 6, y + 6, w - 12, h - 12, 14);
    g.clip();
    g.fillStyle = _c(fillCol, 0.78);
    g.fillRect(x + 6, fy, w - 12, fh);
    line(g, [x + 6, fy], [x + w - 6, fy], TPL_PAL.white, 3);
    g.restore();
  }

  g.lineWidth = 5;
  g.strokeStyle = _c(strokeCol, 0.95);
  g.beginPath();
  g.roundRect(x, y, w, h, 20);
  g.stroke();

  if (label) {
    _fitLab(g, label, x + w / 2, y + h + 30, 24, w + 40, strokeCol, 1);
  }
  g.restore();
}

function drawBubbles(g, x, y, w, h, tl, count = 10, col = TPL_PAL.cyan) {
  g.save();
  for (let k = 0; k < count; k++) {
    const bx = x + ((k * 73 + 29) % Math.max(20, w));
    const prog = ((tl * (0.45 + (k % 4) * 0.12) + k * 0.19) % 1);
    const by = y + h - prog * h;
    const r = 6 + (k % 4) * 4;
    g.strokeStyle = _c(col, 0.85 * (1 - prog * 0.5));
    g.lineWidth = 3;
    g.beginPath();
    g.arc(bx, by, r, 0, Math.PI * 2);
    g.stroke();
  }
  g.restore();
}

function drawValve(g, cx, cy, r, open01, col = TPL_PAL.gold) {
  const o = Math.max(0, Math.min(1, open01));
  g.save();
  disc(g, cx, cy, r, [22, 32, 62]);
  g.lineWidth = 5;
  g.strokeStyle = _c(col, 0.95);
  g.beginPath();
  g.arc(cx, cy, r, 0, Math.PI * 2);
  g.stroke();
  g.translate(cx, cy);
  g.rotate((1 - o) * (Math.PI / 2));
  line(g, [-r * 0.78, 0], [r * 0.78, 0], o > 0.5 ? TPL_PAL.green : TPL_PAL.red, 10);
  g.restore();
}

function _tplCard(g, x, y, w, h, r, strokeCol, lw = 4, fill = 'rgba(16, 24, 48, 0.88)') {
  g.save();
  g.shadowColor = 'rgba(0,0,0,0.48)';
  g.shadowBlur = 26;
  g.shadowOffsetY = 10;
  g.fillStyle = fill;
  g.beginPath();
  g.roundRect(x, y, w, h, r);
  g.fill();
  g.shadowColor = 'transparent';
  if (strokeCol) {
    g.lineWidth = lw;
    g.strokeStyle = _c(strokeCol, 0.92);
    g.stroke();
  }
  g.restore();
}

function _tplBadge(g, text, cx, cy, col, alpha = 1, scale = 1) {
  if (!text || alpha <= 0.02) return;
  const txt = String(text).toUpperCase().trim();
  g.save();
  g.globalAlpha *= alpha;
  g.translate(cx, cy);
  g.scale(scale, scale);
  let fz = 28;
  g.font = `700 ${fz}px Pop, sans-serif`;
  while (g.measureText(txt).width > 330 && fz > 20) {
    fz -= 2;
    g.font = `700 ${fz}px Pop, sans-serif`;
  }
  const tw = g.measureText(txt).width;
  const w = Math.max(170, tw + 52);
  const h = 58;
  g.shadowColor = 'rgba(0,0,0,0.5)';
  g.shadowBlur = 16;
  g.shadowOffsetY = 6;
  g.fillStyle = 'rgba(10, 15, 32, 0.94)';
  g.beginPath();
  g.roundRect(-w / 2, -h / 2, w, h, 29);
  g.fill();
  g.shadowColor = 'transparent';
  g.lineWidth = 4;
  g.strokeStyle = _c(col, 0.95);
  g.stroke();
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillStyle = _c(col, 1);
  g.fillText(txt, 0, 2);
  g.restore();
}

function _tplHeader(g, bigText, acc, alpha) {
  if (!bigText || alpha <= 0.02) return;
  const words = String(bigText).trim().toUpperCase().split(/\s+/);
  let l1 = '', l2 = '';
  if (words.length <= 2) {
    l1 = words.join(' ');
  } else {
    const mid = Math.ceil(words.length / 2);
    l1 = words.slice(0, mid).join(' ');
    l2 = words.slice(mid).join(' ');
  }
  g.save();
  g.globalAlpha *= alpha;
  if (l2) {
    _fitLab(g, l1, 540, 255, 54, 940, TPL_PAL.white, 1);
    _fitLab(g, l2, 540, 325, 50, 940, acc, 1);
  } else {
    _fitLab(g, l1, 540, 288, 58, 940, acc, 1);
  }
  g.restore();
}

function _tplLabels(g, labels, acc, tl, trigT, yTop = 412) {
  const arr = (labels || []).filter(Boolean).slice(0, 3);
  if (!arr.length) return;
  const slots = [
    [245, yTop, TPL_PAL.cyan],
    [835, yTop, acc],
    [540, 1218, TPL_PAL.green],
  ];
  arr.forEach((txt, idx) => {
    const delay = idx === 2 ? Math.max(0.45, trigT) : 0.2 + idx * 0.22;
    const u = _s((tl - delay) / 0.32);
    if (u > 0.01) {
      const sc = 0.85 + 0.15 * u;
      _tplBadge(g, txt, slots[idx][0], slots[idx][1], slots[idx][2], u, sc);
    }
  });
}

function _tplHeroBg(g, acc) {
  g.save();
  const gr = g.createRadialGradient(540, 825, 40, 540, 825, 460);
  gr.addColorStop(0, _c(acc, 0.16));
  gr.addColorStop(0.6, _c(acc, 0.04));
  gr.addColorStop(1, _c(acc, 0));
  g.fillStyle = gr;
  g.fillRect(40, 450, 1000, 750);

  g.strokeStyle = 'rgba(255,255,255,0.04)';
  g.lineWidth = 2;
  for (let x = 120; x <= 960; x += 120) {
    g.beginPath(); g.moveTo(x, 460); g.lineTo(x, 1180); g.stroke();
  }
  for (let y = 500; y <= 1140; y += 120) {
    g.beginPath(); g.moveTo(80, y); g.lineTo(1000, y); g.stroke();
  }
  g.restore();
}

// Neutral fallback templates (NO domain-specific ATM assets)
const TEMPLATES = {
  neutral_flow(g, tl, dur, tpl, acc, trig) {
    const hit = _s((tl - trig) / 0.35);
    line(g, [210, 800], [870, 800], [65, 78, 112], 18);
    const prog = Math.min(1, _s(tl / Math.max(0.9, trig + 0.4)));
    line(g, [210, 800], [210 + 660 * prog, 800], mixc(TPL_PAL.cyan, TPL_PAL.green, hit), 12);
    const px = 210 + 660 * ((tl * 0.4) % 1);
    disc(g, px, 800, 22, hit > 0.5 ? TPL_PAL.green : acc);
    [210, 540, 870].forEach((nx, idx) => {
      _tplCard(g, nx - 86, 714, 172, 172, 32, idx === 1 ? acc : TPL_PAL.cyan, 5);
      drawGear(g, nx, 800, 42, 10, tl * (idx % 2 === 0 ? 2.2 : -2.2), idx === 1 ? acc : TPL_PAL.steel);
    });
  },
  cta_question(g, tl, dur, tpl, acc, trig) {
    const pop = _s((tl - Math.min(trig, dur * 0.4)) / 0.35);
    const pulse = 1 + 0.03 * Math.sin(tl * 5);
    _tplCard(g, 120, 505, 840, 590, 44, acc, 7);
    g.save();
    g.translate(540, 650);
    g.scale(pulse, pulse);
    disc(g, 0, 0, 74, acc);
    lab(g, '?', 0, 4, 84, TPL_PAL.navy, 1);
    g.restore();
    _fitLab(g, tpl.big_text || 'BAGAIMANA PENDAPATMU?', 540, 795, 36, 760, TPL_PAL.white, 1);
    _fitLab(g, 'TULIS PENGALAMANMU DI BAWAH', 540, 868, 28, 760, TPL_PAL.cyan, 1);
    if (pop > 0.05) {
      _tplBadge(g, 'TULIS DI KOMENTAR', 540, 1005, TPL_PAL.green, pop, 0.92 + 0.08 * pop);
    }
  },
};

window.renderFullCanvasTemplate = function (g, i, t, D) {
  const s = D.scenes[i];
  if (!s || !s.tpl) return;
  const tpl = s.tpl;
  const tl = Math.max(0, t - s.start);
  const dur = Math.max(0.5, s.end - s.start);
  const enter = _s(tl / 0.3);
  const exit = _s((dur - tl) / 0.25);
  const alpha = enter * exit;
  if (alpha <= 0.01) return;

  const acc = _hexToRgb(tpl.warna_aksen, D.accent || TPL_PAL.gold);
  const zoom = 1 + 0.04 * Math.min(1, tl / dur);
  const slideY = (1 - enter) * 26;
  const rawTrig = Number(tpl.trig_t || dur * 0.4);
  const trig = Math.max(0.35, Math.min(dur * 0.45, rawTrig));

  g.save();
  g.globalAlpha *= alpha;

  if (i > 0) {
    _tplHeader(g, tpl.big_text, acc, enter);
  }

  const stageCy = i === 0 ? 855 : 815;
  g.save();
  g.translate(540, stageCy + slideY);
  g.scale(zoom, zoom);
  g.translate(-540, -810);

  _tplHeroBg(g, acc);

  if (tpl.custom_fn && typeof ANIMS !== 'undefined' && typeof ANIMS[tpl.custom_fn] === 'function') {
    g.save();
    ANIMS[tpl.custom_fn](g, tl, dur, trig);
    g.restore();
  } else {
    const fn = TEMPLATES[tpl.pola_visual] || TEMPLATES.neutral_flow;
    fn(g, tl, dur, tpl, acc, trig);
  }

  g.restore();

  _tplLabels(g, tpl.labels, acc, tl, trig, i === 0 ? 450 : 412);

  g.restore();
};

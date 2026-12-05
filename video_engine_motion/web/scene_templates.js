// Katalog 11 Pola Visual Full-Canvas 1080x1920 (v6 ? Physical Action & Mute-Test Ready)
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
  blue: [86, 174, 255],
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

function _tplLabels(g, labels, acc, tl, trigT, yTop = 415) {
  const arr = (labels || []).filter(Boolean).slice(0, 3);
  if (!arr.length) return;
  const slots = [
    [245, yTop, TPL_PAL.cyan],
    [835, yTop, acc],
    [540, 1215, TPL_PAL.green],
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
  gr.addColorStop(0, _c(acc, 0.18));
  gr.addColorStop(0.6, _c(acc, 0.05));
  gr.addColorStop(1, _c(acc, 0));
  g.fillStyle = gr;
  g.fillRect(40, 460, 1000, 740);

  g.strokeStyle = 'rgba(255,255,255,0.045)';
  g.lineWidth = 2;
  for (let x = 120; x <= 960; x += 120) {
    g.beginPath(); g.moveTo(x, 470); g.lineTo(x, 1170); g.stroke();
  }
  for (let y = 500; y <= 1140; y += 120) {
    g.beginPath(); g.moveTo(80, y); g.lineTo(1000, y); g.stroke();
  }
  g.restore();
}

const TEMPLATES = {
  // 1. PIPELINE: A -> B -> C dengan paket/lembar bergerak melewati 3 tahap fisik
  pipeline(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const hit = _s((tl - trig) / 0.35);
    const nodes = [
      { x: 210, title: p.step1 || 'TAHAP 1', col: TPL_PAL.cyan },
      { x: 540, title: p.step2 || 'PROSES', col: acc },
      { x: 870, title: p.step3 || 'HASIL', col: hit > 0.5 ? TPL_PAL.green : TPL_PAL.steel },
    ];
    line(g, [210, 795], [870, 795], [65, 78, 112], 18);
    const prog = Math.min(1, _s(tl / Math.max(0.9, trig + 0.4)));
    line(g, [210, 795], [210 + 660 * prog, 795], mixc(TPL_PAL.cyan, TPL_PAL.green, hit), 12);

    const pktX = 210 + 660 * ((tl * 0.38) % 1);
    drawBanknote(g, pktX, 795, 104, 50, 0, false);

    nodes.forEach((nd, idx) => {
      const on = prog >= idx * 0.45;
      const r = idx === 1 ? 106 : 90;
      _tplCard(g, nd.x - r, 795 - r, r * 2, r * 2, 34, on ? nd.col : TPL_PAL.gray, on ? 6 : 3);
      if (idx === 1) {
        drawRoller(g, nd.x, 780, 44, tl * 3.0);
      } else if (idx === 0) {
        drawBox(g, nd.x - 36, 750, 72, 54, 10, '#1e2c52', TPL_PAL.cyan, 4);
      } else {
        disc(g, nd.x, 777, 34, hit > 0.5 ? TPL_PAL.green : [48, 60, 92]);
        lab(g, hit > 0.5 ? 'OK' : '...', nd.x, 779, 28, TPL_PAL.navy, 1);
      }
      _fitLab(g, nd.title, nd.x, 925, 25, 220, on ? TPL_PAL.white : TPL_PAL.gray, 1);
    });

    if (hit > 0.05) {
      _tplBadge(g, p.done_text || 'TERVERIFIKASI OTOMATIS', 540, 1065, TPL_PAL.green, hit, 0.92 + 0.08 * hit);
    }
  },

  // 2. PERBANDINGAN_NORMAL_VS_GAGAL (khusus konflik normal vs salah/gagal)
  perbandingan_normal_vs_gagal(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const alert = _s((tl - trig) / 0.35);
    const pulse = 0.5 + 0.5 * Math.sin(tl * 7);

    _tplCard(g, 70, 520, 440, 560, 36, TPL_PAL.green, 5);
    _fitLab(g, p.left_title || 'NORMAL', 290, 585, 32, 380, TPL_PAL.green, 1);
    drawBanknote(g, 290, 770, 220, 106, Math.sin(tl * 2) * 0.04, false);
    disc(g, 290, 955, 42, TPL_PAL.green);
    lab(g, '?', 290, 958, 44, TPL_PAL.navy, 1);
    _fitLab(g, p.left_sub || '1 LEMBAR LOLOS', 290, 1032, 25, 385, TPL_PAL.white, 0.95);

    const rightScale = 1 + 0.035 * alert * pulse;
    g.save();
    g.translate(790, 800);
    g.scale(rightScale, rightScale);
    _tplCard(g, -220, -280, 440, 560, 36, TPL_PAL.red, alert > 0.2 ? 8 : 4);
    _fitLab(g, p.right_title || 'MASALAH', 0, -215, 32, 380, TPL_PAL.red, 1);
    drawBanknote(g, 0, -30, 220, 106, -0.05, true);
    disc(g, 0, 155, 42, TPL_PAL.red);
    lab(g, '?', 0, 158, 42, TPL_PAL.white, 1);
    _fitLab(g, p.right_sub || 'MENEMPEL DOBEL', 0, 232, 25, 385, TPL_PAL.gold, 1);
    g.restore();
  },

  // 3. PERBANDINGAN_NETRAL (dua komponen/kaset terpisah yang sama-sama valid, TANPA tanda silang merah)
  perbandingan_netral(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const pop = _s((tl - trig) / 0.35);

    _tplCard(g, 70, 520, 440, 560, 36, TPL_PAL.cyan, 5);
    _fitLab(g, p.left_title || 'KASET A', 290, 585, 32, 380, TPL_PAL.cyan, 1);
    drawBanknote(g, 290, 755, 210, 96, -0.03, false);
    drawBanknote(g, 290, 775, 210, 96, 0.02, false);
    _tplBadge(g, p.left_sub || 'SATU PECAHAN', 290, 985, TPL_PAL.cyan, 1, 0.9);

    _tplCard(g, 570, 520, 440, 560, 36, acc, 5 + 3 * pop);
    _fitLab(g, p.right_title || 'KASET B', 790, 585, 32, 380, acc, 1);
    drawBanknote(g, 790, 755, 210, 96, 0.03, false);
    drawBanknote(g, 790, 775, 210, 96, -0.02, false);
    _tplBadge(g, p.right_sub || 'TERPISAH RAPI', 790, 985, acc, 1, 0.9 + 0.06 * pop);
  },

  // 4. PENAMPANG_MESIN: Potongan transparan mesin utuh dengan komponen internal bergerak
  penampang_mesin(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const active = _s((tl - trig) / 0.35);

    // Outer ATM/machine silhouette
    _tplCard(g, 140, 490, 800, 620, 44, acc, 6, 'rgba(13, 20, 42, 0.94)');
    _fitLab(g, p.outer_label || 'BAGIAN DALAM MESIN', 540, 545, 28, 680, acc, 1);

    // Cassette stack on left
    drawBox(g, 195, 620, 190, 290, 18, '#1a274c', TPL_PAL.cyan, 4);
    for (let k = 0; k < 5; k++) {
      drawBanknote(g, 290, 675 + k * 42, 140, 32, 0, false);
    }
    _fitLab(g, 'KASET', 290, 945, 24, 180, TPL_PAL.cyan, 1);

    // Feed rollers + banknote sliding through sensor beam
    const spin = tl * (3.5 + 2.5 * active);
    drawRoller(g, 485, 710, 46, spin);
    drawRoller(g, 485, 825, 46, -spin);
    const noteX = 370 + ((tl * 260) % 450);
    drawBanknote(g, noteX, 768, 130, 62, 0, false);

    // Optical sensor gate on right
    drawSensorBeam(g, 675, 630, 900, active > 0.5 ? TPL_PAL.green : TPL_PAL.cyan, 0.85);
    drawChip(g, 795, 768, 120, 92, 'SENSOR', active > 0.5 ? TPL_PAL.green : acc);
    _fitLab(g, p.inner_label || 'KONTROL PRESISI', 680, 945, 24, 340, TPL_PAL.white, 1);

    if (active > 0.05) {
      _tplBadge(g, p.done_text || 'TERDETEKSI AKURAT', 540, 1045, TPL_PAL.green, active, 0.92 + 0.08 * active);
    }
  },

  // 5. COUNTER: Lembar fisik benar-benar melintas melewati laser setiap kali angka naik
  counter(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const target = Math.max(2, Math.min(10, parseInt(p.target || 5, 10) || 5));
    const unit = p.unit || 'LEMBAR';
    const span = Math.max(1.1, trig + 0.45);
    const prog = Math.min(0.999, Math.max(0, tl / span));
    const cur = Math.min(target, Math.floor(prog * target) + 1);
    const subFrac = (prog * target) % 1;
    const done = _s((tl - span + 0.1) / 0.32);

    _tplCard(g, 140, 505, 800, 575, 44, done > 0.5 ? TPL_PAL.green : acc, 7);
    _fitLab(g, p.counter_label || 'PENGHITUNG PRESISI', 540, 565, 28, 680, TPL_PAL.gray, 1);

    // Top half: physical banknotes passing through optical laser counter
    drawBox(g, 200, 605, 680, 155, 22, '#0c1329', TPL_PAL.steel, 3);
    drawSensorBeam(g, 540, 612, 752, done > 0.5 ? TPL_PAL.green : TPL_PAL.cyan, 0.9);
    const passX = done > 0.8 ? 720 : 280 + subFrac * 480;
    drawBanknote(g, passX, 682, 136, 64, 0, false);

    // Bottom half: live counter readout
    lab(g, `${cur} / ${target}`, 540, 855, 106, done > 0.5 ? TPL_PAL.green : TPL_PAL.white, 1);
    _fitLab(g, unit, 540, 945, 28, 560, acc, 1);

    const dotSpan = Math.min(540, target * 75);
    for (let k = 0; k < target; k++) {
      const dx = 540 - dotSpan / 2 + (target > 1 ? (k * dotSpan) / (target - 1) : 0);
      const active = k < cur;
      disc(g, dx, 1012, active ? 16 : 12, active ? (done > 0.5 ? TPL_PAL.green : acc) : [55, 68, 102]);
    }

    if (done > 0.05) {
      _tplBadge(g, p.done_text || '? JUMLAH COCOK', 540, 1125, TPL_PAL.green, done, 0.9 + 0.1 * done);
    }
  },

  // 6. GAUGE_SENSOR: Lembar melintas di sinar sensor & jarum melonjak saat terdeteksi
  gauge_sensor(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const spike = _s((tl - trig) / 0.32);
    const isDanger = String(p.alert_state || 'danger').toLowerCase() !== 'safe';

    _tplCard(g, 130, 500, 820, 590, 44, spike > 0.5 ? (isDanger ? TPL_PAL.red : TPL_PAL.green) : acc, 6);

    const cx = 540, cy = 815, R = 215;
    const zones = [
      [Math.PI, Math.PI * 1.38, TPL_PAL.green],
      [Math.PI * 1.38, Math.PI * 1.68, TPL_PAL.gold],
      [Math.PI * 1.68, Math.PI * 2.0, TPL_PAL.red],
    ];
    zones.forEach(([a0, a1, col]) => {
      g.save();
      g.beginPath();
      g.arc(cx, cy, R, a0, a1);
      g.strokeStyle = _c(col, 0.92);
      g.lineWidth = 34;
      g.lineCap = 'butt';
      g.stroke();
      g.restore();
    });

    const baseAng = Math.PI * 1.2 + 0.04 * Math.sin(tl * 5);
    const targetAng = isDanger ? Math.PI * 1.85 : Math.PI * 1.16;
    const ang = baseAng + (targetAng - baseAng) * spike;
    g.save();
    g.translate(cx, cy);
    g.rotate(ang);
    line(g, [-20, 0], [R - 22, 0], TPL_PAL.white, 12);
    g.restore();
    disc(g, cx, cy, 28, acc);
    disc(g, cx, cy, 12, TPL_PAL.navy);

    // Moving banknote entering sensor beam
    const noteX = 320 + Math.min(220, (tl / Math.max(0.4, trig)) * 220);
    drawSensorBeam(g, 540, 860, 1005, spike > 0.5 && isDanger ? TPL_PAL.red : TPL_PAL.cyan, 0.85);
    drawBanknote(g, noteX, 938, 195, 78, 0, spike > 0.45 && isDanger);

    const statusTxt = spike > 0.5
      ? (p.alert_text || (isDanger ? 'TERLALU TEBAL!' : 'UKURAN NORMAL'))
      : (p.scan_text || 'MEMINDAI...');
    _fitLab(g, statusTxt, 540, 1040, 32, 720, spike > 0.5 ? (isDanger ? TPL_PAL.red : TPL_PAL.green) : TPL_PAL.cyan, 1);
  },

  // 7. GERBANG_BERCABANG: Flap pengarah jalur LOLOS vs REJECT
  gerbang_bercabang(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const divert = _s((tl - trig) / 0.32);

    pipeBody(g, 90, 490, 815, 76, '#1c2749');
    g.save();
    g.strokeStyle = _c(TPL_PAL.green, 0.85);
    g.lineWidth = 54;
    g.lineCap = 'round';
    g.beginPath(); g.moveTo(490, 815); g.lineTo(835, 635); g.stroke();
    g.restore();

    g.save();
    g.strokeStyle = _c(TPL_PAL.red, 0.88);
    g.lineWidth = 54;
    g.lineCap = 'round';
    g.beginPath(); g.moveTo(490, 815); g.lineTo(835, 995); g.stroke();
    g.restore();

    const flapAng = -0.46 + 0.92 * divert;
    g.save();
    g.translate(490, 815);
    g.rotate(flapAng);
    drawBox(g, -10, -14, 155, 28, 12, '#ffd600', TPL_PAL.white, 3);
    g.restore();
    disc(g, 490, 815, 24, TPL_PAL.steel);

    const u = (tl * 0.55) % 1;
    let ix, iy;
    if (u < 0.42) {
      ix = 130 + (360 * u) / 0.42;
      iy = 815;
    } else {
      const v = (u - 0.42) / 0.58;
      ix = 490 + 325 * v;
      iy = divert > 0.45 ? 815 + 175 * v : 815 - 175 * v;
    }
    drawBanknote(g, ix, iy, 118, 56, divert > 0.45 && u > 0.42 ? 0.35 : -0.15, divert > 0.45);

    _tplBadge(g, p.top_branch || 'JALUR KELUAR', 835, 565, TPL_PAL.green, 1, 0.95);
    _tplBadge(g, p.bottom_branch || 'KOTAK REJECT', 835, 1075, TPL_PAL.red, 1, 0.95 + 0.08 * divert);
  },

  // 8. BEFORE_AFTER
  before_after(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const after = _s((tl - trig) / 0.4);

    _tplCard(g, 110, 515, 860, 255, 34, TPL_PAL.gray, 4);
    _fitLab(g, p.before_label || 'KONDISI AWAL', 285, 568, 26, 320, TPL_PAL.gray, 1);
    _fitLab(g, p.before_text || 'RISIKO SALAH HITUNG', 540, 665, 36, 780, TPL_PAL.white, 1);

    drawArrow(g, 540, 785, 540, 855, acc, 10);

    _tplCard(g, 110, 870, 860, 265, 34, after > 0.4 ? TPL_PAL.green : acc, 6);
    _fitLab(g, p.after_label || 'HASIL SISTEM', 285, 923, 26, 320, TPL_PAL.green, 1);
    _fitLab(g, p.after_text || 'TERKENDALI OTOMATIS', 540, 1025, 38, 780, after > 0.4 ? TPL_PAL.green : acc, 1);
  },

  // 9. ZOOM_DALAM
  zoom_dalam(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const active = _s((tl - trig) / 0.35);

    _tplCard(g, 85, 620, 275, 360, 32, TPL_PAL.steel, 4);
    _fitLab(g, p.outer_label || 'MESIN', 222, 935, 26, 230, TPL_PAL.steel, 1);
    drawBox(g, 140, 675, 165, 190, 18, '#131b36', acc, 3);

    g.save();
    g.strokeStyle = _c(acc, 0.45);
    g.lineWidth = 4;
    g.setLineDash([12, 10]);
    g.beginPath(); g.moveTo(305, 675); g.lineTo(665, 545); g.stroke();
    g.beginPath(); g.moveTo(305, 865); g.lineTo(665, 1055); g.stroke();
    g.restore();

    const cx = 695, cy = 800, R = 258;
    g.save();
    shadowOn(g, 28, 10);
    disc(g, cx, cy, R, [14, 21, 44]);
    shadowOff(g);
    g.lineWidth = 10;
    g.strokeStyle = _c(acc, 0.95);
    g.beginPath(); g.arc(cx, cy, R, 0, Math.PI * 2); g.stroke();
    g.restore();

    const spin = tl * (3.2 + 2.5 * active);
    drawRoller(g, cx - 75, cy - 68, 54, spin);
    drawRoller(g, cx - 75, cy + 68, 54, -spin);
    const nx = cx - 145 + ((tl * 230) % 290);
    drawBanknote(g, nx, cy, 145, 70, 0, false);
    drawSensorBeam(g, cx + 85, cy - 115, cy + 115, active > 0.5 ? TPL_PAL.green : TPL_PAL.cyan, 0.85);
    _fitLab(g, p.inner_label || 'ROLLER & SENSOR', cx, cy + 178, 24, 330, TPL_PAL.white, 1);
  },

  // 10. TIMER
  timer(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const done = _s((tl - trig) / 0.35);
    const prog = Math.min(1, tl / Math.max(0.9, trig));

    const cx = 540, cy = 770, R = 210;
    _tplCard(g, 190, 495, 700, 620, 44, done > 0.5 ? TPL_PAL.green : acc, 6);

    g.save();
    g.lineWidth = 22;
    g.strokeStyle = 'rgba(255,255,255,0.12)';
    g.beginPath(); g.arc(cx, cy, R, 0, Math.PI * 2); g.stroke();

    g.strokeStyle = _c(done > 0.5 ? TPL_PAL.green : acc, 0.95);
    g.lineCap = 'round';
    g.beginPath();
    g.arc(cx, cy, R, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * prog);
    g.stroke();
    g.restore();

    const secs = Math.max(0, Math.ceil((1 - prog) * (parseInt(p.seconds || 5, 10) || 5)));
    lab(g, done > 0.5 ? 'AMAN' : `${secs} DETIK`, cx, cy, 66, done > 0.5 ? TPL_PAL.green : TPL_PAL.white, 1);
    _fitLab(g, p.timer_label || 'BATAS WAKTU', cx, 540, 26, 560, TPL_PAL.gray, 1);

    if (done > 0.05) {
      _tplBadge(g, p.done_text || 'TRANSAKSI DIBATALKAN', cx, 1045, TPL_PAL.green, done, 0.92 + 0.08 * done);
    }
  },

  // 11. CTA_QUESTION
  cta_question(g, tl, dur, tpl, acc, trig) {
    const p = tpl.params || {};
    const pop = _s((tl - Math.min(trig, dur * 0.4)) / 0.35);
    const pulse = 1 + 0.03 * Math.sin(tl * 5);

    _tplCard(g, 120, 505, 840, 590, 44, acc, 7);

    g.save();
    g.translate(540, 650);
    g.scale(pulse, pulse);
    disc(g, 0, 0, 74, acc);
    lab(g, '?', 0, 4, 84, TPL_PAL.navy, 1);
    g.restore();

    _fitLab(g, p.before_text || 'PERNAH MENGALAMI HAL INI?', 540, 795, 36, 760, TPL_PAL.white, 1);
    _fitLab(g, p.after_text || 'CERITAKAN PENGALAMANMU DI BAWAH', 540, 868, 28, 760, TPL_PAL.cyan, 1);

    if (pop > 0.05) {
      _tplBadge(g, p.done_text || 'TULIS DI KOMENTAR', 540, 1005, TPL_PAL.green, pop, 0.92 + 0.08 * pop);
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
  const zoom = 1 + 0.05 * Math.min(1, tl / dur);
  const slideY = (1 - enter) * 28;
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
  const fn = TEMPLATES[tpl.pola_visual] || TEMPLATES.penampang_mesin;
  fn(g, tl, dur, tpl, acc, trig);

  if (i === 0 && tpl.pola_visual === 'perbandingan_normal_vs_gagal') {
    const slam = _s((tl - trig) / 0.22);
    if (slam > 0.02) {
      const sc = 1.45 - 0.45 * slam;
      g.save();
      g.globalAlpha *= slam;
      g.translate(790, 770);
      g.scale(sc, sc);
      line(g, [-110, -90], [110, 90], TPL_PAL.red, 22);
      line(g, [110, -90], [-110, 90], TPL_PAL.red, 22);
      g.restore();
    }
  }

  g.restore();

  _tplLabels(g, tpl.labels, acc, tl, trig, i === 0 ? 455 : 415);

  g.restore();
};

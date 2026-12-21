# src/video/animation_planner.py
import json
import os
import re
import shutil
import subprocess
from typing import Any, Dict, List, Tuple
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

VALID_BG_THEMES = ("api", "air", "emas", "hijau", "merah", "netral")
_RESOLVED_MODELS_CACHE: Dict[str, List[str]] = {}

_NODE_HARNESS = r"""
const YEL=[255,214,0],WHT=[255,255,255],GRY=[140,148,165],STEEL=[190,198,210],
      TAN=[214,178,120],GRN=[96,200,108],DGRN=[30,110,50],NAVY=[10,16,34],
      BLU=[64,156,255],ORG=[255,140,40],RED=[240,85,75],CYAN=[75,220,245];
const TPL_PAL = {
  gold: YEL, white: WHT, gray: GRY, steel: STEEL, navy: NAVY,
  green: GRN, red: RED, cyan: CYAN, orange: ORG, blue: BLU,
};
const _s=x=>{x=Math.min(1,Math.max(0,x));return x*x*(3-2*x)};
const _c=(c,a=1)=>`rgba(${(c&&c[0])|0},${(c&&c[1])|0},${(c&&c[2])|0},${a})`;
function mixc(a,b,u){return[a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u,a[2]+(b[2]-a[2])*u]}
function _rec(g, x, y){
  g.__calls++;
  if (typeof x === 'number' && typeof y === 'number' && !Number.isNaN(x) && !Number.isNaN(y)) {
    const gy = y + g.__ty;
    g.__sig += `${Math.round(x+g.__tx)},${Math.round(gy)};`;
  }
}
function lab(g,txt,x,y,size,col,a=1){_rec(g,x,y);}
function _fitLab(g,txt,x,y,maxSize,maxW,col,a=1){_rec(g,x,y);}
function line(g,p,q,col,w,cap='round'){if(p)_rec(g,p[0],p[1]);if(q)_rec(g,q[0],q[1]);}
function disc(g,x,y,r,col){if(r<0)throw new Error('negative radius');_rec(g,x,y);}
function steelGrad(g,x0,x1){return g.createLinearGradient(x0,0,x1,0);}
function shadowOn(g,b,dy){}
function shadowOff(g){}
function person(g,x,y,s,col){_rec(g,x,y);}
function pipeBody(g,x0,x1,y,h,fill){_rec(g,x0,y);_rec(g,x1,y);}
function lamp(g,x,y,r,on,tl){_rec(g,x,y);}
function gflame(g,x,y,w,h,t,a){_rec(g,x,y);}
function turbine(g,x,y,r,ang){_rec(g,x,y);}
function drawBox(g,x,y,w,h,r,fill,stroke,lw){_rec(g,x,y);_rec(g,x+w,y+h);}
function drawGear(g,cx,cy,r,teeth,ang,col){_rec(g,cx,cy);}
function drawChip(g,cx,cy,w,h,title,col){_rec(g,cx,cy);}
function drawSensorBeam(g,x,y0,y1,col,pulse){_rec(g,x,y0);_rec(g,x,y1);}
function drawArrow(g,x0,y0,x1,y1,col,w){_rec(g,x0,y0);_rec(g,x1,y1);}
function drawGauge(g,cx,cy,r,val01,col){_rec(g,cx,cy);}
function drawWave(g,x0,x1,cy,amp,freq,phase,col,w){_rec(g,x0,cy+Math.sin(phase)*amp);}
function drawTank(g,x,y,w,h,fill01,fillCol,strokeCol,label){_rec(g,x,y+h*(1-fill01));}
function drawBubbles(g,x,y,w,h,tl,count,col){_rec(g,x,y+((tl*100)%Math.max(1,h)));}
function drawValve(g,cx,cy,r,open01,col){_rec(g,cx+open01*10,cy);}

const ANIMS = {};
__USER_CODE__

const names = JSON.parse(process.argv[1]);
for (const nm of names) {
  if (typeof ANIMS[nm] !== 'function') {
    throw new Error('Missing function ANIMS.' + nm);
  }
  const sigs = [];
  for (const t of [0.05, 0.7, 1.9, 3.2]) {
    let saves = 0;
    const stack = [[0, 0]];
    const grad = { addColorStop(){} };
    const ctx = {
      __calls: 0,
      __tx: 0,
      __ty: 0,
      __sig: '',
      fillStyle: '#fff', strokeStyle: '#fff', lineWidth: 1, lineCap: 'butt',
      lineJoin: 'miter', globalAlpha: 1, globalCompositeOperation: 'source-over',
      font: '20px sans-serif', textAlign: 'center', textBaseline: 'middle',
      shadowColor: 'transparent', shadowBlur: 0, shadowOffsetX: 0, shadowOffsetY: 0,
      save(){ saves++; stack.push([this.__tx, this.__ty]); },
      restore(){
        saves--;
        if (saves < 0) throw new Error('Unbalanced restore() in ' + nm);
        const prev = stack.pop() || [0, 0];
        this.__tx = prev[0]; this.__ty = prev[1];
      },
      translate(dx, dy){ this.__tx += (dx||0); this.__ty += (dy||0); _rec(this, 0, 0); },
      rotate(a){ _rec(this, Math.cos(a||0)*20, Math.sin(a||0)*20); },
      scale(sx, sy){ _rec(this, (sx||1)*10, (sy||1)*10); },
      clip(){}, setLineDash(){},
      beginPath(){}, closePath(){},
      moveTo(x,y){ _rec(this,x,y); }, lineTo(x,y){ _rec(this,x,y); },
      arc(x,y,r){ if (r < 0) throw new Error('Negative arc radius in ' + nm); _rec(this,x,y); },
      ellipse(x,y){ _rec(this,x,y); },
      rect(x,y,w,h){ _rec(this,x,y); _rec(this,x+w,y+h); },
      roundRect(x,y,w,h){ _rec(this,x,y); _rec(this,x+w,y+h); },
      quadraticCurveTo(cpx,cpy,x,y){ _rec(this,x,y); },
      bezierCurveTo(cp1x,cp1y,cp2x,cp2y,x,y){ _rec(this,x,y); },
      fill(){ this.__calls++; }, stroke(){ this.__calls++; },
      fillRect(x,y,w,h){ _rec(this,x,y); _rec(this,x+w,y+h); },
      strokeRect(x,y,w,h){ _rec(this,x,y); _rec(this,x+w,y+h); },
      clearRect(){},
      fillText(txt,x,y){ _rec(this,x,y); }, strokeText(txt,x,y){ _rec(this,x,y); },
      measureText(t){ return { width: String(t||'').length * 12 }; },
      createLinearGradient(){ return grad; },
      createRadialGradient(){ return grad; },
    };
    ANIMS[nm](ctx, t, 5.0, 1.4);
    if (saves !== 0) throw new Error('Unclosed save() count=' + saves + ' in ' + nm);
    if (ctx.__calls < 16) throw new Error('Too few draw operations (' + ctx.__calls + ') in ' + nm + '; ilustrasi terlalu sederhana.');
    sigs.push(ctx.__sig);
  }
  if (sigs[0] === sigs[2] && sigs[1] === sigs[3]) {
    throw new Error('Static drawing in ' + nm + ': objek tidak bergerak antara t=0.05 dan t=1.9!');
  }
}
console.log('OK');
"""


class TopicFactsBrief(BaseModel):
    fakta_inti: List[str] = Field(description="4 sampai 6 fakta teknis inti dari naskah")
    objek_fisik_topik: List[str] = Field(
        description="Daftar benda/komponen nyata yang dibahas (misal untuk kapal selam: lambung kapal selam, tangki balast utama, katup udara, air laut, tangki trim depan dan belakang, labu udara bertekanan)"
    )
    konflik_utama: str = Field(description="Kontradiksi atau mekanisme kunci yang dijelaskan video")


class CustomSceneDesign(BaseModel):
    id: int = Field(description="Nomor adegan mulai dari 1")
    big_text: str = Field(description="Judul layar atas 2-4 kata KAPITAL")
    gambar_kustom: str = Field(
        description="Deskripsi rinci ilustrasi objek fisik topik yang akan digambar di tengah layar (1080x1920, x:100..980, y:460..1150) ? DILARANG menyebut benda dari topik lain"
    )
    koreografi_gerak: str = Field(
        description="Urutan animasi dari detik 0 sampai selesai, serta perubahan visual tegas pada saat kata_pemicu diucapkan"
    )
    kata_pemicu: str = Field(description="1 kata persis yang tertulis di narasi VO adegan ini")
    warna_aksen: str = Field(description="Warna hex kontras, misal #48DCF5, #FFD600, #4AD676, #FF9434, #F2524A")
    bg_theme: str = Field(description="Warna latar: api | air | emas | hijau | merah | netral")
    labels: List[str] = Field(description="Maksimal 3 badge label singkat (1-3 kata KAPITAL) sesuai objek adegan")


class CustomStoryboard(BaseModel):
    catatan_sutradara: str = Field(description="1 kalimat ringkasan bagaimana visual di setiap adegan benar-benar menggambarkan topik")
    scenes: List[CustomSceneDesign]


_PLANNER_KEY_IDX = 0

def _get_api_keys() -> List[str]:
    keys = [
        os.environ.get("GEMINI_API_KEY"),
        os.environ.get("GEMINI_API_KEY_2"),
        os.environ.get("GEMINI_API_KEY_3"),
        os.environ.get("GEMINI_API_KEY_4"),
    ]
    return [k for k in keys if k]


def _discover_models(client: genai.Client, api_key: str) -> List[str]:
    if api_key in _RESOLVED_MODELS_CACHE:
        return _RESOLVED_MODELS_CACHE[api_key]
    found: List[str] = []
    try:
        for m in client.models.list():
            name = (getattr(m, "name", "") or "").replace("models/", "")
            if name and "2.5" not in name:
                found.append(name)
    except Exception:
        pass
    _RESOLVED_MODELS_CACHE[api_key] = found
    return found


def _director_models(client: genai.Client, api_key: str) -> List[str]:
    """Urutan model Sutradara & Animator: Gemini 4 Hydrogen -> Gemini 3.8 Flash -> Gemini 3.6 Flash."""
    avail = _discover_models(client, api_key)
    out: List[str] = []
    env_dir = os.environ.get("GEMINI_DIRECTOR_MODEL")
    if env_dir and "2.5" not in env_dir:
        out.append(env_dir)

    for kw, default_id in (
        ("hydrogen", "gemini-4-hydrogen"),
        ("3.8-flash", "gemini-3.8-flash"),
        ("3.6-flash", "gemini-3.6-flash"),
        ("3.5-flash-lite", "gemini-3.5-flash-lite"),
    ):
        matched = [n for n in avail if kw in n.lower() and "tts" not in n.lower() and "image" not in n.lower()]
        if matched:
            for m in matched:
                if m not in out:
                    out.append(m)
        elif default_id not in out:
            out.append(default_id)
    return out


def _fast_models(client: genai.Client, api_key: str) -> List[str]:
    avail = _discover_models(client, api_key)
    out: List[str] = []
    for kw, default_id in (
        ("3.6-flash", "gemini-3.6-flash"),
        ("3.8-flash", "gemini-3.8-flash"),
        ("3.5-flash-lite", "gemini-3.5-flash-lite"),
    ):
        matched = [n for n in avail if kw in n.lower() and "tts" not in n.lower() and "image" not in n.lower()]
        if matched:
            for m in matched:
                if m not in out:
                    out.append(m)
        elif default_id not in out:
            out.append(default_id)
    return out


def _cfg(temp: float, schema=None) -> types.GenerateContentConfig:
    kw: Dict[str, Any] = {
        "temperature": temp,
        "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
    }
    if schema is not None:
        kw["response_mime_type"] = "application/json"
        kw["response_schema"] = schema
    return types.GenerateContentConfig(**kw)


def _extract_js_block(raw_text: str) -> str:
    txt = (raw_text or "").strip()
    m = re.search(r"```(?:javascript|js)?\s*([\s\S]*?)```", txt, re.IGNORECASE)
    if m:
        txt = m.group(1).strip()
    return txt


def _simulate_and_validate_js(code: str, anim_names: List[str]) -> Tuple[bool, str]:
    if not code or len(code) < 180:
        return False, "Kode JS terlalu pendek atau kosong."
    for banned in ("g.filter", "ctx.filter", "drawBanknote", "fetch(", "document.", "window.", "eval(", "Function("):
        if banned in code:
            return False, f"Pemakaian fungsi terlarang: {banned}"
    for nm in anim_names:
        if f"ANIMS.{nm}" not in code:
            return False, f"Fungsi ANIMS.{nm} tidak ditemukan."

    node_bin = shutil.which("node")
    if not node_bin:
        return True, "OK (tanpa node)"

    harness = _NODE_HARNESS.replace("__USER_CODE__", code)
    res = subprocess.run(
        [node_bin, "-e", harness, json.dumps(anim_names)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()
        msg = " | ".join(err[-3:]) if err else "Node execution error"
        return False, msg[:280]
    return True, "OK"


def _stage1_facts(client: genai.Client, models: List[str], judul: str, topik: str, scenes: List[Dict[str, Any]]) -> TopicFactsBrief:
    vo_blob = "\n".join(f"{i+1}. {s.get('text','')}" for i, s in enumerate(scenes))
    prompt = f"""Identifikasi fakta inti dan daftar benda/komponen fisik nyata yang dibahas pada video edukasi berikut.
TOPIK: {topik}
JUDUL: {judul}
NASKAH VO:
{vo_blob}"""
    last_e = None
    for m in models:
        try:
            resp = client.models.generate_content(model=m, contents=prompt, config=_cfg(0.2, TopicFactsBrief))
            if resp.parsed:
                print(f"[PLANNER 1/3] Objek & fakta topik diekstrak dengan {m}")
                return resp.parsed
        except Exception as e:
            last_e = e
    raise RuntimeError(f"Stage 1 gagal: {last_e}")


def _stage2_creative_storyboard(
    client: genai.Client,
    models: List[str],
    judul: str,
    topik: str,
    brief: TopicFactsBrief,
    scenes: List[Dict[str, Any]],
) -> Tuple[CustomStoryboard, str]:
    scene_list = "\n".join(f"Adegan {i+1}: \"{s.get('text','')}\"" for i, s in enumerate(scenes))
    prompt = f"""PERAN: Kamu Sutradara Animasi Motion Graphics untuk channel edukasi teknologi "Bapak Gaptek" (layar vertikal 1080x1920).
Kamu DIBEBASKAN sepenuhnya merancang ilustrasi dan animasi custom yang PALING COCOK dengan topik yang sedang dibicarakan.

TOPIK: {topik}
JUDUL: {judul}
BENDA/KOMPONEN NYATA TOPIK INI: {json.dumps(brief.objek_fisik_topik, ensure_ascii=False)}
FAKTA INTI: {json.dumps(brief.fakta_inti, ensure_ascii=False)}

NASKAH PER ADEGAN (WAJIB tepat {len(scenes)} adegan):
{scene_list}

ATURAN KREATIF (WAJIB):
1. Gambar HARUS langsung menggambarkan benda nyata pada topik "{topik}"!
   - Contoh bila topiknya kapal selam: gambar siluet lambung kapal selam di bawah permukaan gelombang air laut, tangki balast utama di dalam lambung yang terisi udara (gelembung kuning) saat mengapung lalu terisi air biru saat katup dibuka hingga kapal selam turun menyelam, tangki trim di bagian depan & belakang lambung yang memompa air agar kemiringan kapal rata horizontal, tabung udara bertekanan tinggi menyemburkan gelembung udara mendorong air keluar tangki.
   - Contoh bila topiknya baterai/listrik: sel baterai, ion bergerak antar elektroda, kabel tembaga, sakelar memutus arus.
2. Buat variasi visual yang dinamis antar adegan (perubahan sudut pandang, pergerakan naik/turun/mengalir, perubahan warna saat terjadi reaksi).
3. Zona gambar utama berada di tengah kanvas `1080x1920` (`x: 110..970, y: 460..1140`).
4. Setiap adegan punya `big_text` (2-4 kata KAPITAL), `kata_pemicu` (1 kata yang benar-benar ada di teks VO adegan tersebut), dan maksimal 3 `labels` singkat (masing-masing 1-3 kata KAPITAL).
5. Adegan terakhir (penutup/CTA) rancang visual kartu interaksi komentar yang menarik."""

    last_e = None
    for m in models:
        try:
            print(f"[PLANNER 2/3] Merancang konsep animasi kustom topik ({m})...")
            resp = client.models.generate_content(model=m, contents=prompt, config=_cfg(0.85, CustomStoryboard))
            sb: CustomStoryboard = resp.parsed
            if sb and len(sb.scenes) == len(scenes):
                for idx, sc in enumerate(sb.scenes):
                    sc.labels = [" ".join(lb.split()[:3]).upper() for lb in (sc.labels or [])[:3]]
                    sc.big_text = " ".join((sc.big_text or f"BAGIAN {idx+1}").split()[:4]).upper()
                print(f"[PLANNER 2/3 OK] Storyboard kustom dirancang oleh {m}")
                return sb, m
        except Exception as e:
            last_e = e
            print(f"[PLANNER 2/3 WARN] {m} gagal: {str(e)[:180]}")
    raise RuntimeError(f"Stage 2 gagal: {last_e}")


def _stage3_generate_custom_canvas(
    client: genai.Client,
    models: List[str],
    judul: str,
    topik: str,
    storyboard: CustomStoryboard,
    scenes: List[Dict[str, Any]],
    anim_names: List[str],
) -> str:
    specs = []
    for idx, (sb, vo, nm) in enumerate(zip(storyboard.scenes, scenes, anim_names), 1):
        specs.append(
            f"### `ANIMS.{nm}` (Adegan {idx}):\n"
            f"- Narasi VO: \"{vo.get('text','')}\"\n"
            f"- Ilustrasi Kustom Wajib Digambar: {sb.gambar_kustom}\n"
            f"- Koreografi Gerak & Reaksi pada `trig`: {sb.koreografi_gerak}\n"
            f"- Warna Aksen: {sb.warna_aksen}"
        )

    base_prompt = f"""Kamu adalah Senior HTML5 Canvas 2D Motion Artist.
Tulis kode JavaScript murni yang menggambar animasi 2D kustom berkualitas tinggi untuk topik "{topik}" ({judul}) pada objek global `ANIMS`.

DAFTAR FUNGSI YANG WAJIB DIBUAT:
{chr(10).join(specs)}

SPESIFIKASI KANVAS & SIGNATURE (WAJIB DIPATUHI):
- Kanvas utama berukuran `1080 x 1920`.
- Area gambar aman di tengah layar adalah **`x: 110..970` (lebar 860px) dan `y: 465..1145` (tinggi 680px)**, dengan titik pusat di **`(540, 805)`**. JANGAN menggambar di `y < 430` atau `y > 1185` karena area atas dipakai judul dan area bawah dipakai subtitle!
- Signature fungsi wajib:
  `ANIMS.<nama> = (g, tl, dur, trig) => {{ ... }};`
  - `g`: CanvasRenderingContext2D
  - `tl`: waktu berjalan dalam detik (`0 .. dur`)
  - `dur`: total durasi adegan dalam detik
  - `trig`: detik terjadinya momen perubahan utama (`momen_aha`)
- Variabel warna & fungsi bantu yang SUDAH TERSEDIA di scope (JANGAN dideklarasikan ulang):
  - Warna array RGB: `YEL`, `WHT`, `GRY`, `STEEL`, `TAN`, `GRN`, `DGRN`, `NAVY`, `BLU`, `ORG`, `RED`, `CYAN`
  - `_s(x)`: smoothstep 0..1 (sangat bagus untuk transisi mulus: `const u = _s((tl - trig) / 0.45);`)
  - `_c(rgb, alpha=1)`: ubah RGB array jadi string `'rgba(...)'`
  - `mixc(rgbA, rgbB, u)`: interpolasi warna
  - `lab(g, teks, x, y, size, rgbCol, alpha=1)`: tulis label singkat di dalam ilustrasi (maks 2-3 kata, `size` 22..34)
  - `line(g, [x1,y1], [x2,y2], rgbCol, width)`
  - `disc(g, x, y, radius, rgbCol)`
  - `drawBox(g, x, y, w, h, r=14, fill='#162244', stroke=STEEL, lw=4)`
  - `drawTank(g, x, y, w, h, fill01, fillCol=BLU, strokeCol=STEEL, label='')`: menggambar tangki transparan berisi cairan yang naik-turun sesuai `fill01` (0..1)
  - `drawBubbles(g, x, y, w, h, tl, count=10, col=CYAN)`: menggambar gelembung udara/partikel naik
  - `drawValve(g, cx, cy, r, open01, col=YEL)`: menggambar katup mekanik yang membuka/menutup
  - `drawGear(g, cx, cy, r, teeth, ang, col=STEEL)`
  - `drawChip(g, cx, cy, w, h, title='CPU', col=CYAN)`
  - `drawSensorBeam(g, x, y0, y1, col=CYAN, pulse=1)`
  - `drawArrow(g, x0, y0, x1, y1, col=YEL, w=6)`
  - `drawGauge(g, cx, cy, r, val01, col=GRN)`
  - `drawWave(g, x0, x1, cy, amp, freq, phase, col=CYAN, w=5)`
  - `pipeBody(g, x0, x1, y, h, fill='#1d294d')`, `lamp(g, x, y, r, on01, tl)`, `shadowOn(g, blur, dy)`, `shadowOff(g)`
  - Plus SEMUA method standar Canvas 2D (`g.beginPath()`, `g.moveTo()`, `g.lineTo()`, `g.bezierCurveTo()`, `g.arc()`, `g.ellipse()`, `g.roundRect()`, `g.fill()`, `g.stroke()`, `g.translate()`, `g.rotate()`, `g.scale()`, `g.createLinearGradient()`).

ATURAN KERAS:
1. Gambar ilustrasi objek fisik yang KAYA DETAIL dan BESAR (mengisi lebar `550..820px` di sekitar pusat `(540, 805)`), bukan sekadar 1-2 kotak kecil.
2. Setiap adegan WAJIB memiliki gerakan visual yang jelas berbasis `tl` dan perubahan tegas saat `tl >= trig`.
3. DILARANG memakai `g.filter`, `Math.random()`, `document`, `window`, `fetch`. Setiap `g.save()` WAJIB ditutup `g.restore()`.
4. Keluarkan HANYA kode JavaScript valid tanpa penjelasan apa pun."""

    last_err = ""
    for m in models:
        prompt = base_prompt
        for attempt in range(1, 4):
            try:
                resp = client.models.generate_content(
                    model=m,
                    contents=prompt,
                    config=_cfg(0.25),
                )
                code = _extract_js_block(resp.text)
                ok, err_msg = _simulate_and_validate_js(code, anim_names)
                if ok:
                    print(f"[PLANNER 3/3 OK] Kode Canvas 2D kustom lulus simulasi Node.js ({m}, percobaan {attempt}/3).")
                    return code
                last_err = err_msg
                print(f"[PLANNER 3/3 RETRY {attempt}/3 ({m})] {err_msg}")
                prompt = (
                    base_prompt
                    + f"\n\nPERBAIKI ERROR BERIKUT:\n{err_msg}\n\nKode sebelumnya:\n```javascript\n{code[:7000]}\n```"
                )
            except Exception as e:
                last_err = str(e)[:200]
                print(f"[PLANNER 3/3 WARN ({m})] {last_err}")
                break

    raise RuntimeError(f"Stage 3 gagal menghasilkan kode Canvas 2D valid: {last_err}")


def plan_motion_for_script(script_dict: Dict[str, Any], topik: str = "") -> Dict[str, Any]:
    """Merancang animasi Canvas 2D 100% kustom sesuai topik menggunakan Gemini 4 Hydrogen + 3.8/3.6 Flash."""
    api_keys = _get_api_keys()
    if not api_keys:
        raise ValueError("GEMINI_API_KEY tidak tersedia untuk Animation Planner.")

    judul = script_dict.get("judul") or topik or "Video Edukasi"
    topik_clean = topik or judul
    scenes = script_dict.get("scenes") or []
    num_scenes = len(scenes)
    anim_names = [f"sc_{i + 1}" for i in range(num_scenes)]

    global _PLANNER_KEY_IDX
    n_keys = len(api_keys)
    start_idx = _PLANNER_KEY_IDX % n_keys
    _PLANNER_KEY_IDX = (start_idx + 1) % n_keys
    rotated_keys = api_keys[start_idx:] + api_keys[:start_idx]
    last_exc = None
    for key in rotated_keys:
        client = genai.Client(api_key=key)
        fast_m = _fast_models(client, key)
        dir_m = _director_models(client, key)
        try:
            brief = _stage1_facts(client, fast_m, judul, topik_clean, scenes)
            sb, used_dir = _stage2_creative_storyboard(client, dir_m, judul, topik_clean, brief, scenes)
            custom_js = _stage3_generate_custom_canvas(
                client, dir_m, judul, topik_clean, sb, scenes, anim_names
            )

            scene_plans = []
            for idx, (vo_sc, nm) in enumerate(zip(scenes, anim_names), 1):
                sp = sb.scenes[idx - 1]
                bg = (sp.bg_theme or "air").lower().strip()
                if bg not in VALID_BG_THEMES:
                    bg = "emas" if idx == 1 else ("netral" if idx == num_scenes else "air")
                scene_plans.append(
                    {
                        "scene_index": idx,
                        "custom_fn": nm,
                        "pola_visual": "cta_question" if idx == num_scenes else "neutral_flow",
                        "big_text": sp.big_text,
                        "gambar_kustom": sp.gambar_kustom,
                        "koreografi_gerak": sp.koreografi_gerak,
                        "kata_pemicu": sp.kata_pemicu,
                        "warna_aksen": sp.warna_aksen or "#48DCF5",
                        "bg_theme": bg,
                        "labels": sp.labels[:3],
                    }
                )

            return {
                "version": 5,
                "director_model": used_dir,
                "topik": topik_clean,
                "catatan_sutradara": sb.catatan_sutradara,
                "script": script_dict,
                "anim_names": anim_names,
                "scenes": scene_plans,
                "custom_anims_js": custom_js,
            }
        except Exception as e:
            last_exc = e
            print(f"[PLANNER KEY WARN] Beralih ke API key berikutnya: {str(e)[:180]}")

    raise RuntimeError(f"Animation Planner gagal di semua kunci API: {last_exc}")

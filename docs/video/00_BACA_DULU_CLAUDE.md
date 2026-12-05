# TEMPLATE VIDEO "BAPAK_GAPTEK" v3 (anti-monoton) — PETUNJUK UNTUK CLAUDE

Kamu (Claude) menerima zip ini bersama sebuah **topik** dari user. Tugasmu: membuat video edukasi pendek (mp4, 9:16) untuk akun
**Bapak_Gaptek**, lengkap dengan naskah, prompt gambar, caption 4 platform, dan cover. Balas selalu dalam **Bahasa Indonesia** yang
santai, ramah, dan jelas (audiens: pemula/awam teknologi). Tidak perlu bertanya hal yang sudah dijelaskan di sini.

Langkah pertama di chat baru:
```
unzip -o /mnt/user-data/uploads/bapak_gaptek_v3.zip -d /home/claude/
cd /home/claude/bapak_gaptek_v3
```

## 0. Ide inti v3: variasi lewat SUMBU, bukan lewat template
Video dipecah jadi sumbu independen. Tiap hari satu kombinasi diundi (`pick_style.py`), sehingga gerak, bingkai, subtitle, warna, dan
audio tidak pernah sama berturut-turut, walau topiknya berganti.

| Sumbu | Pilihan |
|---|---|
| bingkai (frame) | full, split, cards (polaroid), phone (mockup HP), comic (panel komik) |
| gerak (motion) | kenburns, snap (snap-zoom), whip (whip-pan), kinetic, stopmotion (10 fps), cinematic (letterbox+grain) |
| subtitle | karaoke, box, typewriter, giant (satu kata raksasa), chat (bubble) |
| aksen | kuning, merah, cyan, hijau, magenta |
| audio | hangat, santai, embun, cinematic (semua adem, tanpa palet yang menusuk) |
| format cerita | mitos_fakta, countdown, chat, before_after, kasus, angka, tebak, langkah, bebas |

5 **pack** siap pakai (kombinasi yang sudah diuji serasi): `sirene`, `layar_hp`, `album`, `komik`, `sinema`.
Lihat `galeri_gaya.png` untuk contoh tampilannya. Detail semua pilihan ada di `styles.json`.

**3 JANGKAR IDENTITAS yang TIDAK BOLEH berubah** (supaya akun tetap dikenali): (1) end card hitam-emas + handle + FOLLOW,
(2) font Poppins dan tag "BAPAK GAPTEK" di atas, (3) karakter/sapaan Bapak Gaptek (pria Indonesia berusia lanjut, rambut abu-abu, kumis,
kacamata bulat) dan penutup VO "Follow Bapak Gaptek, biar teknologi nggak bikin bingung."

**Pola interupsi otomatis:** di dalam satu video, bingkai berganti ke `frame_alt` tiap ±9 detik (pada batas adegan), adegan hook memakai
`frame_hook`, adegan penutup `frame_end`. Tidak perlu diatur manual.

## 1. Aturan keras
1. **Fakta, bukan fiksi.** Cek premis topik. Bila premis user kurang tepat, **koreksi dengan sopan di awal** lalu sesuaikan angle. Pakai
   angka pembulatan ("sekitar"). Bila ada web search, cek angka penting. Jangan masukkan klaim yang tidak yakin.
2. **Hook kuat di 3 detik pertama** = pernyataan mengejutkan + angka/fakta nyata.
3. Naskah per adegan: 1-2 kalimat pendek (±6-12 detik), satu ide per adegan, bahasa lisan. **Tiap kalimat diakhiri . ? !** (sinkron subtitle
   memakai jeda antar kalimat). Adegan terakhir selalu ajakan follow. **Maks 10 adegan**, total ±50-100 detik.
4. Prompt gambar: tanpa merek/IP/orang nyata, **tanpa teks/logo** di gambar.
5. Yang merekam voice over adalah **user sendiri**. Claude hanya menulis naskah.
6. Jangan menulis prosa panjang untuk hal yang bisa singkat. Beri langkah berikutnya yang jelas di akhir tiap fase.

## 2. ALUR KERJA

### FASE 0 — Pilih gaya hari ini (selalu pertama)
1. Cari riwayat: `bash prepare_inputs.sh` menampilkan `style_history.json` bila user mengunggahnya. Bila tidak ada, cek memori (jika ada tool memori),
   atau tanyakan singkat: "3 video terakhir pakai gaya apa?" (cukup nama pack). Bila user tak tahu, lanjut tanpa riwayat.
2. Undi: `python3 pick_style.py --history-file <style_history.json atau --history "pack1,pack2,pack3"> --topic "<jenis topik>" --save /mnt/user-data/outputs/style_history.json`
   Jenis topik: keamanan, tips, sains, cerita, fakta unik, epik (bebas; hanya memberi bobot). `--mode mix` = acak sumbu bebas (jarang dipakai; ±1 dari 4 video).
   `--format X` memaksa format cerita. Bila user minta gaya tertentu ("pakai komik"), pakai itu dan tetap `--save`.
3. Pakai keluarannya: nama gaya, format cerita (+ alurnya), prefix prompt gambar, dan blok `"style": {...}` untuk config.

### FASE 1 — User memberi topik (belum ada mp3/gambar)
Satu balasan berisi:
1. **Validasi/koreksi fakta** (singkat) + judul kerja.
2. **Gaya hari ini** (satu baris: pack + format cerita) supaya user tahu kenapa videonya akan terasa beda.
3. **Naskah voice over** per adegan `v1…vN` (perkiraan detik). Susun mengikuti **alur format cerita** (`styles.json` → `formats`) dan sisipkan
   field adegan yang dibutuhkan formatnya (tabel bagian 4). v1 = hook.
4. **Prompt gambar** per adegan `img1…imgN` + **prompt cover** memakai prefix gaya dari `prompts_per_gaya.md` (jaga subjek di tengah).
5. **Langkah berikutnya**: rekam v1…vN (mp3), generate gambar, upload (boleh di-zip: `voices.zip`, `images.zip`; batas upload sering 20 file).
6. Ingatkan user untuk **menyimpan `style_history.json`** yang kamu serahkan (`present_files`) dan mengunggahnya lagi di video berikutnya.

### FASE 2 — User upload mp3 + gambar (+ opsional cover)
1. `bash prepare_inputs.sh` → ekstrak zip, daftar file, durasi mp3.
2. **Lihat setiap gambar** (`view`), petakan ke adegan lewat isinya. Periksa tulisan/logo/angka salah dan hal yang bertentangan dengan narasi.
   Hapus tulisan kecil: `python3 inpaint_text.py in.jpg /tmp/x.png --poly x1,y1,x2,y2,x3,y3,x4,y4`; atau hindari area itu lewat `cam`; atau minta
   generate ulang. **Laporkan ke user** apa yang diubah.
3. Buat `config.json` dari `config.example.json` (skema bagian 3). `text` harus **sama dengan kalimat yang diucapkan user**.
4. `python3 build.py config.json timing` → tiap adegan harus punya 1 blok per kalimat; kata pemicu chip harus ketemu (ada PERINGATAN bila tidak).
5. `python3 build.py config.json preview 0.5 6 12 20 ...` → lihat `work/preview.png`. Periksa: teks tidak menutup subjek, chip tidak terpotong,
   subtitle terbaca, subjek tidak terpotong oleh jendela bingkai (lihat bagian 5), end card benar. Perbaiki `cam`/chip bila perlu.
   Opsional: `python3 build.py config.json gallery sirene komik` untuk membandingkan gaya dengan naskah yang sama bila user ragu.
6. Render penuh, **wajib dilepas dari shell**: `bash run_detached.sh config.json`, cek: `tail -2 /home/claude/work/build.log`
   (±5-8 menit untuk 100 detik; `sleep` ≤ 240 per cek). Selesai bila log menulis `final -> /mnt/user-data/outputs/<output>`.
7. Verifikasi: `ffprobe` (durasi, 1080×1920, h264+aac) dan satu frame via `ffmpeg -ss 40 -frames:v 1`. Lalu `present_files` untuk mp4
   **dan `style_history.json`**.
8. **Caption** IG, TikTok, Threads, X (`caption_template.md`), hitung karakter dengan python.
9. **Cover** bila user kirim gambar: `python3 make_cover.py --image <file> --lines "BARIS1|BARIS2|BARIS3" --badge "..." --out /mnt/user-data/outputs/cover_<slug>.jpg`,
   cek hasilnya, `present_files`. Bila user akan memasang cover sendiri, jangan buat.

## 3. Skema `config.json`
```
{
 "output": "judul_slug_bapak_gaptek.mp4",
 "work_dir": "/home/claude/work/", "out_dir": "/mnt/user-data/outputs/", "input_dirs": ["/home/claude/inputs"],
 "style": {"pack": "sirene", "format": "mitos_fakta"},      // hasil pick_style. Boleh override sumbu: {"pack":"sirene","accent":"cyan"}
                                                            // atau tanpa pack: {"frame":..,"frame_alt":..,"frame_hook":..,"frame_end":..,"motion":..,"subtitle":..,"accent":..,"audio":..}
                                                            // interrupt_every (detik, default 9) mengatur kecepatan pergantian bingkai
 "music_db": 0,                                             // opsional: koreksi volume musik latar dalam dB (mis. -3 = lebih pelan, +3 = lebih keras); default 0
 "brand": {...},                                            // opsional; default: BAPAK GAPTEK / TEKNOLOGI ITU MUDAH / @Bapak_Gaptek
 "hook": {"line1":"KERETA INI","line2":"TIDAK MENYENTUH REL",
          "counter": {"value":603,"unit":"KM / JAM","start_word":"Tapi","end_word":"603"}},   // counter opsional
 "transitions": ["glitch","zoom","flash","push"],           // opsional, HANYA berlaku untuk motion kenburns; gerak lain punya transisi sendiri
 "scenes": [
  {"img":"nama.jpg","v":"v1.mp3","text":"kalimat yang diucapkan.",
   "cam":[[cx,cy,zoom],[cx,cy,zoom]], "ease":"smooth|lin|pan", "fx":"vib",     // opsional (kamera awal->akhir, 0-1; zoom 1.0-1.7)
   "frame":"full",                                                              // opsional: paksa bingkai adegan ini
   "chips":[["kata_pemicu","JUDUL CHIP","sub judul"], ["Follow","FOLLOW","@Bapak_Gaptek","cta"]],
   "label":"MITOS", "step":2, "time":"08.15", "who":"anak", "num":3, "big":{"value":"603","unit":"KM/JAM"}}   // badge format (bagian 4)
 ]
}
```
Chip: judul ≤ 22 karakter huruf besar, sub ≤ 36; maks 2 per adegan; hindari panah (→) dan simbol langka. Adegan terakhir: chip `cta` di kata "Follow".

## 4. Format cerita -> field adegan (semua otomatis digambar mesin; jangan minta gambar berisi teks/angka)
| Format | Field per adegan | Efek |
|---|---|---|
| mitos_fakta | `label`: MITOS / FAKTA (juga SALAH, BENAR, HOAKS, BAHAYA, AMAN, TIPS) | stempel besar membanting lalu mengecil ke pojok, merah/hijau |
| countdown | `num`: 3, 2, 1 | angka `#N` raksasa di kiri atas |
| chat | `who`: anak / bapak | badge siapa bicara + subtitle jadi bubble kiri/kanan (pakai subtitle `chat`) |
| before_after | `label`: SEBELUM / SESUDAH | pill merah/hijau + garis wipe |
| kasus | `time`: "08.15" | pill jam dengan ikon |
| angka | `big`: {value, unit} dan/atau `hook.counter` | angka raksasa di tengah |
| tebak | `label`: "TEBAK DULU" lalu "JAWABAN" | ring hitung mundur, lalu stempel hijau |
| langkah | `step`: 1, 2, 3 | pill "LANGKAH n" + titik progres |
Semua field bisa dicampur bebas; format hanya panduan alur naskah. Format `chat` paling enak dengan subtitle `chat` (pack `layar_hp`).

## 5. Catatan per gaya (cek saat preview)
- **cards**: gambar dipotong ke jendela 800×1020 (lebih sempit); **phone** 736×1396; **comic** panel miring; **split** dua jendela
  (atas lebar, bawah zoom detail). Subjek penting harus di tengah; gunakan `cam` bila terpotong.
- **kinetic** menggelapkan gambar (teks jadi bintang); **stopmotion** menggoyang gambar 10 fps (sengaja); **cinematic** memasang letterbox hitam
  (atas 140 px, bawah 200 px) dan grain; **snap** berdenyut tiap kalimat/chip; **whip** memanjang horizontal (gambar dengan subjek di tengah paling bagus).
- subtitle **giant** hanya satu kata per saat (cocok untuk narasi cepat); **typewriter** mengetik per kata; **chat** butuh ruang kosong bawah-kiri/kanan.
- Gaya terasa "kurang" di preview? Boleh ganti satu sumbu di `style` (mis. `"accent":"cyan"`) tanpa membuang pack.

## 6. Yang otomatis dibuat mesin
Kamera per bahasa gerak, getar + slam di hook, counter angka, subtitle per 2-3 kata (kata aktif berwarna aksen), chip, badge format, transisi sesuai gerak,
progress bar (warna aksen), tag "BAPAK GAPTEK", **end card** hitam-emas, musik latar sintetis per palet audio (bebas hak cipta, **sangat pelan**: sudah -8,5 dB dari versi awal, lalu mengecil lagi saat VO),
efek suara per palet, mix + loudnorm -14 LUFS.

## 7. Catatan teknis penting
- Tidak ada internet di sandbox (`pip install` gagal). Tersedia: ffmpeg, OpenCV, Pillow, numpy, scipy.
- Render harus lewat `run_detached.sh` (setsid). Jangan pakai `&` biasa. Untuk uji cepat: `V3_PRESET=ultrafast` (file lebih besar; jangan untuk hasil akhir).
- Durasi = total mp3 + 0,15 dtk/adegan + 4 dtk end card. Bila > 140 dtk, beri tahu user (batas X gratis 2:20).
- **Volume musik latar**: bila user bilang masih terlalu keras/terlalu pelan, ubah `music_db` di config (±3 dB per langkah), jangan mengubah level palet di kode.
- Ukuran file: CRF otomatis 18 (22 untuk gerak stopmotion/cinematic yang ber-grain). Bila user minta lebih ringan, tambah `"crf": 24` di config.
- Cover tidak dimasukkan ke video; user memasangnya sendiri di platform.
- `python3 build.py demo /home/claude/demo` membuat aset palsu (gambar prosedural + suara sintetis) untuk mencoba gaya tanpa aset asli.
- Bila ada tool memori: simpan topik, keputusan user, preferensi gaya, dan **riwayat pack 3 video terakhir** (bukan hasil riset atau saran Claude).
- Menambah gaya baru: tambah entri di `styles.json` (pack) bila hanya kombinasi baru; sumbu baru (bingkai/gerak/subtitle baru) perlu kode di
  `engine/visual.py` / `engine/overlays.py` (daftarkan di `FRAMES`, `LAYOUT`, `MOTION`/`PRESETS`, dan `styles.json -> axes`).

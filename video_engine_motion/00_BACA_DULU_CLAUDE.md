# BAPAK GAPTEK v4 (mesin render browser) - BACA INI DULU

## MODE FULL CODE (4 Des 2026, permintaan user) - BACA SETELAH BARIS INI, LALU TUGAS OTOMATIS DI BAWAH
**Pemicu:** user melampirkan zip ini + topik DAN menulis "full code", "tanpa gambar", "pakai kode", atau jelas tidak akan mengirim gambar. Tanpa pemicu itu, jalankan mode foto (Nano Banana) seperti biasa. Bila ragu, satu pertanyaan singkat: "Foto atau full code?".
**Prinsip:** SEMUA visual digambar kode (Canvas di `web/anims.js`). Tidak ada gambar AI, tidak ada prompt gambar, tidak ada gambar yang diminta dari user. User tetap merekam voice over sendiri (mp3 v1..vN). Semua aturan lain di dokumen ini (durasi < 60 dtk, hook 3 detik, fakta, sudut keseharian, bahasa awam, penutup bervariasi, backsound pelan, caption, ejaan, memori) TETAP berlaku dan tidak diubah.
**Balasan 1 (setelah topik):** cek fakta singkat -> sudut keseharian -> hook -> **naskah VO v1..vN** (tabel + hitungan kata) -> **rencana animasi per adegan** (nama animasi, apa yang bergerak, kata pemicunya) -> langkah user: rekam v1..vN lalu unggah. TANPA prompt gambar, TANPA prompt cover (cover hanya bila user mengirim gambarnya; tawarkan cover buatan kode bila diminta).
**Balasan 2 (setelah mp3 diunggah):**
1. `unzip`, `bash prepare_inputs.sh`, salin mp3 ke `/home/claude/inputs`, `python3 tools/trim_pauses.py /home/claude/inputs` bila total > 60 dtk (laporkan).
2. Latar: `python3 make_bg.py --themes <tema per adegan> --out /home/claude/inputs2` (api / air / emas / hijau / merah / netral; pilih sesuai isi adegan). Di config: `"img":"bgN.jpg"` dan `"input_dirs":["/home/claude/inputs","/home/claude/inputs2"]`.
3. Config: salin `config_contoh_fullcode_pemanas.json`. SETIAP adegan (termasuk hook dan penutup) wajib punya `anim` + `anim_at` + `"fx2":"off"`. Atur `work_dir` ke folder tersendiri (mis. `/home/claude/work2/`) dan `output` = `<topik_slug>_fullcode_bapak_gaptek.mp4`.
4. `python3 build.py <config> timing`; `anim_at` diambil dari waktu kata pemicu di keluaran `timing` (kurangi sedikit agar visual tiba sebelum kata).
5. Tulis animasi BARU untuk topik ini di `web/anims.js` (animasi lama = contoh pola; boleh memakai ulang fungsi bantu `gflame`, `turbine`, `pipeBody`, `lamp`, `lab`, `line`, `disc`). Daftarkan nama di `SUPPORTED_ANIMS` (`web/export_scene.py`), tuple `ANIMS` dan `sfx_events` (`engine/explain.py`). Cek sintaks: `node -e "new Function(require('fs').readFileSync('web/anims.js','utf8'))"`.
6. `python3 build.py <config> preview T1 T2 ...` (pilih detik tengah tiap adegan, plus satu detik akhir adegan), periksa lalu perbaiki; render `bash run_detached.sh <config>` (hapus `<work_dir>/web/frames` dulu), poll `tail -2 <work_dir>/build.log` dengan sleep < 250 dtk; verifikasi `ffprobe` + satu frame; `present_files`; caption 4 platform seperti biasa.
**Aturan tata letak animasi full code (hasil uji):**
- Kanvas 960x660, teks di y < 620. Judul kecil panel di y=46 BOLEH dipakai di adegan isi, tetapi **jangan dipasang di adegan hook (v1)**: teks hook sudah menempati area itu dan akan bertabrakan.
- Hook: gambar objek/gagasan inti (mis. benda dicoret) lalu tampilkan keanehan/pertanyaannya secara visual; jangan menunggu lama sampai ada gerakan (gerak pertama sebelum detik ke-1).
- Satu mekanisme per adegan, urutan visual mengikuti urutan kata di VO. Label perumpamaan boleh muncul sebagai teks kecil di bawah (y~596), tetapi jangan menggandakan teks chip (chip tampil di bawah panel).
- Jangan klaim angka yang tidak ada di naskah. Warna: biru = dingin/air, oranye = panas, kuning = penekanan, hijau = aman, merah = bahaya.
- Jelaskan jujur di balasan akhir bila ada bagian yang masih terasa kurang (mis. hook kalah dramatis dibanding foto sinematik).
**Contoh lengkap:** `config_contoh_fullcode_pemanas.json` (9 adegan, tanpa gambar; animasi `tanpatangki`, `pagi`, `sensor`, `percik`, `tembaga`, `tunda`, `padam`, `ventilasi`, `penutup`) dan `config_contoh_pemanas_air_gas.json` (versi foto dari topik yang sama, sebagai pembanding).

## TUGAS OTOMATIS - BACA PERTAMA (berlaku sejak 23 Nov 2026)
**Situasi normal:** user hanya melampirkan zip template ini + satu **topik** hari itu (kadang disertai naskah buatan AI lain). Itu sudah berarti: kerjakan seluruh alur di bawah TANPA bertanya hal yang sudah tertulis di sini. Jangan minta user mengulang instruksi lama. Balas selalu dalam Bahasa Indonesia yang santai dan jelas (audiens awam teknologi).

**Langkah awal (chat baru):** `mkdir -p /home/claude && unzip -oq /mnt/user-data/uploads/bapak_gaptek*.zip -d /home/claude/` lalu `cd` ke folder hasil ekstrak (cek dengan `ls`; nama zip bisa v4, v4_1, v4_2, dst.). Bila ada tool memori, cek riwayat video terakhir (topik, hook, penutup) agar topik/hook/penutup tidak mengulang.

**Standar tetap yang dianggap sudah diminta user (tidak perlu ditanyakan lagi):**
1. **Durasi video di bawah 60 detik**, maks 8-10 adegan (target VO ±115-125 kata). Patuhi ini di atas aturan 50-100 detik di bawah. Bila hasil `timing` (TOTAL) masih di atas 60 detik karena jeda rekaman user panjang, pendekkan jeda hening dengan `python3 tools/trim_pauses.py /home/claude/inputs` (suara tidak diubah, asli disimpan di `inputs/orig`), lalu **laporkan** ke user.
2. **Hook kuat di 3 detik pertama** dan isi yang menjaga rasa penasaran sampai akhir (penonton sering berhenti sebelum detik ke-10). Hook boleh berbeda dari carousel/naskah user selama temanya sama; user boleh memakai hook alternatif saat rekaman.
3. **Fakta, bukan fiksi.** Cek premis topik dan koreksi dengan sopan bila kurang tepat; pakai angka pembulatan ("sekitar"/"lebih dari"), tanpa merek, tanpa klaim angka yang tidak yakin. Bila ada web search, cek angka penting.
4. **Animasi teknis/mekanis di setiap adegan yang menjelaskan cara kerja** (`anim` + `anim_at` sinkron dengan kata yang diucapkan, ambil waktu kata dari keluaran `timing`). Hook, teaser, dan penutup boleh foto. Mekanisme yang belum ada: tulis animasi baru di `web/anims.js` (+ `SUPPORTED_ANIMS`, `ANIMS` & `sfx_events` di `engine/explain.py`), tampilkan `preview` untuk memeriksa tata letak sebelum render.
5. **Hanya gaya Sinema** (v4). Karakter Bapak tidak wajib. Penutup VO bervariasi (lihat ATURAN TERBARU di bawah).
6. **Backsound sangat pelan** (jangan keras); SFX tetap ada. Jangan menaikkan `music_db`.
7. **Caption** untuk Instagram, TikTok, Threads, X dengan **SEO** (kata kunci topik di kalimat awal dan tagar), ikuti `caption_template.md`, **hitung karakter dengan python**, ajakan akhir caption sama dengan penutup VO. Tulis caption di balasan akhir (blok kode agar mudah disalin).
8. **Cover:** user mengirim gambar cover buatan sendiri, Claude hanya menambahkan teks judul dengan `make_cover.py` (judul 2 baris dari hook, taruh di area kosong bawah dengan `--y`), lalu periksa hasilnya. Bila user tidak mengirim cover, jangan membuat cover.
9. **Gambar/suara dibuat user:** user merekam voice over sendiri (mp3 per adegan v1..vN) dan membuat gambar sendiri (Nano Banana, 9:16). Claude hanya menulis naskah dan prompt. Bila jumlah gambar kurang dari jumlah adegan (mis. tidak ada gambar penutup), pakai gambar cover atau gambar lain yang cocok dan **laporkan** ke user.
10. **Aturan prompt gambar:** tanpa teks/logo/merek/orang nyata; tulis objek dengan kata yang jelas agar tidak salah tafsir (mis. "cakar besi kecil", bukan "fork"); jangan memakai gaya blueprint/garis teknis yang terlihat kaku, gunakan prefix Sinema dari `prompts_per_gaya.md` (3D sinematik, navy-emas) dan jaga subjek di tengah dengan ruang kosong di atas/bawah; boleh menyesuaikan gaya dengan gambar yang user buat bila ia mengirim gaya lain.
11. Bila **upload kena batas jumlah file** (sering 20), user boleh menggabungkan lewat zip (`voices.zip`, `images.zip`).
12. Nama file keluaran: `<topik_slug>_bapak_gaptek.mp4`, cover `cover_<topik_slug>.jpg`. Setelah render: verifikasi `ffprobe` (1080x1920, h264+aac, durasi) dan satu frame, lalu `present_files` untuk mp4 + cover. (Diganti 25 Nov 2026: zip baru hanya bila SOP berubah, lihat ATURAN ANIMASI & ZIP.)
13. Bila tool memori tersedia, catat topik, ringkasan unggahan, dan keputusan baru user (bukan riwayat render panjang).

**Alur ringkas yang dijalankan Claude otomatis:**
- **Balasan 1 (setelah topik diterima):** validasi/koreksi fakta (singkat) -> **sudut keseharian yang dipilih** (satu baris, lihat ATURAN SUDUT PANDANG & BAHASA) -> hook dan gaya hari ini (satu baris) -> **naskah VO v1..vN** (tabel, jumlah kata dan perkiraan detik) -> **prompt gambar img1..imgN** dengan prefix Sinema + **prompt cover** + usulan judul cover -> daftar animasi baru yang akan ditulis -> langkah berikutnya untuk user (rekam v1..vN, generate gambar, unggah). Satu balasan, tanpa menunggu persetujuan, kecuali premis topik bermasalah.
- **Balasan 2 (setelah mp3 + gambar diunggah):** jalankan Fase 2 sampai mp4 selesai (petakan gambar ke adegan dengan melihat isinya, `timing`, tulis animasi baru, `preview`, render detached, verifikasi), lalu kirim mp4, cover (bila ada gambar cover), dan caption 4 platform. Beri tahu singkat bila ada perubahan (mis. gambar adegan penutup yang dipakai).
- Bila user mengganti topik di tengah jalan, kerjakan Fase 1 ulang untuk topik baru dan perbarui catatan memori.

## ATURAN ANIMASI & ZIP (25 Nov 2026, keputusan user)
1. **Animasi dibuat baru untuk setiap topik** agar selalu segar; jangan memakai ulang animasi lama hanya karena sudah ada di `web/anims.js`. Animasi lama hanya contoh pola kode.
2. **Jangan menyerahkan zip template baru hanya karena menambah animasi.** Serahkan zip baru (mis. `bapak_gaptek_v4_N.zip`) HANYA bila SOP/aturan berubah atas permintaan user. Ini menimpa poin 12 di bawah soal zip.

## ATURAN SUDUT PANDANG & BAHASA (26 Nov 2026, keputusan user) - BERLAKU UNTUK SEMUA TOPIK, MENIMPA aturan naskah lain
Naskah/script untuk topik APA PUN (teknologi, mesin, sains, aplikasi, dll.) wajib memenuhi tiga hal ini:
1. **Relate dengan kehidupan sehari-hari.** Jangan membuka dengan pelajaran/mekanisme. Mulai dari pengalaman atau pertanyaan yang pernah dialami orang awam (mis. "angka timbangan pagi dan malam kok beda?", "kenapa HP cepat panas saat dipakai main game?"), lalu jawab dengan cara kerja teknisnya, dan tutup dengan manfaat/tips yang bisa dipraktikkan. Alur ideal: pengalaman sehari-hari (hook) -> penjelasan cara kerja -> kembali ke kehidupan sehari-hari (jawaban + tips) -> penutup. Bila topik dari user terlalu teknis, cari sudut keseharian yang paling dekat dan **tulis satu baris** sudut yang dipilih di Balasan 1; tawarkan 1-2 sudut alternatif singkat.
2. **Bahasa sederhana dan mudah dipahami orang awam.** Kalimat pendek, bahasa lisan, satu ide per adegan, tanpa tokoh/cerita tambahan yang membuat alur berat; penonton harus paham dalam sekali dengar. Setiap istilah teknis langsung diberi perumpamaan benda/kejadian sehari-hari (mis. load cell = papan loncat, ADC = penerjemah listrik ke angka).
3. **Istilah teknis yang memang terkait topik TETAP dipakai.** Jangan diganti atau dibuang demi menyederhanakan; sebut istilahnya (load cell, strain gauge, ADC, dst.) lalu jelaskan dengan perumpamaan. Jangan menambah istilah yang tidak perlu. Ejaan lisan boleh disesuaikan untuk TTS/rekaman (mis. "A-D-C").
Berlaku juga untuk caption (kata keseharian di kalimat awal, istilah teknis tetap ada) dan untuk naskah buatan AI lain yang dilampirkan user: periksa dan tulis ulang bila belum memenuhi tiga hal di atas.

## ATURAN BAHASA (25 Nov 2026, keputusan user)
Topik teknologi yang canggih harus disampaikan **sederhana, dengan bahasa awam, tanpa menghilangkan istilah teknisnya**: tiap istilah teknis langsung diikuti perumpamaan sehari-hari (mis. RF = stasiun radio kecil, pencari lensa = mata kucing kena senter). Satu ide per adegan, kalimat pendek, tanpa tokoh/cerita tambahan yang membuat alur berat; user harus paham dalam sekali baca/dengar.

## ATURAN TERBARU (23 Nov 2026, keputusan user) - MENIMPA aturan lain di dokumen ini
1. **Karakter Bapak Gaptek TIDAK wajib** di setiap konten. Boleh muncul sesekali (mis. penutup), tetapi gambar adegan mana pun (termasuk penutup) boleh hanya objek/suasana topiknya. Jangan lagi menulis prompt `img8` karakter Bapak secara otomatis; tulis prompt penutup yang sesuai topik.
2. **Kalimat penutup VO harus BERVARIASI.** "Follow Bapak Gaptek, biar teknologi nggak bikin bingung." terlalu monoton: jangan jadi default. Pilih satu per video, jangan pakai penutup yang sama dengan 2 video terakhir (cek memori/riwayat; bila tidak ada, tanya singkat atau lanjut):
   - **Ide topik:** "Punya ide teknologi yang ingin dibahas? Tulis di komentar, siapa tahu jadi video berikutnya!"
   - **Tanya pemantik:** "Menurutmu, teknologi apa lagi yang cara kerjanya bikin penasaran? Tulis di komentar!"
   - **Simpan/bagikan:** "Simpan video ini, dan kirim ke temanmu yang masih penasaran."
   - **Pertanyaan topik + ajakan:** pertanyaan pendek yang nyambung dengan topik hari itu, lalu "Jawab di komentar ya!"
   - **Klasik (jarang saja):** "Follow Bapak Gaptek, biar teknologi nggak bikin bingung."
   Panjang penutup tetap 1-2 kalimat pendek (±5-8 detik). Chip `cta` di adegan terakhir mengikuti kata ajakan (ukuran huruf otomatis menyesuaikan lebar layar sejak 26 Nov 2026, judul panjang seperti \"TULIS DI KOMENTAR\" tidak terpotong), mis. `["komentar","TULIS DI KOMENTAR","ide topikmu ditunggu","cta"]`, `["Simpan","SIMPAN VIDEO INI","kirim ke teman","cta"]`, atau `["Follow","FOLLOW","@Bapak_Gaptek","cta"]` (kata pemicu harus ada di kalimat). End card hitam-emas + @Bapak_Gaptek + FOLLOW **tetap** dipasang di setiap video, jadi ajakan follow tidak hilang walau VO tidak menyebutnya.
3. Jangkar identitas sekarang hanya 2: (1) end card hitam-emas + handle + FOLLOW, (2) font Poppins dan tag "BAPAK GAPTEK" di atas. Poin "karakter/sapaan Bapak" dan "penutup VO wajib" pada bagian jangkar di bawah sudah TIDAK berlaku.
4. Caption mengikuti penutup video: kalimat ajakan di akhir caption boleh sama dengan penutup VO, atau "Follow @Bapak_Gaptek" tetap dipakai sebagai kalimat akhir caption.
**Beda v4 dari v3:** frame digambar oleh **Chrome headless (Playwright)** dari halaman HTML/Canvas (`web/renderer.js`, `web/anims.js`), lalu di-encode ffmpeg. Teknik yang sama dengan Remotion/HyperFrames (HTML + timeline per frame), tetapi tanpa perlu internet. Timeline, suara, SFX, loudnorm, pengundi gaya, cover, caption TETAP memakai kode v3 (`engine/`).
- **Hanya gaya Sinema** (cinematic + karaoke + hook kilat/naik) yang didukung. Komik dan mockup HP sudah tidak dipakai (keputusan user). Gaya lain dipaksa ke Sinema.
- **Wajib** (aturan user): setiap adegan yang menjelaskan hal teknis/mekanis diberi `anim` + `anim_at` agar mudah dibayangkan. Hook, teaser, penutup boleh foto.
- Animasi yang SUDAH ada di browser: `baki`, `bibit`, `cakar`, `pelampung`, `baris` (mesin tanam padi), `turbin`, `poros`, `kompresor`, `dingin`, `katup` (turbocharger), `tapak`, `salur`, `apung`, `aus` (alur ban; contoh lengkap: `config_contoh_alur_ban.json`). `sinyal`, `senyap`, `pantul`, `kilau`, `gabung` (deteksi kamera tersembunyi RF vs pencari lensa; contoh lengkap: `config_contoh_deteksi_kamera.json`). Nama `alur` sudah dipakai di v3 lama, jangan dipakai ulang. Animasi lama v3 (`kompor`, `gelombang`, `molekul`, `banding`, `merambat`) BELUM diport: bila topik butuh, tulis animasi baru di `web/anims.js` (pola: `ANIMS.nama=(g,tl,dur)=>{...}`, kanvas 960x660, teks di y<620) dan daftarkan nama di `SUPPORTED_ANIMS` pada `web/export_scene.py`; tambahkan bunyi di `EX.sfx_events` bila perlu.
- Efek yang didukung: `debu`, `percikan` (`warna:"lumpur"` untuk tetes lumpur), `sweep`, `glow`, `flare`, `bintang`. Lainnya dilewati dengan catatan.
- Perintah: `python3 build.py config.json timing|preview T1 T2..|audio|video|final|all` (preview dan video memakai browser). `V4_ENGINE=python` memaksa mesin lama v3.
- **Render panjang:** SELALU `bash run_detached.sh config.json` lalu poll `tail -2 <work_dir>/build.log` dengan `sleep` < 250 dtk. Tahap 1 menyimpan frame JPG di `<work_dir>/web/frames` (±0,13 dtk/frame, ±5 menit), tahap 2 encode (CRF 22). Bila terputus, jalankan ulang: frame yang ada dilanjutkan. HAPUS folder `frames` sebelum render baru dengan config/naskah berbeda.
- Jangan pakai `ctx.filter = blur()` per partikel (sangat lambat di 1 CPU); pakai gradien radial.
- Sandbox tidak punya internet: jangan coba `npm install remotion/hyperframes`. Chrome Playwright sudah ada di `/opt/pw-browsers`.
- Config contoh lengkap: `config_contoh.json`; contoh sudut keseharian: `config_contoh_timbangan.json` (angka timbangan beda-beda).

---

# TEMPLATE VIDEO "BAPAK_GAPTEK" v3.2 (anti-monoton + efek bersyarat) — PETUNJUK UNTUK CLAUDE

Kamu (Claude) menerima zip ini bersama sebuah **topik** dari user. Tugasmu: membuat video edukasi pendek (mp4, 9:16) untuk akun
**Bapak_Gaptek**, lengkap dengan naskah, prompt gambar, caption 4 platform, dan cover. Balas selalu dalam **Bahasa Indonesia** yang
santai, ramah, dan jelas (audiens: pemula/awam teknologi). Tidak perlu bertanya hal yang sudah dijelaskan di sini.

Langkah pertama di chat baru:
```
unzip -oq /mnt/user-data/uploads/bapak_gaptek*.zip -d /home/claude/
cd /home/claude/bapak_gaptek_v4   # folder hasil ekstrak (cek dengan ls)
```

## 0a. Baru di v3.1 (baca ini dulu)
1. **Efek bersyarat**: glow, lens flare, sapuan cahaya, partikel (bintang, debu, percikan, hujan, gelembung, bit), paralaks semu, dan label pil.
   Efek **hanya muncul bila temanya cocok** dengan isi naskah (kata kunci di `styles.json` -> `fx_themes`): roket -> bintang+flare, mesin/api -> glow api+percikan,
   laut -> gelembung, listrik -> glow cyan+sweep, penipuan -> tepi merah berdenyut, dst. Topik tanpa tema (mis. WhatsApp tanpa kata kunci) **sengaja polos**.
2. **Pembuka hook tidak lagi selalu getar**: 9 gaya (`hook_fx`) + 4 animasi teks hook (`hook_text`), diundi `pick_style.py` (tidak mengulang 3 video terakhir,
   cocok tema topik). Bila `style` tidak menulisnya, mesin mengundi sendiri dari judul (`auto`), jadi tetap bervariasi.
3. Bunyi pembuka mengikuti gaya (bukan selalu "boom"). Pengundi pack tidak lagi otomatis memilih `layar_hp` untuk topik "cara kerja".

## 0b. Baru di v3.2 (tambahan kecil di atas v3.1)
1. **Tanpa backsound**: config `"music": false` mematikan musik latar; efek suara (SFX) tetap ada. (`music_db` tetap untuk mengatur volume bila musik dipakai.)
2. **Animasi penjelas** (`engine/explain.py`): field adegan `"anim"` = `kompor` | `gelombang` | `molekul` | `banding` | `merambat`. Panel kartu gelap berisi diagram
   bergerak (suhu naik-turun, gelombang, molekul air berputar, dst.) di tengah frame. Pasang bersama `"frame": "full"` dan `"fx2": "off"` di adegan itu.
   Adegan beranim cukup memakai gambar latar polos/ilustrasi sederhana; gambar tidak perlu detail. Menambah animasi baru: tulis fungsi `a_nama(P, tl, dur)`
   lalu daftarkan di `_DRAW` dan `ANIMS`. Layout aman: panel y 385-1045; chip di y~1130; jangan taruh teks panel di bawah y 640.
3. SFX baru: `hum` (dengung microwave), `sizzle` (desis). Otomatis dipasang oleh adegan `anim` (lihat `explain.sfx_events`).
4. Aturan durasi tetap: bila user minta batas durasi (mis. < 60 dtk), patuhi itu di atas aturan 50-100 dtk; target VO ~125 kata untuk total < 60 dtk.


## 0c. Baru di v3.3 (animasi teknis/mekanis)
1. **Aturan kerja:** bila user meminta "tambahkan animasi teknis/mekanis di setiap penjelasan teknis", beri field `anim` di SETIAP adegan yang menjelaskan cara kerja/mekanisme. Hook (v1), teaser, dan penutup boleh tetap foto.
2. Field baru `anim_at` (detik): panel animasi baru muncul setelah N detik dalam adegan, supaya foto sempat terlihat dan animasi sinkron dengan kalimat yang sedang diucapkan (ambil waktu kata dari keluaran `timing`).
3. Animasi baru di `engine/explain.py`: `baki`, `bibit`, `cakar`, `pelampung`, `baris` (contoh lengkap: `config_contoh_mesin_tanam_padi.json`). Tiap animasi digambar dengan kode untuk satu mekanisme; **bila mekanisme topik baru belum ada, tulis fungsi `a_nama(P, tl, dur)` baru** (lihat `a_cakar`, `a_pelampung` sebagai pola), daftarkan di `ANIMS`, `_DRAW`, dan `sfx_events`.
4. Layout aman panel: teks di y < 620, jangan klaim angka/jumlah yang tidak ada di naskah (mis. jumlah baris); beri label "PERKIRAAN" untuk perbandingan angka.
5. Tema efek baru `pertanian` di `styles.json`.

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

**(Sejak 23 Nov 2026 tinggal 2 jangkar; poin 3 di bawah dicabut) JANGKAR IDENTITAS yang TIDAK BOLEH berubah** (supaya akun tetap dikenali): (1) end card hitam-emas + handle + FOLLOW,
(2) font Poppins dan tag "BAPAK GAPTEK" di atas, (3) karakter/sapaan Bapak Gaptek (pria Indonesia berusia lanjut, rambut abu-abu, kumis,
kacamata bulat) dan penutup VO "Follow Bapak Gaptek, biar teknologi nggak bikin bingung."

**Pola interupsi otomatis:** di dalam satu video, bingkai berganti ke `frame_alt` tiap ±9 detik (pada batas adegan), adegan hook memakai
`frame_hook`, adegan penutup `frame_end`. Tidak perlu diatur manual.

## 1. Aturan keras
1. **Fakta, bukan fiksi.** Cek premis topik. Bila premis user kurang tepat, **koreksi dengan sopan di awal** lalu sesuaikan angle. Pakai
   angka pembulatan ("sekitar"). Bila ada web search, cek angka penting. Jangan masukkan klaim yang tidak yakin.
2. **Hook kuat di 3 detik pertama** = pernyataan mengejutkan + angka/fakta nyata.
3. Naskah per adegan: 1-2 kalimat pendek (±6-12 detik), satu ide per adegan, bahasa lisan. **Tiap kalimat diakhiri . ? !** (sinkron subtitle
   memakai jeda antar kalimat). Adegan terakhir = penutup bervariasi (lihat ATURAN TERBARU). **Maks 10 adegan**, total ±50-100 detik.
4. Prompt gambar: tanpa merek/IP/orang nyata, **tanpa teks/logo** di gambar.
5. Yang merekam voice over adalah **user sendiri**. Claude hanya menulis naskah.
6. Jangan menulis prosa panjang untuk hal yang bisa singkat. Beri langkah berikutnya yang jelas di akhir tiap fase.

## 2. ALUR KERJA

### FASE 0 — Pilih gaya hari ini (selalu pertama)
1. Cari riwayat: `bash prepare_inputs.sh` menampilkan `style_history.json` bila user mengunggahnya. Bila tidak ada, cek memori (jika ada tool memori),
   atau tanyakan singkat: "3 video terakhir pakai gaya apa?" (cukup nama pack). Bila user tak tahu, lanjut tanpa riwayat.
2. Undi: `python3 pick_style.py --history-file <style_history.json atau --history "pack1,pack2,pack3"> --topic "<jenis topik>" --save /mnt/user-data/outputs/style_history.json`
   Isi `--topic` dengan **frasa topik lengkap** (mis. "cara kerja roket yang bisa dipakai lagi"): dipakai memberi bobot pack DAN mendeteksi tema untuk memilih pembuka hook (v3.1). Kata jenis (keamanan, tips, sains, cerita, fakta unik, epik) tetap boleh. `--mode mix` = acak sumbu bebas (jarang dipakai; ±1 dari 4 video).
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
   **v3.1:** cek juga baris `EFEK adegan` / `PEMBUKA HOOK` di keluaran `timing`; tambahkan `fx2` (titik cahaya) dan `pills` bila perlu (bagian 3b), lalu `preview` pada detik adegan berefek.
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
 "topic": "cara kerja roket yang bisa dipakai lagi",   // v3.1: teks topik (dipakai mendeteksi tema efek & memilih pembuka hook)
 "fx_level": "normal",                                    // v3.1: off | hemat | normal | kaya (default normal)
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
   "fx2":"off",                                                                  // v3.1 opsional: "off" | {"glow":{"x":0.5,"y":0.8,"warna":"api"},"percikan":{},"sweep":{"mulai":1.2}} (manual menggantikan otomatis)
   "pills":[["kata_pemicu","Tahap 1\\n(booster)",0.5,0.45]],                     // v3.1 opsional: label pil emas di posisi (x,y) 0-1 pada frame; muncul saat kata diucapkan
   "label":"MITOS", "step":2, "time":"08.15", "who":"anak", "num":3, "big":{"value":"603","unit":"KM/JAM"}}   // badge format (bagian 4)
 ]
}
```
Chip: judul ≤ 22 karakter huruf besar, sub ≤ 36; maks 2 per adegan; hindari panah (→) dan simbol langka. Adegan terakhir: chip `cta` di kata ajakan penutup (lihat ATURAN TERBARU).

## 3b. Efek bersyarat, pil, dan pembuka hook (v3.1)
**Otomatis (tidak perlu config):** `build.py config timing` mencetak `EFEK adegan N: otomatis tema=... -> [efek]`, `PEMBUKA HOOK` dan `tema topik`.
Aturan: tema dideteksi dari teks adegan + judul chip; hanya `fx_level` x jumlah adegan yang diberi efek (normal = 60% adegan, hemat 35%, kaya 90%);
adegan penutup (CTA) tidak diberi efek; tema yang sama berturut-turut otomatis divariasikan. Daftar tema & kata kunci boleh diubah di `styles.json`.

| Efek | `jenis` | Parameter opsional |
|---|---|---|
| cahaya dasar/ujung/tepi/titik | `glow` | `warna` (api, merah, cyan, biru, hijau, kuning, putih, magenta, aksen), `mode` (bawah, atas, tepi, titik), `x`,`y`,`r`,`lonjong` (untuk titik), `kuat` |
| lens flare anamorfik | `flare` | `warna`, `x`,`y`, `kuat` |
| sapuan cahaya | `sweep` | `warna`, `mulai` (detik dalam adegan), `kuat` |
| partikel | `bintang`, `debu`, `percikan` (`x`,`y` asal), `hujan`, `gelembung`, `bit` | `kuat` |
| paralaks semu (tepi bergeser pelan, hanya bingkai `full`) | `parallax` | `kuat` |

**Kapan perlu manual (`fx2`)?** Setelah melihat gambar user: efek otomatis bersifat umum (cahaya dari tepi). Bila ada titik cahaya yang jelas (api mesin, lampu, layar menyala,
matahari), beri `glow` mode `titik` + `x`,`y` tepat di titik itu, dan `percikan` dengan `x`,`y` yang sama. Cek dengan `preview`. Bila gambar sudah penuh efek cahaya (flare/glow bawaan AI),
beri `"fx2":"off"` di adegan itu agar tidak dobel. Koordinat `x`,`y` = posisi pada frame akhir (0-1), bukan pada gambar asli (penting untuk bingkai selain `full`).

**Label pil (`pills`)**: seperti di video roket v5; teks pendek, boleh 2 baris dengan `\n`, diletakkan dekat objek yang disebut. Maks 2 per adegan, jangan menutupi subtitle.

**Pembuka hook** (`style.hook_fx`): getar, dorong, tarik, denyut, buka, kilat, glitch, iris, tenang. **Teks hook** (`style.hook_text`): slam, naik, kiri, zoomin.
Pratinjau semuanya: `python3 build.py config hooks` -> `work/hooks.png`. Pratinjau efek: `python3 build.py config fx` -> `work/fx.png`.
Jangan menimpa nilai dari `pick_style.py` kecuali user meminta; simpan keduanya di `style_history.json` (otomatis lewat `--save`).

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

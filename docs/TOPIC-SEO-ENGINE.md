# Topic & SEO Engine — roadmap bertahap

Branch: `feat/topic-seo-engine` (cabang dari `main` setelah merge cover slide).
Empat tahap, masing-masing commit + uji terpisah:

| Tahap | Isi | Status |
|---|---|---|
| **A** | Tren jadi sinyal pemilihan topik (`src/trends.py`) | ✅ selesai |
| **B** | Weekly shortlist kandidat topik sebelum dikembangkan per hari | ✅ selesai |
| **C** | Grounding `kata_kunci_seo` via Google Suggest (gratis, tanpa API key) | ✅ selesai |
| **D** | Perketat penempatan SEO + specific_topic wajib + audit kata kunci di Telegraph | ✅ selesai |

---

## Tahap A — `src/trends.py`

### Masalah yang diperbaiki
Sebelumnya Tavily hanya dipakai untuk **satu hari** kategori `info_terkini` dengan query
statis, dan hasilnya tidak mempengaruhi pemilihan topik. Urban Stories tidak punya
sinyal eksternal sama sekali.

### Cara kerja
- Beberapa query per engine (`TREND_QUERIES`), `topic="news"`, `time_range="week"`.
- Tiap hasil diberi **bobot kemutakhiran**: ≤3 hari = 1.0, ≤7 = 0.7, ≤14 = 0.45,
  >14 = 0.25, tanpa tanggal = 0.8 (karena pencarian sudah dibatasi seminggu).
- Frasa 2–3 kata lintas judul diakumulasi bobotnya; yang tertinggi = "sedang ramai".
- `build_trends_block()` menghasilkan blok teks yang ditempel ke prompt sistem
  (`_carousel_system`) lewat `ctx.trends_block`, lengkap dengan aturan pakainya:
  utamakan tren untuk hari info, jangan memaksakan bila tidak nyambung.

### Degradasi (penting)
Bila `TAVILY_API_KEY` tidak ada atau `TRENDS_ENABLED=0`, semua fungsi mengembalikan
keadaan kosong dan **perilaku sistem persis seperti sebelum fitur ini** — tidak ada
perubahan diam-diam. Kegagalan jaringan Tavily juga ditelan (`try/except`), tidak
menggatalkan planner.

### Saklar env
```
TRENDS_ENABLED=1   # default; set 0 untuk mematikan tanpa deploy ulang
```

### Uji yang dijalani
- Unit: skor frasa pada data sintetis (frasa berulang + beda umur) → urutan benar.
- Integrasi: 5 pengambilan nyata (3 tech, 2 urban) → blok selalu terisi (12 & 5–8 sumber).
- Degradasi: saklar mati dan tanpa API key → blok kosong.

---

## Tahap B — kandidat topik mingguan (weekly shortlist)

### Masalah yang diperbaiki
Sebelumnya topik lahir langsung per-hari dari Gemini tanpa kandidat pool lintas-hari.
Koherensi mingguan dan penyebaran tema bergantung keberuntungan; dedup hanya menangkap
kemiripan setelah fakta.

### Cara kerja
1. `_generate_weekly_shortlist()` memanggil Gemini sekali (maks 2 percobaan) untuk
   menghasilkan **8-10 kandidat topik** beserta alasan dan saran kategori, dengan masukan:
   blok tren (tahap A), daftar hari+kategori minggu itu, dan riwayat topik.
2. `_validate_shortlist()` menolak: kandidat < jumlah hari+1, judul di luar 3-12 kata,
   mirip topik lama (ratio >= 0.6), atau mirip kandidat lain di daftar yang sama.
3. Daftar lolos disimpan ke `ctx.weekly_candidates` dan ditempel ke prompt sistem sebagai
   "KANDIDAT TOPIK MINGGU INI": pilih satu per hari, jangan dipakai dua kali.
4. Penegakan di `_validate_carousel_day`:
   - kandidat yang **sudah dipakai hari lain** di batch sama = hard error;
   - topik yang **melenceng jauh** dari semua kandidat (ratio < 0.45) = warning, yang
     oleh loop retry existing dipakai sebagai umpan perbaikan (terbatas MAX_ATTEMPTS).
5. `accept_day()` menandai kandidat yang terpakai ke `ctx.weekly_used`.

### Degradasi
- Regenerate 1 hari (`specific_topic`) dan batch < 3 hari **melewati** shortlist sepenuhnya.
- Kegagalan shortlist ditelan (`try/except`) -> `weekly_candidates` kosong -> perilaku lama.

### Uji yang dijalani
- Shortlist nyata: 8-9 kandidat spesifik dan bervariasi, jumlah >= hari+1.
- Validator: duplikat kandidat ditolak; jumlah kurang ditolak.
- End-to-end 3 hari (tech): 9 kandidat -> 3 plan v2, slide=prompt; hari yang melenceng
  dari kandidat terlihat diminta memperbaiki lalu konvergen.


---

## Tahap C — grounding kata kunci via Google Suggest

### Masalah yang diperbaiki
`kata_kunci_seo` sebelumnya murni tebakan Gemini; tidak ada jaminan frasa itu benar-benar
diketik orang di kolom pencarian.

### Cara kerja
- `src/seo.py` memanggil endpoint autocomplete Google (`suggestqueries`, client=firefox,
  hl=id) — **gratis, tanpa API key**.
- `build_keyword_hints()` mengambil frasa nyata per topik. Karena autocomplete tidak
  menjawab kalimat panjang, seed dipendekkan bertahap (utuh → 6 kata → 4 kata) sampai
  ada saran kembali.
- Blok hints disuntikkan ke prompt sistem (`ctx.keyword_hints_block`) **sebelum** Gemini
  menulis caption/thread, dengan aturan: pilih `kata_kunci_seo` dari frasa nyata bila ada
  yang cocok. Grounding sengaja TIDAK dilakukan sesudah jadi, karena validator mewajibkan
  `kws[0]` muncul persis di 200 karakter pertama caption dan di tweet 1-2; mengganti frasa
  setelah caption tertulis akan membatalkan kewajiban itu dan memicu retry sia-sia.
- `plan["kata_kunci_seo"]` kini ikut dikembalikan (metadata) supaya grounding bisa diaudit
  dan dipakai ulang tahap D tanpa memanggil Gemini lagi. Tidak masuk database (whitelist
  `_normalize_plan_keys` tidak berubah).

### Degradasi
`SEO_SUGGEST_ENABLED=0`, tanpa jaringan, atau endpoint diblokir -> semua fungsi kosong dan
perilaku = perilaku lama.

### Uji yang dijalani
- Unit: suggest frasa umum berisi frasa itu sendiri; `is_grounded` true untuk frasa umum,
  false untuk frasa acak; saklar mati -> kosong.
- Prefix fallback: kalimat 9 kata yang semula kosong kini menghasilkan hints.
- End-to-end 3 hari: hints termuat, dan `kws[0]` ketiga hari **terground** (YA).


---

## Tahap D — pengetatan penempatan SEO + specific_topic wajib

### D1. Kata kunci utama wajib di TWEET 1
Sebelumnya "tweet 1 atau 2" (llm hard, urban soft). Kini **WAJIB di tweet 1** di kedua
engine (hard error), dan prompt thread disesuaikan agar konvergen ("tweet 1 atau 2"
dihapus dari instruksi). Alasan: tweet pertama yang paling sering tampil di preview
dan penelusuran Twitter/X.

### D2. specific_topic dijadikan wajib (keputusan agent)
Sebelumnya `specific_topic` hanya anjuran lunak di prompt sehingga regenerate bisa
diam-diam menghasilkan topik lain. Kini `_validate_carousel_day` menolak (hard) bila
topik tidak mencakup >= 60% kata inti `specific_topic`, lewat helper `_topic_covers()`
yang **tahan parafrase** (membandingkan himpunan kata inti, bukan string penuh), sehingga
Gemini tetap bebas merapikan judul tanpa dihukum karena perbedaan kata sambung.
Berlaku di kedua engine.

### D3. Audit kata kunci di Telegraph
Telegraph di project ini adalah **dokumen rencana mingguan internal** (satu artikel per
batch, dikirim ke Telegram untuk review), bukan artikel publik per-hari — jadi
keyword-stuffing judul tidak memberi nilai dan justru membuat dokumen tim aneh.
Sebagai gantinya tiap blok hari kini menampilkan baris **"Kata kunci: ..."** dari
`plan["kata_kunci_seo"]` (metadata tahap C), supaya grounding SEO bisa diaudit di tempat
tim sudah bekerja. Plan lama tanpa field itu tetap dirender normal.

### Uji yang dijalani
- Unit `_topic_covers`: parafrase dekat diterima, topik berbeda ditolak.
- Unit Telegraph: baris Kata kunci muncul; plan lama tanpa field tidak error.
- E2E regenerate dengan specific_topic: topik hasil **persis mematuhi** topik yang diminta.
- Catatan jujur: pada satu run, penempatan kws[0] di tweet 1 masih bisa lolos lewat jalur
  best-effort (ekor retry yang memang ada di codebase ini untuk semua aturan); prompt
  thread sudah diperketat untuk memperkecil ekor tersebut.

---

## Anti-slop (paket `AI_TELLS` + `scripts/slop_score.py`)

Sumber pola: Wikipedia *"Signs of AI writing"* (CC BY-SA), `blader/humanizer` (MIT),
dan poros penilaian prose-linter (plain words / human voice / structure / cleanliness),
dipetakan ke padanan bahasa Indonesia dan persona brand.

- `AI_TELLS_HARD` (14 pola regex): muncul di slide/caption/thread = hard error validator
  (llm & llm_urban). Contoh: "turut meramaikan", "membuka wawasan", "perlu diketahui",
  "tak dapat dipungkiri", "menghadirkan solusi", "secara signifikan", "diharapkan dapat".
- `AI_TELLS_SOFT` (7 pola): peringatan, tidak membatalkan.
- `scripts/slop_score.py <mulai> <akhir>`: skor 0-100 per draft (sadar-persona: poros
  suara bapak = orang-pertama + kosakata warung; poros suara urban = spesifisitas
  nama/tahun + bebas bahasa brosur). Alat ukur tren mingguan, bukan gerbang.
- Baseline setelah pemasangan: bapakgaptek 86.5, Urban Stories 87.9.

---

## Kebijakan tema HP (keputusan owner, 2026-11-01)

- Maksimal **2 hari bertema HP/aplikasi per minggu** untuk bapakgaptek.
- **Hari Senin dilarang** bertema HP (mulai minggu dengan subjek teknologi yang lebih luas).
- Penegakan tiga lapis:
  1. `_assign_categories_for_days`: slot Senin tidak diberi `tips_hp`.
  2. Validator (`llm.py`): topik ber-subjek HP (`HP_SUBJECT_RE`) pada Senin atau saat
     kuota minggu itu sudah 2 = hard error.
  3. `run_planner.py` jaring C4 pasca-batch: memeriksa hasil akhir terhadap DB minggu
     yang sama dan mengganti hari pelanggar via regenerate berjangkar `NON_HP_ANCHORS`.
- Subjek HP dideteksi dari topik + 3 slide pertama (hp/ponsel/whatsapp/aplikasi/
  layar/cache/memori internal/notifikasi/android/iphone).

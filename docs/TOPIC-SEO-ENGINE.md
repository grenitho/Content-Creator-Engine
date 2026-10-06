# Topic & SEO Engine — roadmap bertahap

Branch: `feat/topic-seo-engine` (cabang dari `main` setelah merge cover slide).
Empat tahap, masing-masing commit + uji terpisah:

| Tahap | Isi | Status |
|---|---|---|
| **A** | Tren jadi sinyal pemilihan topik (`src/trends.py`) | ✅ selesai |
| **B** | Weekly shortlist kandidat topik sebelum dikembangkan per hari | ⏳ |
| **C** | Grounding `kata_kunci_seo` via Google Suggest (gratis, tanpa API key) | ⏳ |
| **D** | Perketat penempatan SEO + judul/slug Telegraph per artikel | ⏳ |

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

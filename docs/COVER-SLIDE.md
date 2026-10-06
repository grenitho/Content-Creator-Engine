# Cover Slide (Slide 1 = Judul Hook)

Fitur ini membuat slide gambar pertama carousel menjadi **slide sampul**: judul besar
yang membuat orang penasaran untuk menggeser, bukan kalimat narasi.

- **Urban Stories** (`urban_stories`) → gaya **poster**: judul raksasa di TENGAH frame,
  seluruh frame digelapkan dengan `Image.alpha_composite` (sinematik).
- **Tech Bapak** (`tech_bapak`) → gaya **majalah**: judul raksasa di band gradient bawah,
  satu keluarga dengan slide lainnya.

Narasi tidak hilang: hook lama pindah ke slide 2, dan seluruh validator/`_slide_role`/
hook-history **tidak berubah** karena `slide_texts` dari Gemini tetap naratif.
Penyisipan cover terjadi di **satu titik**: `_run_pipeline` (llm.py & llm_urban.py).

---

## 1. Struktur data & `slide_schema_version`

| Versi | Arti | `slide_texts[0]` |
|---|---|---|
| 1 | struktur lama | hook narasi |
| 2 | struktur baru | judul cover (kapital); hook narasi di index 1 |

Kolom `slide_schema_version` (smallint, default 1) ditambahkan lewat migration
`supabase/migrations/20261006_cover_slide_schema_version.sql`.
Default 1 membuat **seluruh baris lama aman tanpa migrasi data**: executor merender
baris lama persis seperti sebelumnya (`has_cover=False`).

## 2. Urutan rollout (WAJIB)

1. **Jalankan migration SQL** di Supabase SQL Editor.
2. Review & merge branch `feat/cover-slide` ke `main`.
3. Workflow berikutnya otomatis memakai struktur baru. Baris `draft` lama (versi 1)
   tetap dirender dengan layout lama sampai diganti/regenerate.

Tanpa langkah 1, insert dari planner akan gagal karena kolom belum ada
(itu sengaja: lebih baik gagal terang daripada data salah struktur).

## 3. Konfigurasi per-engine

Semua angka cover ada di `ENGINE_PROFILES[engine]["cover"]` (`src/image_gen.py`),
bukan di dalam logika render — engine baru cukup menambah entri profil:

```python
"cover": {
    "style": "poster" | "band",
    "font_ratio": 0.115,        # ukuran font x sisi pendek kanvas
    "dim_opacity": 120,         # hanya style poster (0 terang .. 255 gelap)
    "vignette": True,           # hanya style poster
    "band_height_ratio": 0.46,  # hanya style band
    "max_width_ratio": 0.84,
    "bottom_margin_ratio": 0.12,# hanya style band; makin besar = judul makin naik
    "hint": True,               # "geser untuk membaca ›" di dasar cover
}
```

## 4. Perilaku Gemini & normalisasi

- Field baru `judul_cover` (3-8 kata, KAPITAL, tanpa tanda baca) di skema `CarouselDay`.
- Prompt melarang menaruh judul di `slide_texts`; namun bila Gemini tetap
  menaruhnya sebagai `slide_texts[0]`, validator **menormalisasi** (membuang duplikat)
  alih-alih memicu retry — menghemat kuota Gemini.
- Scene gambar untuk cover diberi penanda `[SAMPEL/COVER: ...]` di `_scene_user`, dan
  aturan panjang-adegan + grounding `frasa_slide` di `_validate_scenes` **dikecualikan**
  hanya untuk scene index pertama bila `cover_first=True`.

## 5. Catatan implementasi (kenyaan yang ditemukan saat audit)

- `ImageDraw.rectangle(..., fill=(0,0,0,180))` TIDAK menghasilkan transparansi pada
  gambar RGBA: nilai piksel ditimpa, dan channel alpha dibuang saat
  `convert("RGB").save(...)` (JPEG). Karena itu render poster memakai
  `Image.alpha_composite`, pola yang sama dengan `_draw_bottom_gradient_band`.
- Jumlah gambar per carousel bertambah 1 (cover) → biaya/waktu generate naik sesuai.
- `thread_image_prompt` tetap memakai scene narasi pertama (index 1 bila ada cover),
  bukan scene sampul, supaya pembuka thread tidak berubah karakter.

## 6. Uji yang sudah dijalani

- Render unit: `_overlay_text_on_image(is_cover=True/False)` untuk kedua engine.
- E2E tanpa DB: `regenerate_single_day` (tech & urban) → assert versi=2,
  `len(slide_texts) == len(image_prompts)`, cover kapital 3-8 kata →
  `generate_images(..., has_cover=True)` sukses 7/7 gambar per engine.
- Verifikasi posisi teks via statistik piksel: cover urban pusat vertikal 0.52
  (tengah), cover tech 0.86 dan slide narasi 0.77 (bawah); std > 50 (bukan kotak pekat).

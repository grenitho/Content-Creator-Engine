# 📌 PROJECT PROGRESS & CHECKPOINT

**Terakhir Diperbarui:** 9 November 2026
**Status Proyek:** Fase Stabilisasi (Menunggu Uji Coba Seminggu)
**Repo:** Private (Target: Public Core Engine)

---

## 1. RINGKASAN MASALAH YANG SUDAH DISELESAIKAN (Minggu Ini)

### A. Bug "Hilang 2-3 Hari" pada Weekly Planner
- **Akar Masalah:** `ValidationError` tidak diimpor di `llm_urban.py` dan `llm.py` (menyebabkan crash saat validasi). Selain itu, logika *Jaring Pengaman* di `_generate_carousels` (llm.py) langsung melempar error dan menghentikan seluruh batch jika satu hari gagal.
- **Solusi:** 
  1. Menambahkan `ValidationError` ke import pydantic.
  2. Membungkus logika jaring pengaman dengan `try/except` agar tidak menjatuhkan seluruh batch.
  3. Menambahkan notifikasi Telegram otomatis di `run_planner.py` jika ada tanggal yang gagal, agar tidak hilang diam-diam.
- **Status:** ✅ Berhasil (7 hari penuh untuk Urban, 6 hari untuk Bapak Gaptek pada run terakhir).

### B. Bug "Fakta Fiksi / Halusinasi"
- **Akar Masalah:** Gemini kelebihan beban (Instruction Overload) karena harus mencari topik, menulis script, dan memvalidasi fakta dalam satu waktu.
- **Solusi Sementara:** 
  1. Membatasi history topik di prompt (dari 40 menjadi 15).
  2. Memaksa AI memilih dari kandidat mingguan, bukan mengarang bebas.
  3. Membuat "Pintu Darurat": Jika AI gagal 2x karena topik duplikat, sistem mengosongkan history dan memaksa AI memilih dari `TECH_INFO_TOPIC_BANK`.
- **Status:** ✅ Berhasil (Regenerate tanggal 14 Nov sukses besar).

---

## 2. ARSITEKTUR SAAT INI (V1 - Monolitik)
- **Weekly Planner (Sabtu):** Mencari topik, menulis carousel, menulis thread, membuat prompt gambar, menyimpan ke Supabase. (Terlalu berat).
- **Regenerate (Manual):** Menimpa 1 hari spesifik jika ada revisi.
- **Daily Executor (Harian):** Mengambil script dari Supabase, generate gambar via Cloudflare, menjahit carousel, kirim ke Telegram.

---

## 3. BLUEPRINT SELANJUTNYA (V2 - Core vs Extension & 3-Tahap)
*Catatan: Jangan eksekusi ini sebelum sistem V1 stabil selama 1-2 minggu.*

### FASE 1: Keamanan (Core vs Extension)
- **Tujuan:** Menjadikan repo GitHub **Public** agar GitHub Actions gratis tanpa batas, tanpa membocorkan API Key dan Persona.
- **Tindakan:** 
  - Pindahkan semua kode ke Repo Public (Mesin).
  - Pindahkan semua data (API Key, Persona, Supabase URL) ke GitHub Secrets & Supabase (Data).
  - Pastikan tidak ada *hardcode* nama brand di Python.

### FASE 2: Sistem 3-Tahap (Multi-Tenant)
- **Tujuan:** Memisahkan Riset (Planner) dan Penulisan (Writer) agar kualitas konten lebih baik dan bebas halusinasi fakta.
- **Tindakan:**
  1. **Database:** Buat tabel `content_ideas` (Gudang Fakta).
  2. **Researcher (Sabtu 10:00):** Hanya mencari topik & fakta via Tavily, simpan ke `content_ideas`. Tanpa menulis script.
  3. **Writer (Sabtu 12:00):** Ambil fakta dari `content_ideas`, tulis script (carousel, thread, prompt gambar) tanpa mengarang fakta baru, simpan ke `content_plans`.
  4. **Executor (Harian 08:00):** Hanya menjahit gambar dan teks yang sudah jadi.

### FASE 3: Video Engine (Revideo/Remotion)
- **Tujuan:** Mengubah carousel menjadi video motion/hyperframe.
- **Tindakan:**
  - Gunakan **Revideo** (Open Source, MIT License, berbasis TypeScript/Node.js) di GitHub Actions.
  - Gemini akan menulis file komposisi `.ts` berdasarkan script carousel.
  - Render video otomatis dan unggah ke Telegram/YouTube.

---

## 4. DAFTAR FILE UTAMA SAAT INI
- `src/llm.py` : Otak utama (v13, sudah dipatch pintu darurat topik).
- `src/llm_urban.py` : Otak khusus Urban Stories.
- `src/db.py` : Interaksi Supabase (sudah mendukung insert-if-absent).
- `scripts/run_planner.py` : Script Weekly Planner.
- `scripts/run_regenerate.py` : Script Regenerate (sudah diizinkan insert tanggal kosong).
- `scripts/run_executor.py` : Script harian.

---

## 5. INSTRUKSI UNTUK AI DI CHAT BARU
"Tolong baca `progress.md` dan `blueprint.md`. Kita sedang dalam masa stabilisasi sistem V1. Jangan ubah kode apa pun sampai saya memberi instruksi. Jika saya meminta memulai V2, kita mulai dari FASE 1 (Keamanan Repo)."
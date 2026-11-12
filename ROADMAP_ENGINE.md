# 🗺️ ROADMAP JANGKA PANJANG ENGINE (V2 & V3) - DETAIL EKSEKUSI

Dokumen ini adalah "peta besar" proyek. AI di chat baru WAJIB membaca ini agar tidak bingung dengan arah pengembangan.

## FASE 1: KEAMANAN REPO (SELESAI - 9 Nov 2026)
- Repo sudah Public.
- Rahasia pindah ke GitHub Secrets & Supabase.
- Kode Python sudah bebas *hardcode* brand (tagline, hashtag, persona, query pencarian ada di database).

## FASE 2: SISTEM 3-TAHAP (SEDANG BERJALAN - Nov 2026)
**Tujuan:** Memisahkan Riset & Penulisan agar bebas halusinasi fakta.

### 2.1. Skema Database (SELESAI)
- Tabel baru: `content_ideas` (Gudang Riset).
- Tabel baru: `content_history` (Memori lama).
- `content_plans` punya kolom `idea_id`.

### 2.2. The Researcher (SELESAI)
- File: `scripts/run_researcher.py`.
- Tugas: Cari topik & fakta via Tavily → simpan ke `content_ideas` (status `pending`).
- Trigger: Workflow `weekly-researcher.yml`.

### 2.3. The Writer (SEDANG DIUJI)
- File: `scripts/run_writer.py` (mode **"Worker Ant"**).
- Tugas: Ambil **1 ide** dari `content_ideas` → tulis script lengkap (carousel, caption, thread, prompt gambar) → simpan ke `content_plans` → tandai ide `written` → berhenti.
- Fitur: Rotasi API Key (`GEMINI_API_KEY` & `GEMINI_API_KEY_2`) sudah aktif di `llm.py` & `llm_urban.py`.
- Trigger: Workflow `weekly-writer.yml` (dipicu manual atau via cron-job.org tiap 1 jam).
- **Status Uji Coba:** Sedang berjalan. Target stabil: 1-2 minggu.

### 2.4. The Executor (SUDAH ADA, PERLU PENYESUAIAN KECIL)
- File: `scripts/run_executor.py`.
- Tugas: Ambil script dari `content_plans` → buat gambar → kirim ke Telegram.
- Trigger: Workflow `daily-executor.yml`.
- **Perlu Diperbaiki:** Pastikan Executor bisa membaca kolom `photo_queries` dari `content_plans` (jika ada) untuk mencari foto nyata sebelum fallback ke generator.

## FASE 3: REFACTOR TOTAL & VIDEO ENGINE (RENCANA - Des 2026+)
*Catatan: Jangan eksekusi FASE 3 sebelum FASE 2 stabil.*

### 3A: Peleburan `llm.py` & `llm_urban.py` → `src/engine.py`

**Tujuan:** Menghilangkan duplikasi kode. Satu mesin untuk semua tipe brand.

**Langkah Teknis:**
1. **Database:** Tambah kolom `engine_profile` di tabel `brands` (TEXT, default 'tech'). Isi dengan 'tech' untuk Bapak Gaptek dan 'story' untuk Urban Stories.
2. **Buat `src/engine.py`:** File baru yang berisi:
   - `ENGINE_PROFILES = { "tech": {...}, "story": {...} }` (berisi aturan validator, prompt, safety settings).
   - Fungsi `generate_script_from_facts()` yang menerima parameter `engine_profile`.
3. **Hapus `llm.py` & `llm_urban.py`:** Setelah `engine.py` terbukti bekerja, hapus kedua file lama.
4. **Update `run_writer.py`:** Ganti import `llm_engine` dengan `from src import engine`.
5. **Update `run_researcher.py`:** Ganti import `llm_engine` dengan `from src import engine` (jika Researcher butuh generate script, meski saat ini tidak).
6. **Uji Coba:** Jalankan Writer untuk kedua brand. Pastikan hasilnya sama bagusnya dengan versi lama.

### 3B: Video Engine (Revideo)

**Tujuan:** Mengubah carousel menjadi video motion/hyperframe.

**Langkah Teknis:**
1. **Environment:** Tambahkan setup Node.js di `weekly-writer.yml` atau workflow baru `video-renderer.yml`.
2. **Folder `video_engine/`:** Berisi package.json, tsconfig.json, dan template komposisi Revideo.
3. **`src/video_renderer.py`:**
   - Ambil `slide_texts` dan `image_prompts` dari `content_plans`.
   - Panggil Gemini untuk menulis file komposisi `.ts` (motion graphics).
   - Jalankan `npx revideo render` di GitHub Actions.
4. **Upload:** Kirim video ke Telegram/YouTube.
5. **Trigger:** Setelah Executor selesai, jalankan Video Renderer.

### 3C: Multi-Tenant SaaS (Masa Depan)

**Tujuan:** Membuka layanan untuk publik.

**Langkah Teknis:**
1. **Master Bot Telegram:** Bot tunggal untuk pendaftaran user umum.
2. **BYOK (Bring Your Own Key):** User memasukkan Gemini API Key sendiri via bot.
3. **Webhook Listener:** Deploy ke Vercel/Cloudflare Workers (free tier) untuk menerima perintah Telegram real-time.
4. **Billing:** Integrasi dengan Stripe/Xendit (opsional).

## 📌 ATURAN KOLABORASI DENGAN AI
1. **Zero-Cost & Serverless:** Semua solusi harus gratis dan tanpa server fisik.
2. **Full Code Only:** Setiap revisi, AI WAJIB memberikan *full code* utuh (bukan snippet/diff).
3. **Multi-Tenant Awareness:** Kode Python harus selalu *looping* baca dari tabel `brands`, bukan *hardcode*.
4. **Konsistensi Persona:** Prompt Gemini dan output caption harus menjaga nada `persona_prompt` masing-masing brand.
5. **Jangan Eksekusi FASE 3 Sebelum FASE 2 Stabil:** Sistem V1/V2 yang sedang jalan harus diuji minimal 1-2 minggu sebelum refactor besar.
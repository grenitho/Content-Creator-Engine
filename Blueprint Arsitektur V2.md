# BLUEPRINT ARSITEKTUR V2: MULTI-TENANT, 3-TAHAP & VIDEO ENGINE

## 0. Konsep Utama: Core vs Extension & Multi-Tenant
Agar efisien, kita memisahkan **"Mesin" (Core)** dan **"Data" (Extension)**.
* **Core (Repo Public):** Berisi kode Python/Node.js murni untuk riset, penulisan, dan rendering video. Tanpa data rahasia. Ini membuat GitHub Actions bisa berjalan **gratis tanpa batas**.
* **Data (Supabase & GitHub Secrets):** Berisi API Key, Persona Brand (Bapak Gaptek/Urban Stories), dan Database. Semua rahasia aman karena tersimpan di luar kode publik.
* **Multi-Tenant:** Satu mesin Python akan melakukan *looping* (`for brand in db.get_active_brands():`). Menambah brand baru hanya perlu menambah baris di tabel Supabase, tanpa mengubah kode.

---

## FASE 1: Perombakan Database (Fondasi)
Memisahkan Gudang Riset dan Gudang Script agar Planner dan Writer bisa bekerja terpisah.

**Tindakan:**
1. Buat tabel baru bernama `content_ideas` (Gudang Riset).
   - Kolom: `id`, `brand_id`, `tanggal_rencana`, `topik_kasar`, `fakta_inti` (JSONB), `sumber_urls` (JSONB), `status` (pending/written).
2. Tabel `content_plans` (Gudang Script) tetap ada. Tambahkan kolom `idea_id` sebagai penghubung.
3. **Keamanan:** Pastikan semua kredensial (API Key, Token Bot) disimpan di GitHub Secrets. Hapus semua *hardcode* persona dari kode Python (persona harus diambil dari tabel `brands` di Supabase).

---

## FASE 2: Membangun "The Researcher" (Planner Baru)
Dijalankan hari Sabtu jam 10 pagi. Tugasnya murni mencari topik dan fakta.

**Tindakan:**
1. Buat file `src/planner_agent.py`.
2. Loop semua brand aktif.
3. Gunakan Gemini + Tavily untuk mencari 7 topik dan **Fakta Inti** (poin penting dari internet) per brand.
4. **Jangan** minta AI membuat script.
5. Simpan hasil (Topik + Fakta) ke tabel `content_ideas` dengan status `pending`.
6. Kirim notifikasi Telegram: *"Riset minggu depan siap. Menunggu Writer bekerja."*

---

## FASE 3: Membangun "The Writer" (Agent Baru)
Dijalankan hari Sabtu jam 12 siang (2 jam setelah Planner). Tugasnya murni merangkai kata.

**Tindakan:**
1. Buat file `src/writer_agent.py`.
2. Ambil semua data dari `content_ideas` yang berstatus `pending`.
3. Loop setiap baris, panggil fungsi `generate_script_from_facts()` di `llm.py`. 
   - *Prompt khusus:* "Kamu adalah penulis. JANGAN mengarang fakta baru. Tulis carousel, thread, dan prompt gambar HANYA berdasarkan fakta ini: [data dari DB]".
4. Simpan script ke tabel `content_plans` dengan status `draft`.
5. Ubah status di `content_ideas` menjadi `written`.
6. Kirim artikel Telegraph (Review) ke Telegram masing-masing brand.

---

## FASE 4: Penyempurnaan "The Executor"
Dijalankan setiap hari jam 8 pagi. Tugasnya merakit gambar dan teks.

**Tindakan:**
1. Executor membaca dari `content_plans` (script yang sudah jadi).
2. Generate gambar via Cloudflare/Pollinations.
3. Jahit gambar dan teks.
4. Kirim ke Telegram.
5. Ubah status menjadi `done`.

---

## FASE 5: Video Engine (Fitur Baru)
Mengubah hasil carousel menjadi video motion/hyperframe.

**Tindakan:**
1. Tambahkan environment Node.js di GitHub Actions.
2. Buat folder `video_engine/`.
3. Buat `video_renderer.py` (Python) yang memanggil Gemini untuk menulis file komposisi `Revideo` (TypeScript).
4. Jalankan render video langsung di GitHub Actions (gratis).
5. Unggah hasil video ke Telegram/YouTube.

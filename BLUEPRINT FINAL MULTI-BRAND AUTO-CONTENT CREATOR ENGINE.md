# 🚀 BLUEPRINT FINAL: MULTI-BRAND AUTO-CONTENT CREATOR ENGINE

## 1. KONSEP & PERSONA (CONTOH BRAND UTAMA: "BAPAKGAPTEK")
**Brand Name:** bapakgaptek (Contoh brand pertama)
**Persona:** Pria milenial usia 40-an yang baru melek teknologi. 
**Karakteristik:** Polos, antusias, mudah kaget, rendah hati, dan *relatable*. 
**Gaya Bahasa:** Menggunakan frasa seperti *"Loh,", "Wah,", "Ternyata...", "Baru tahu saya..."*. Tidak menggurui, tidak sok tau.
**Target Audiens:** Mahasiswa, UMKM, pekerja kantoran, pebisnis pemula.

### 5 Pilar Konten (The Sweet Spot)
1. **🤖 AI Tools Praktis:** AI untuk orang awam tanpa coding (bikin logo, rangkum meeting).
2. **📱 Fitur Tersembunyi Apps:** Fitur di HP yang jarang disentuh (kirim file 2GB di WA, simpan rute di Maps).
3. **⚡ Produktivitas & Efisiensi:** Trik memangkas waktu kerja (Excel rekap struk, dikte suara di Docs).
4. **🛡️ Keamanan Digital Praktis:** Anti-penipuan online (cek link penipuan, password manager).
5. **🏪 Tools Gratis untuk UMKM/Bisnis:** Tools hemat uang/waktu (hapus background foto, kasir gratis).

*(Catatan: Engine ini dirancang untuk menampung brand lain dengan persona dan pilar konten yang berbeda, cukup dengan menambahkan baris baru di database).*

---

## 2. ARSITEKTUR SISTEM (100% FREE TIER, SERVERLESS, MULTI-TENANT)
Sistem ini tidak menggunakan server berbayar. Semua akun (brand) dikelola dalam satu ekosistem terpusat.

* **Automation Engine:** GitHub Actions (Menjalankan cron job dan script Python).
* **The Brain:** Gemini 1.5 Flash API (Menghasilkan ide, caption, dan prompt gambar dalam format JSON).
* **The Database (Multi-Tenant):** Supabase Free Tier (Menyimpan daftar brand, rencana konten, dan status).
* **The Renderer:** Pollinations.ai (Text-to-image gratis tanpa API key, resolusi 1080x1080px).
* **The Delivery (1 Bot = 1 Brand):** Telegram Bot API. Setiap brand memiliki Bot Telegram dan Chat ID-nya sendiri yang disimpan di database, bukan di GitHub Secrets.

---

## 3. STRUKTUR DATABASE (SUPABASE)

**Tabel 1: `brands` (Identitas & Konfigurasi Akun)**
*   `id` (UUID)
*   `brand_name` (Text, contoh: "bapakgaptek")
*   `persona_prompt` (Text): System prompt khusus untuk Gemini agar menjaga karakter brand.
*   `tg_bot_token` (Text): Token bot Telegram khusus brand ini.
*   `tg_chat_id` (Text): Chat ID tujuan untuk brand ini.
*   `is_active` (Boolean): Saklar on/off. Sistem hanya memproses brand yang `true`.

**Tabel 2: `content_plans` (Rencana Konten)**
*   `id` (UUID)
*   `brand_id` (UUID): Foreign key ke tabel `brands`.
*   `tanggal_rencana` (Date): Tanggal konten akan diposting.
*   `topik` (Text): Judul/tema konten.
*   `caption` (Text): Caption lengkap dengan hashtag & emoji.
*   `image_prompts` (JSONB): Array berisi 3-4 prompt bahasa Inggris untuk Pollinations.
*   `status` (Text): `draft`, `approved`, atau `done`.

---

## 4. ALUR KERJA (3 WORKFLOW DINAMIS / LOOPING)

### Workflow A: `weekly-planner.yml` (Otomatis)
* **Jadwal:** Setiap hari **Sabtu pukul 10:00 WIB**.
* **Fungsi:** 
  1. Python mengambil semua brand dari tabel `brands` di mana `is_active = true`.
  2. Python melakukan *looping*. Untuk setiap brand, Python memanggil Gemini menggunakan `persona_prompt` spesifik dari database untuk menghasilkan 7 ide.
  3. Menyimpan 7 ide tersebut ke `content_plans` dengan `brand_id` yang sesuai dan status `draft`.
  4. Mengirim notifikasi ringkasan ke masing-masing Chat ID Telegram brand.

### Workflow B: `regenerate-day.yml` (Manual / Human-in-the-Loop)
* **Trigger:** Manual oleh admin via GitHub UI (Tab Actions -> Run Workflow).
* **Input Form:** 
  1. `Pilih Akun` (Dropdown dari tabel `brands`)
  2. `Pilih Hari` (Senin - Minggu)
  3. `Topik Baru` (Opsional)
* **Fungsi:** Menimpa (overwrite) data di `content_plans` khusus untuk `brand_id` dan hari yang dipilih, lalu mengirim konfirmasi ke Telegram brand tersebut.

### Workflow C: `daily-executor.yml` (Otomatis)
* **Jadwal:** Setiap hari pukul **08:00 WIB**.
* **Fungsi:** 
  1. Python mengambil semua konten untuk "hari ini" dari `content_plans` (untuk semua brand aktif).
  2. Python melakukan *looping*. Untuk setiap konten, ia memanggil Pollinations.ai untuk generate gambar.
  3. Python mengirim carousel + caption ke Telegram menggunakan `tg_bot_token` dan `tg_chat_id` yang diambil dari tabel `brands`.
  4. Mengupdate status di Supabase menjadi `done`.

---

## 5. PRASYARAT & KONFIGURASI

**Disimpan di GitHub Secrets (Hanya 3 item):**
1. `GEMINI_API_KEY`
2. `SUPABASE_URL`
3. `SUPABASE_SERVICE_ROLE_KEY` (atau Anon Key, tergantung setup RLS)

**Disimpan di Tabel Supabase `brands`:**
1. `tg_bot_token` (Dibuat via @BotFather untuk setiap brand)
2. `tg_chat_id` (ID pribadi/admin untuk menerima notifikasi)
3. `persona_prompt` (Instruksi karakter untuk setiap brand)

---

## 6. ROADMAP V2 (MASA DEPAN / SAAS PUBLIK)
*Fitur ini TIDAK dibangun di MVP, hanya sebagai catatan arsitektur masa depan.*
* **Master Bot Telegram:** Bot tunggal untuk pendaftaran user umum.
* **Model BYOK (Bring Your Own Key):** User umum mendaftar via Telegram, sistem meminta mereka memasukkan Gemini API Key milik mereka sendiri agar tidak membebani kuota gratis admin.
* **Webhook Listener:** Memerlukan server kecil (atau Vercel/Cloudflare Workers free tier) untuk mendengarkan perintah Telegram secara *real-time*.

---

## 7. ATURAN KOLABORASI DENGAN AI (PENTING)
1. **Zero-Cost & Serverless:** Semua solusi harus tetap berada di skema 100% gratis dan tanpa server fisik.
2. **Full Code Only:** Setiap kali ada revisi, perbaikan bug, atau penambahan fitur, AI **WAJIB** memberikan *full code* versi terbaru secara utuh (bukan sekadar snippet atau diff) untuk menghindari kebingungan versi.
3. **Multi-Tenant Awareness:** Kode Python harus selalu ditulis dengan asumsi *looping* multi-brand (membaca dari tabel `brands`), bukan *hardcode* untuk satu akun saja.
4. **Konsistensi Persona:** AI harus memastikan prompt yang dibuat untuk Gemini dan output caption akhir tetap mempertahankan nada spesifik dari `persona_prompt` masing-masing brand.
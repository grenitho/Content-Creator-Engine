# Bapak Gaptek v3 — cara pakai (untuk Anda)

## Di chat baru
1. Unggah `bapak_gaptek_v3.zip` + tulis topik (dan, kalau ada, `style_history.json` dari video sebelumnya).
2. Claude akan membaca `00_BACA_DULU_CLAUDE.md`, **mengundi gaya hari itu**, lalu memberi naskah + prompt gambar yang sudah sesuai gaya.
3. Rekam voice, generate gambar, unggah. Claude merender dan memberi mp4, caption, cover, **dan `style_history.json` terbaru** (simpan, unggah lagi besok).

Mau memilih sendiri? Cukup tulis "pakai gaya komik" atau "acak bebas". Mau mengganti satu hal saja? "Pakai sirene tapi warnanya cyan".

## 5 gaya siap pakai (lihat `galeri_gaya.png`)
| Pack | Rasa | Cocok untuk |
|---|---|---|
| sirene | peringatan keras, potong cepat, merah | keamanan, penipuan, privasi |
| layar_hp | seolah nonton layar ponsel, bubble chat, cyan | tips, aplikasi, pengaturan, cara kerja |
| album | kartu polaroid, stop-motion, hangat, magenta | cerita, sejarah, kasus |
| komik | panel komik, satu kata raksasa, hijau | fakta unik, trivia |
| sinema | letterbox, grain, dissolve panjang | epik, angka, rekor, sains, infrastruktur |

Selain gaya visual, ada **9 format cerita** (Mitos vs Fakta, Hitung mundur, Tanya-jawab Anak vs Bapak, Sebelum/Sesudah, Kronologi, Satu angka raksasa,
Tebak dulu, Panduan langkah, Bebas) yang mengubah susunan naskah dan menambah grafik otomatis (stempel, nomor, bubble, jam, ring hitung mundur).

## Musik latar
Semua palet musik (hangat, santai, embun, cinematic) bernuansa adem: tanpa gelombang kotak/chiptune dan tanpa denyut keras. Levelnya sudah diturunkan **8,5 dB** dari versi awal,
lalu mengecil lagi otomatis saat Anda bicara. Masih kurang pas? Tambahkan `"music_db": -3` (lebih pelan) atau `3` (lebih keras) di config.

## Kenapa tidak membosankan
- 5 bingkai × 6 gerak × 5 subtitle × 5 warna × 4 audio × 9 format = puluhan ribu kombinasi; pack adalah 5 yang sudah diuji serasi.
- Aturan putar: tidak mengulang dalam 3 video terakhir, minimal 3 dari 5 sumbu utama berbeda dari kemarin, format tidak diulang 2 video.
- Di dalam satu video bingkai berganti tiap ±9 detik (pola interupsi), dan hook, isi, penutup punya bingkai berbeda.
- Yang **tetap**: end card hitam-emas, font Poppins, tag di atas, karakter Bapak, penutup "Follow Bapak Gaptek ...".

## Jujur soal pengujian
Mesin diuji dengan gambar prosedural dan suara sintetis (bukan voice dan gambar AI Anda): 5 pack dirender, 910 frame dari 70 kombinasi acak lolos tanpa galat,
satu video penuh (31 detik) berhasil dirender dengan audio. Yang belum teruji adalah **gambar AI asli Anda di semua bingkai**; di bingkai yang menyempitkan gambar
(kartu, HP, komik) subjek bisa terpotong, dan itu dicek Claude lewat preview sebelum render. Sinkron subtitle memakai metode yang sama dengan v2.

## Isi folder
`00_BACA_DULU_CLAUDE.md` (petunjuk Claude) · `styles.json` (katalog gaya) · `pick_style.py` (pengundi) · `build.py` + `engine/` (mesin) ·
`prompts_per_gaya.md` · `config.example.json` · `caption_template.md` · `make_cover.py` · `inpaint_text.py` · `tools/make_demo_assets.py` (aset uji).

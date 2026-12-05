# Bapak Gaptek v3.1 — cara pakai (untuk Anda)

## Di chat baru
1. Unggah `bapak_gaptek_v3_1.zip` + tulis topik (dan, kalau ada, `style_history.json` dari video sebelumnya).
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

## Baru di v3.1: efek bersyarat + pembuka hook bervariasi
- **Efek cahaya & partikel hanya muncul bila cocok dengan topik**: roket/satelit -> bintang + lens flare; mesin/api -> cahaya api + percikan; laut/air -> gelembung;
  listrik -> cahaya cyan + sapuan; penipuan/bahaya -> tepi merah berdenyut. Topik tanpa tema sengaja polos. Atur kerasnya di config: `"fx_level": "hemat | normal | kaya | off"`.
- **Label pil emas** seperti video roket v5 (`pills` di adegan) dan **titik cahaya manual** (`fx2`) bila Claude melihat api/lampu di gambar Anda.
- **9 pembuka hook** (getar, dorong, tarik, denyut, buka, kilat, glitch, iris, tenang) + 4 animasi teks hook. Tidak lagi selalu "gambar getar": diundi tiap video,
  tidak mengulang 3 video terakhir, dan condong ke yang cocok dengan tema.
- Pratinjau: `python3 build.py config hooks` dan `python3 build.py config fx`. Simpan `style_history.json` seperti biasa; sekarang ikut mencatat pembuka hook.
- Batas jujur: efek cahaya otomatis bersifat umum (dari tepi/atas layar), bukan mengikuti objek di gambar; titik cahaya yang tepat butuh `fx2` manual. Paralaks hanyalah paralaks *semu*
  (tepi bergeser, pusat diam) dan cocok untuk subjek di tengah. Render sekitar 15-20 frame/detik di sandbox, jadi video 60 detik butuh ±2-4 menit.

## Musik latar
Semua palet musik (hangat, santai, embun, cinematic) bernuansa adem: tanpa gelombang kotak/chiptune dan tanpa denyut keras. Levelnya sudah diturunkan **8,5 dB** dari versi awal,
lalu mengecil lagi otomatis saat Anda bicara. Masih kurang pas? Tambahkan `"music_db": -3` (lebih pelan) atau `3` (lebih keras) di config.

## Kenapa tidak membosankan
- 5 bingkai × 6 gerak × 5 subtitle × 5 warna × 4 audio × 9 format = puluhan ribu kombinasi; pack adalah 5 yang sudah diuji serasi.
- Aturan putar: tidak mengulang dalam 3 video terakhir, minimal 3 dari 5 sumbu utama berbeda dari kemarin, format tidak diulang 2 video.
- Di dalam satu video bingkai berganti tiap ±9 detik (pola interupsi), dan hook, isi, penutup punya bingkai berbeda.
- Yang **tetap**: end card hitam-emas, font Poppins, tag di atas, (karakter Bapak tidak wajib dan penutup VO bervariasi sejak 23 Nov 2026).

## Jujur soal pengujian
Mesin diuji dengan gambar prosedural dan suara sintetis (bukan voice dan gambar AI Anda): 5 pack dirender, 910 frame dari 70 kombinasi acak lolos tanpa galat,
satu video penuh (31 detik) berhasil dirender dengan audio. Yang belum teruji adalah **gambar AI asli Anda di semua bingkai**; di bingkai yang menyempitkan gambar
(kartu, HP, komik) subjek bisa terpotong, dan itu dicek Claude lewat preview sebelum render. Sinkron subtitle memakai metode yang sama dengan v2.

## Isi folder
`00_BACA_DULU_CLAUDE.md` (petunjuk Claude) · `styles.json` (katalog gaya) · `pick_style.py` (pengundi) · `build.py` + `engine/` (mesin) ·
`prompts_per_gaya.md` · `config.example.json` · `caption_template.md` · `make_cover.py` · `inpaint_text.py` · `tools/make_demo_assets.py` (aset uji).

## Baru (4 Des 2026): MODE FULL CODE
Untuk video tanpa gambar AI: lampirkan zip + topik + tulis "full code". Anda tetap merekam voice over (mp3 per adegan); semua visual (latar dan animasi) digambar kode.
Kelebihan: tidak perlu membuat gambar, tidak ada risiko gambar salah detail, animasi menjelaskan cara kerja di semua adegan. Kekurangan jujur: tampilan lebih mirip infografis daripada sinema foto, dan hook kurang dramatis.
File baru: `make_bg.py` (latar buatan kode), `config_contoh_fullcode_pemanas.json`, `config_contoh_pemanas_air_gas.json`, animasi baru di `web/anims.js` (`sensor`, `percik`, `tembaga`, `tunda`, `padam`, `tanpatangki`, `pagi`, `ventilasi`, `penutup`).

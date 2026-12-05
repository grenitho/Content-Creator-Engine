# Prompt gambar per gaya (9:16)

Setiap hari Claude memilih satu **gaya gambar** sesuai pack (lihat `pick_style.py`). Tempel **prefix gaya** + **prefix umum** di setiap prompt, lalu deskripsi adegan.

**Prefix umum (selalu):** `vertical 9:16, subject centered with safe empty space at top and bottom, NO text, NO letters, NO logos, NO watermark`

Bingkai non-full (HP, kartu, komik, split) memotong gambar ke jendela yang lebih sempit, jadi **subjek harus di tengah** dan area tepi boleh dikorbankan. Jangan taruh subjek penting di 15% tepi kiri/kanan.

## Prefix gaya

### dokumenter  (pack: Sirene)
`Gritty documentary photograph, natural light, high contrast, shallow depth of field, 35mm, realistic, candid moment`

### vektor_flat  (pack: Layar HP)
`Flat vector illustration, bold simple shapes, limited cyan-orange-cream palette, clean outlines, no gradients, editorial style`

### kolase  (pack: Album Kenangan)
`Warm paper-cut collage, layered cardboard textures, handmade stop-motion set, soft studio light, tactile, cozy`

### komik  (pack: Komik Bapak)
`Bold comic book panel art, thick black ink outlines, halftone shading, saturated colors, dramatic angle, pop-art`

### sinematik  (pack: Sinema)
`Cinematic 3D render, moody volumetric lighting, deep navy and gold color grade, anamorphic lens flare, ultra detailed, epic scale`

## Karakter Bapak Gaptek (OPSIONAL sejak 23 Nov 2026: tidak wajib di setiap konten; pakai hanya bila cocok, maks 2-3 adegan)
`an older Indonesian man with gray hair, a mustache, round glasses and a brown shirt, friendly expression`
Tulis karakter ini **dengan gaya gambar hari itu** (mis. vektor flat -> karakter flat; komik -> karakter bergaris tebal) supaya serasi, tetapi ciri fisiknya tetap sama.

## Pola adegan yang bagus untuk FYP
1. Hook: objek utama dramatis, sudut rendah, ada arah gerak.
2. Close-up macro hal yang "tersembunyi" (pakai koin/jari sebagai skala).
3. Perbandingan terbelah (kiri biasa vs kanan canggih). Untuk format SEBELUM/SESUDAH: dua adegan terpisah dengan komposisi yang sama.
4. Karakter memperagakan konsep sederhana (magnet, kabel, HP).
5. Cutaway / penampang teknis bersih.
6. Visual energi/aliran (garis cahaya, gelombang).
7. Lokasi nyata tanpa papan nama terbaca.
8. Visual "musuh/kendala" (angin, panas, tekanan).
9. Penutup: karakter menunjuk dua opsi/objek, wide frame.

## Format tertentu, kebutuhan gambar
- **chat (Anak vs Bapak)**: adegan Anak = karakter anak/penasaran atau objek yang ditanyakan; adegan Bapak = karakter Bapak. Bubble subtitle sudah menandai siapa yang bicara.
- **countdown**: tiap adegan satu objek/contoh yang jelas; nomor `#N` digambar oleh mesin, jangan minta angka di gambar.
- **kasus**: gambar boleh berurutan secara waktu (pagi -> siang -> malam) supaya jam di badge terasa nyata.
- **tebak**: adegan TEBAK DULU = objek disamarkan/dipotong; adegan JAWABAN = objek utuh.

## Prompt cover
`Vertical 9:16, <objek utama dramatis> with strong depth, large empty dark area at the top (upper 40%) for title text, <prefix gaya hari itu>, no text, no logo.`
Teks judul cover ditambahkan lewat `make_cover.py`.

## Catatan
Gambar AI sering menyelipkan tulisan (papan, HUD, angka). Selalu periksa; bila mengganggu fakta, hapus dengan `inpaint_text.py` atau minta generate ulang.
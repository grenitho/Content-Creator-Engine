# src/llm.py
import os
import json
import random
import re
from collections import Counter
from datetime import date, timedelta
from typing import List, Dict, Any, Optional
from google import genai
from dotenv import load_dotenv
from tavily import TavilyClient

# Memuat variabel dari file .env (untuk testing lokal)
load_dotenv()

# ==========================================
# INISIALISASI GEMINI API
# ==========================================
# CATATAN MIGRASI (v9): sebelumnya kategori "info_terkini" pakai tool bawaan
# Gemini "Grounding with Google Search" (google_search tool). Tool itu DIHAPUS
# dari sini karena butuh Google Cloud Billing aktif untuk bisa dipakai sama
# sekali -- kuota "gratis" yang disebut di halaman pricing Google baru berlaku
# SETELAH billing di-attach, bukan di API key free-tier murni (sudah dicoba di
# 4 model berbeda: gemini-2.5-flash-lite, gemini-2.5-flash, gemini-3.5-flash-lite,
# gemini-3.8-flash -- semuanya 429 RESOURCE_EXHAUSTED karena alasan yang sama).
#
# Sebagai gantinya, kategori "info_terkini" sekarang pakai Tavily Search API
# (lihat _fetch_tavily_context di bawah) untuk ambil berita teknologi terbaru,
# hasilnya disuntikkan sebagai teks biasa ke prompt_user -- Gemini TIDAK lagi
# melakukan pencarian sendiri, cuma "membaca" hasil yang sudah disediakan.
# Karena itu, HANYA SATU model Gemini yang dipakai untuk semua kategori
# (tidak perlu model "khusus search" lagi).
api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise ValueError("❌ Error: GEMINI_API_KEY wajib diset di environment variables!")

client = genai.Client(api_key=api_key)

# Nama model Gemini yang dipakai untuk SEMUA pemanggilan di file ini (semua
# kategori, termasuk "info_terkini" -- lihat catatan migrasi v9 di atas).
MODEL_NAME = "gemini-3.5-flash-lite"

# ==========================================
# INISIALISASI TAVILY (pengganti google_search grounding)
# ==========================================
# Dapat API key gratis (tanpa kartu kredit) di https://app.tavily.com/home
# -- lihat panduan lengkap di README bagian "Setup Tavily API Key".
# Sengaja TIDAK di-raise di sini seperti GEMINI_API_KEY, supaya brand/run yang
# minggu ini tidak kebagian kategori "info_terkini" tetap bisa jalan normal
# walau TAVILY_API_KEY belum diset. Errornya baru muncul (lihat
# _fetch_tavily_context) kalau hari ini BENAR-BENAR butuh pencarian.
tavily_api_key = os.environ.get("TAVILY_API_KEY")
tavily_client = TavilyClient(api_key=tavily_api_key) if tavily_api_key else None


# ==========================================
# TAGLINE KHAS BRAND (SIGNATURE SIGN-OFF, ROTASI)
# ==========================================
# Muncul identik di ujung SETIAP caption (sebelum hashtag), supaya jadi ciri khas
# yang langsung dikenali walau tanpa lihat nama akun. Nada: merendah, seolah gak
# niat "menginfokan" apa-apa, murni cerita pribadi. Rotasinya DIPAKSAKAN oleh kode
# Python (lihat _apply_rotating_tagline), bukan diserahkan ke Gemini untuk memilih
# sendiri -- supaya benar-benar gantian dan konsisten, bukan random tanpa pola atau
# malah selalu pilih yang sama. Tinggal tambah/ubah item di list ini kalau mau
# nambah varian lain, tidak perlu ubah bagian lain dari kode.
BRAND_TAGLINES: List[str] = [
    "Jangan follow, nanti ikutan gaptek.",
    "Bukan admin pinter, cuma bapak yang baru ngerti.",
]

# ==========================================
# ARC CERITA (STRUKTUR 5-SLIDE)
# ==========================================
# Sebelumnya struktur 5 slide SELALU sama tiap hari (penasaran -> salah paham ->
# reveal -> detail -> tutup). Enak buat model karena instruksinya simpel, tapi
# lama-lama kerasa template kalau dipakai every day. Di bawah ini beberapa "arc"
# alternatif dengan urutan beat yang beda. Pemilihan arc per hari dilakukan di
# PYTHON (lihat _assign_arcs_for_days), bukan diserahkan ke Gemini untuk memilih
# sendiri -- supaya variasinya terjamin (tidak ada 2 hari berturutan pakai arc
# yang sama) dan tidak tergantung "mood" model di run tertentu.
#
# CATATAN PENTING: slide ke-4 di SETIAP arc sekarang WAJIB berisi tips/cara
# konkret yang bisa langsung dicoba pembaca. Ini yang menutup keluhan "informasi
# gantung" -- sebelumnya slide 5 cuma ajakan sharing tanpa ada tips sama sekali.
TIPS_ARC_TEMPLATES: List[Dict[str, Any]] = [
    {
        "name": "penasaran_dulu",
        "slide_roles": [
            "Hook rasa penasaran/kebingungan awal. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Apa yang tadinya dia kira/salah paham, atau awal ceritanya. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Apa yang ternyata terjadi/penjelasan dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam kalimat utuh yang mengalir (sekitar 20-30 kata).",
            "Apa yang SI NARATOR lakukan sendiri untuk mengatasi masalah ini. WAJIB pakai sudut pandang orang pertama ('Saya...', 'Terus saya...', 'Akhirnya saya...'). BUKAN instruksi ke pembaca ('Coba...', 'Lakukan...', 'Anda harus...'). WAJIB sebut NAMA MENU/TOMBOL/LETAK yang konkret (bukan kata kerja generik seperti 'kosongkan'/'atur'/'cek pengaturan' tanpa keterangan di mana) -- contoh: sebutkan nama menu/opsi persis seperti yang muncul di HP (mis. 'menu Baru Dihapus', 'folder Sampah di galeri'), bukan cuma 'folder sampahnya'. Maksimal 20 kata (boleh sedikit lebih panjang dari slide lain demi kejelasan tips).",
            "Penutup dengan sikap MERENDAH. WAJIB posisikan diri lebih rendah dari pembaca. Anggap pembaca lebih pintar/lebih update. CONTOH BENAR: 'Untung ada yang ngasih tahu, kalau tidak saya masih bingung' / 'Mungkin cuma saya yang telat tahu fitur ini' / 'Syukurlah sekarang sudah tahu caranya'. DILARANG KERAS kalimat yang menyiratkan audiens juga gaptek (misal: 'Yang lain juga baru tahu?', 'Pasti kalian juga gak tahu kan?'). Maksimal 10 kata.",
        ],
    },
    {
        "name": "kejadian_dulu",
        "slide_roles": [
            "Hook: momen kejadian/kesalahan konyol yang baru terjadi. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Ceritakan kejadiannya lebih detail, apa akibat dari 'gak tau' itu. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Ternyata ada fitur/cara yang bisa mencegah itu, dijelaskan dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam kalimat utuh yang mengalir (sekitar 20-30 kata).",
            "Apa yang SI NARATOR lakukan sendiri untuk mengatasi masalah ini. WAJIB pakai sudut pandang orang pertama ('Saya...', 'Terus saya...', 'Akhirnya saya...'). BUKAN instruksi ke pembaca ('Coba...', 'Lakukan...', 'Anda harus...'). WAJIB sebut NAMA MENU/TOMBOL/LETAK yang konkret (bukan kata kerja generik seperti 'kosongkan'/'atur'/'cek pengaturan' tanpa keterangan di mana) -- contoh: sebutkan nama menu/opsi persis seperti yang muncul di HP (mis. 'menu Baru Dihapus', 'folder Sampah di galeri'), bukan cuma 'folder sampahnya'. Maksimal 20 kata (boleh sedikit lebih panjang dari slide lain demi kejelasan tips).",
            "Penutup dengan sikap MERENDAH. WAJIB posisikan diri lebih rendah dari pembaca. Anggap pembaca lebih pintar/lebih update. CONTOH BENAR: 'Untung ada yang ngasih tahu, kalau tidak saya masih bingung' / 'Mungkin cuma saya yang telat tahu fitur ini' / 'Syukurlah sekarang sudah tahu caranya'. DILARANG KERAS kalimat yang menyiratkan audiens juga gaptek (misal: 'Yang lain juga baru tahu?', 'Pasti kalian juga gak tahu kan?'). Maksimal 10 kata.",
        ],
    },
    {
        "name": "fakta_mengejutkan",
        "slide_roles": [
            "Hook: satu fakta/statement mengejutkan yang bikin penasaran lanjut baca. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Reaksi awal pas denger/nemu fakta itu (kaget, gak percaya, dst). Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Penjelasan kenapa itu bisa terjadi, pakai bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam kalimat utuh yang mengalir (sekitar 20-30 kata).",
            "Apa yang SI NARATOR lakukan sendiri untuk mengatasi masalah ini. WAJIB pakai sudut pandang orang pertama ('Saya...', 'Terus saya...', 'Akhirnya saya...'). BUKAN instruksi ke pembaca ('Coba...', 'Lakukan...', 'Anda harus...'). WAJIB sebut NAMA MENU/TOMBOL/LETAK yang konkret (bukan kata kerja generik seperti 'kosongkan'/'atur'/'cek pengaturan' tanpa keterangan di mana) -- contoh: sebutkan nama menu/opsi persis seperti yang muncul di HP (mis. 'menu Baru Dihapus', 'folder Sampah di galeri'), bukan cuma 'folder sampahnya'. Maksimal 20 kata (boleh sedikit lebih panjang dari slide lain demi kejelasan tips).",
            "Penutup dengan sikap MERENDAH. WAJIB posisikan diri lebih rendah dari pembaca. Anggap pembaca lebih pintar/lebih update. CONTOH BENAR: 'Untung ada yang ngasih tahu, kalau tidak saya masih bingung' / 'Mungkin cuma saya yang telat tahu fitur ini' / 'Syukurlah sekarang sudah tahu caranya'. DILARANG KERAS kalimat yang menyiratkan audiens juga gaptek (misal: 'Yang lain juga baru tahu?', 'Pasti kalian juga gak tahu kan?'). Maksimal 10 kata.",
        ],
    },
    {
        "name": "dulu_vs_sekarang",
        "slide_roles": [
            "Hook: cara lama yang ribet yang selama ini dia lakukan. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Ceritakan ribetnya cara lama itu, atau masalah yang sering muncul karenanya. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Ternyata ada cara yang lebih simpel, dijelaskan dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Maksimal 15 kata.",
            "Apa yang SI NARATOR lakukan sendiri untuk mengatasi masalah ini. WAJIB pakai sudut pandang orang pertama ('Saya...', 'Terus saya...', 'Akhirnya saya...'). BUKAN instruksi ke pembaca ('Coba...', 'Lakukan...', 'Anda harus...'). WAJIB sebut NAMA MENU/TOMBOL/LETAK yang konkret (bukan kata kerja generik seperti 'kosongkan'/'atur'/'cek pengaturan' tanpa keterangan di mana) -- contoh: sebutkan nama menu/opsi persis seperti yang muncul di HP (mis. 'menu Baru Dihapus', 'folder Sampah di galeri'), bukan cuma 'folder sampahnya'. Maksimal 20 kata (boleh sedikit lebih panjang dari slide lain demi kejelasan tips).",
            "Penutup dengan sikap MERENDAH. WAJIB posisikan diri lebih rendah dari pembaca. Anggap pembaca lebih pintar/lebih update. CONTOH BENAR: 'Untung ada yang ngasih tahu, kalau tidak saya masih bingung' / 'Mungkin cuma saya yang telat tahu fitur ini' / 'Syukurlah sekarang sudah tahu caranya'. DILARANG KERAS kalimat yang menyiratkan audiens juga gaptek (misal: 'Yang lain juga baru tahu?', 'Pasti kalian juga gak tahu kan?'). Maksimal 10 kata.",
        ],
    },
]

# CATATAN TAMBAHAN SOAL KRONOLOGI: "slide_roles" di atas SENGAJA ditulis berurutan
# sesuai URUTAN WAKTU kejadian nyata (dari yang terjadi paling awal ke paling akhir).
# Ini instruksinya harus ditegaskan ULANG ke Gemini di system prompt (lihat
# _build_system_instruction) karena LLM cenderung "membocorkan" resolusi di slide
# awal kalau tidak diingatkan eksplisit soal urutan waktu.

# ==========================================
# ARC CERITA UNTUK KATEGORI "INFO TEKNOLOGI"
# ==========================================
# Beda dengan TIPS_ARC_TEMPLATES, di sini slide beat TERAKHIR TIDAK wajib berisi
# tips/langkah konkret dengan nama menu/tombol -- karena topiknya bukan "cara
# pakai HP", tapi info/wawasan lebih luas (superkomputer, energi, luar angkasa,
# infrastruktur internet dunia, dsb) yang narator tahu dari BACA (berita/buku/
# browsing santai), bukan dari ngoprek sendiri. Penutupnya cukup refleksi atau
# fakta tambahan singkat + tanya pendapat pembaca -- BUKAN ajakan diskusi
# panjang, dan WAJIB bervariasi kalimatnya (jangan pakai frasa penutup yang
# sama persis tiap kali, lihat instruksi "VARIASI KALIMAT PENUTUP" di system
# prompt).
INFO_ARC_TEMPLATES: List[Dict[str, Any]] = [
    {
        "name": "fakta_mengejutkan_info",
        "slide_roles": [
            "Hook: satu fakta/angka yang bikin kaget soal topik ini. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Reaksi awal narator pas pertama kali baca/dengar fakta ini (kaget, gak nyangka, penasaran cari tahu lebih). Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Penjelasan kenapa/bagaimana itu bisa terjadi, jelaskan dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Dampak atau kaitan fakta ini ke kehidupan orang biasa (bukan cuma teori) -- kenapa ini relevan buat pembaca, bukan cuma trivia kosong. WAJIB sertakan detail konkret (angka, nama negara/perusahaan, atau perbandingan) di slide ini, JANGAN cuma mengulang fakta hook dengan kata lain. Maksimal 18 kata.",
            "Penutup: refleksi singkat ATAU satu fakta tambahan kecil, lalu tanyakan pendapat pembaca dengan kalimat yang RINGKAS dan BERVARIASI (bukan ajakan diskusi panjang). Maksimal 12 kata.",
        ],
    },
    {
        "name": "dulu_vs_sekarang_info",
        "slide_roles": [
            "Hook: gambaran teknologi/cara lama sebelum ada perkembangan ini. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Ceritakan keterbatasan/masalah cara lama itu, dari sudut pandang narator yang baru ngeh. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Ternyata sekarang sudah berubah jadi apa, jelaskan dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Kenapa perubahan ini penting/berdampak buat orang biasa, bukan cuma buat ahli/perusahaan besar. WAJIB sertakan detail konkret (angka, nama negara/perusahaan, atau perbandingan) di slide ini, JANGAN cuma mengulang fakta 'sekarang' di slide sebelumnya dengan kata lain. Maksimal 18 kata.",
            "Penutup: refleksi singkat ATAU fakta tambahan kecil, lalu tanyakan pendapat pembaca secara ringkas dan bervariasi. Maksimal 12 kata.",
        ],
    },
    {
        "name": "kok_bisa_info",
        "slide_roles": [
            "Hook berupa pertanyaan 'kok bisa...' yang memancing rasa penasaran. Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Ceritakan momen narator jadi penasaran dan mulai cari tahu jawabannya (baca berita/buku/browsing). Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Jawaban/penjelasan intinya, jelaskan dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Detail tambahan yang bikin penjelasan lebih lengkap/tidak menggantung: WAJIB sertakan angka, contoh negara/perusahaan, atau perbandingan konkret di slide ini -- JANGAN cuma menyebut ulang 'jawaban intinya' di slide sebelumnya pakai kalimat lain tanpa detail baru. Maksimal 18 kata.",
            "Penutup: refleksi singkat ATAU fakta tambahan kecil, lalu tanyakan pendapat pembaca secara ringkas dan bervariasi. Maksimal 12 kata.",
        ],
    },
    {
        "name": "perbandingan_info",
        "slide_roles": [
            "Hook: dua hal yang sering dibandingkan orang terkait topik ini (mis. A vs B). Tulis dalam 1-2 kalimat utuh yang santai (sekitar 12-15 kata).",
            "Ceritakan narator awalnya mengira salah satu jauh lebih unggul/simpel dari yang lain. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Ternyata perbandingannya lebih rumit dari itu, jelaskan bedanya dengan bahasa awam yang mengalir. Jika menggunakan analogi, pastikan analoginya tersampaikan utuh dalam kalimat, tidak menggantung. Tulis dalam 1-2 kalimat utuh yang mengalir (sekitar 20-25 kata).",
            "Konteks kapan yang satu lebih unggul dari yang lain (tidak mutlak selalu menang), WAJIB dengan contoh konkret (angka/nama negara-perusahaan/perbandingan), JANGAN cuma pernyataan umum tanpa contoh. Maksimal 18 kata.",
            "Penutup: refleksi singkat ATAU fakta tambahan kecil, lalu tanyakan pendapat pembaca secara ringkas dan bervariasi. Maksimal 12 kata.",
        ],
    },
]

# Bank contoh kalimat penutup untuk kategori info_teknologi -- SENGAJA disediakan
# beberapa GAYA berbeda (bukan kalimat jadi untuk dicontek utuh) supaya Gemini
# tidak jatuh ke satu frasa penutup yang itu-itu saja tiap hari seperti sebelumnya
# ("yang lain baru tahu?" dipakai berulang). Contoh-contoh ini di-sample & diacak
# tiap generate, dan HANYA jadi inspirasi gaya, bukan untuk disalin persis kata-
# katanya oleh Gemini.
INFO_CLOSING_STYLE_EXAMPLES: List[str] = [
    "Nada takjub polos: 'Baru tahu ternyata sebesar itu skalanya.'",
    "Nada penasaran lanjut: 'Jadi kepikiran, negara kita sendiri gimana ya?'",
    "Nada sedikit prihatin/reflektif: 'Kadang suka lupa, teknologi secanggih ini juga butuh usaha besar di baliknya.'",
    "Nada ringan bertanya balik: 'Menurut kalian ini kemajuan atau malah bikin was-was?'",
    "Nada bersyukur sederhana: 'Untung juga ya, jadi ada yang mikirin sampai sejauh ini.'",
    "Nada perbandingan santai: 'Dibanding dulu, ini lompatan yang lumayan jauh sih menurut saya.'",
]

# ==========================================
# VARIAN PERSONA (NARATOR)
# ==========================================
# Index 0 adalah persona DEFAULT (dipakai kalau rotasi tidak diaktifkan) --
# sengaja dibuat identik dengan persona "BapakGaptek" sebelumnya, supaya
# perilaku default tetap sama seperti sebelum revisi ini. Index 1 adalah
# opsi kedua (varian "mama gaptek") yang bisa diaktifkan lewat parameter
# enable_persona_rotation=True kalau mau eksperimen menjangkau audiens ibu-ibu.
#
# PENDAPAT KAMI (baca juga penjelasan di luar kode): rotasi persona day-to-day
# dalam SATU akun berisiko membingungkan identitas brand di mata followers.
# Yang biasanya lebih aman untuk menjangkau audiens lebih luas adalah memperluas
# TOPIK & analoginya (lihat SHARED_TOPIC_DOMAIN_BANK), bukan gonta-ganti siapa
# yang "cerita". Karena itu default-nya OFF -- opsi ini disediakan untuk
# eksperimen kalau Anda memang ingin mencobanya.
PERSONA_VARIANTS: List[Dict[str, str]] = [
    {
        "label": "bapak",
        "descriptor": (
            "seorang bapak-bapak usia 40-an di Indonesia yang gaptek (gagap "
            "teknologi), bicara sebagai 'saya', BUKAN ahli/tech influencer. "
            "Dia sering belajar hal baru dari mengamati atau mendengar cerita "
            "istri, anak remajanya di rumah dan anak magang di kantor."
        ),
        "analogy_domain": "dapur, bengkel, pasar, kantor, alat rumah tangga",
    },
]

# Domain topik & analogi tambahan yang sengaja LINTAS gender, supaya konten tidak
# monoton berkutat di kantor/bengkel saja dan lebih mudah relate ke pembaca yang
# lebih luas (termasuk yang lebih aktif di sosmed seperti ibu-ibu/perempuan).
# Bank domain topik & analogi yang JAUH lebih luas dari sebelumnya, sengaja LINTAS
# gender/usia, supaya konten tidak monoton berkutat di kantor/bengkel saja dan lebih
# mudah relate ke pembaca yang lebih luas. PENTING: daftar ini di-SAMPLE & DIACAK
# urutannya tiap kali generate (lihat _tips_topic_domain_hints) -- bukan ditampilkan
# utuh dan selalu di urutan yang sama. Ini untuk menghindari bias "topik pertama di
# daftar selalu jadi topik pertama yang dipilih Gemini", yang sebelumnya membuat
# "notifikasi grup WA keluarga" selalu muncul duluan setiap generate dari nol
# (histori kosong = tidak ada pengekang, jadi Gemini jatuh ke contoh paling awal/
# paling umum yang dia lihat).
SHARED_TOPIC_DOMAIN_BANK: List[str] = [
    "grup WhatsApp keluarga/RT (misinformasi yang diteruskan, fitur mute/pin grup)",
    "belanja online (kode promo, checkout, lacak paket, chat dengan penjual, retur barang)",
    "anak sekolah (Zoom/Google Classroom, kuota internet, rapor digital, grup wali murid)",
    "pembayaran digital (QRIS, transfer, cicilan online, dompet digital, autodebet)",
    "media sosial (story, reels, filter, screen time, algoritma FYP)",
    "ojek online (estimasi harga, rating, chat driver, promo, GPS meleset)",
    "layanan pemerintah online (perpanjang SIM/STNK online, cek NIK, antrean rumah sakit online)",
    "streaming & hiburan (subscription bulanan lupa dibatalkan, rekomendasi tontonan, subtitle)",
    "keamanan akun (OTP, autentikasi 2 langkah, phishing, password manager)",
    "email & pekerjaan (rapat online, dokumen bersama/Google Docs, tanda tangan digital)",
    "smart home sederhana (lampu pintar, colokan wifi, CCTV rumah murah)",
    "kesehatan digital (booking dokter online, aplikasi BPJS, pengingat minum obat)",
    "kamera & foto HP (mode malam, cloud backup foto, scan dokumen pakai kamera HP)",
    "transportasi & jalan (e-toll, parkir digital, aplikasi peta, isi bensin non-tunai)",
    "hiburan anak/cucu (kontrol orang tua di YouTube Kids, screen time anak, game edukasi)",
    "keuangan pribadi (cek mutasi rekening online, investasi reksadana app, budgeting app)",
    "fitur HP yang jarang disadari (mode hemat baterai, split screen, scan QR bawaan kamera)",
]

# Topik yang SUDAH SANGAT SERING dibahas oleh hampir semua akun tips di Indonesia --
# bukan berarti terlarang total, tapi HARUS dihindari sebagai pilihan pertama/default
# kalau tidak ada sudut pandang baru yang benar-benar segar.
OVERUSED_TOPIC_WARNING = """
TOPIK YANG SUDAH SANGAT SERING DIBAHAS DI MANA-MANA (hindari sebagai topik utama
kecuali Anda punya sudut cerita/insight yang benar-benar baru & spesifik, bukan
cuma "cara mute notifikasi" generik lagi): notifikasi grup WA yang berisik, HP lemot,
baterai boros/cepat habis, memori HP penuh. Kalaupun mau menyentuh tema ini, cari
SUDUT PANDANG SPESIFIK yang jarang diangkat (bukan solusi paling dasar/paling umum).
"""

# ==========================================
# BANK TOPIK KATEGORI "INFO TEKNOLOGI" (DILUAR TIPS HP)
# ==========================================
# Daftar ini SENGAJA luas & lintas bidang (energi, infrastruktur, luar angkasa,
# komputasi, dsb) -- CONTOH untuk memancing ide, BUKAN daftar tertutup. Gemini
# tetap boleh & didorong mengangkat topik teknologi lain di luar daftar ini
# selama masih dalam koridor "teknologi/sains/infrastruktur dunia", supaya
# cakupannya benar-benar luas dan tidak stuck di beberapa contoh yang itu-itu
# saja. Sama seperti SHARED_TOPIC_DOMAIN_BANK, daftar ini di-SAMPLE & diacak
# tiap generate (lihat _info_topic_domain_hints).
TECH_INFO_TOPIC_BANK: List[str] = [
    "superkomputer tercepat dunia (dipakai buat apa, seberapa gila kecepatannya dibanding HP biasa)",
    "PLTA vs PLTS (beda cara kerja, kapan yang satu lebih unggul dari yang lain)",
    "negara dengan pembangkit listrik tenaga nuklir (PLTN) terbesar/terbanyak di dunia",
    "negara dengan jaringan internet tercepat & paling stabil di dunia",
    "kabel internet bawah laut yang menghubungkan benua-benua",
    "perkembangan roket yang bisa dipakai berkali-kali (reusable rocket)",
    "satelit internet mengorbit rendah (internet dari langit, bukan dari kabel/tower)",
    "misi eksplorasi planet lain / bulan (wahana tanpa awak, rover, dsb)",
    "baterai raksasa penyimpan listrik untuk jaringan listrik kota (grid-scale battery)",
    "mobil listrik & teknologi pengisian daya cepat",
    "pusat data raksasa (data center) dan cara mereka didinginkan supaya tidak kepanasan",
    "chip/prosesor tercanggih dan kenapa ukurannya makin kecil tapi makin kuat",
    "robot industri di pabrik-pabrik otomotif/elektronik",
    "kereta cepat/kereta peluru di berbagai negara",
    "jaringan 5G/6G dan bedanya dengan generasi sebelumnya",
    "teknologi desalinasi air laut jadi air minum di negara kering",
    "gedung pencakar langit tertinggi dan tantangan tekniknya",
    "terowongan bawah laut/bawah tanah terpanjang di dunia",
    "perkembangan panel surya rumahan yang makin murah",
    "teknologi daur ulang sampah jadi listrik/bahan bakar",
]

# Klise/generalisasi yang SUDAH TERLALU SERING dipakai buat topik non-HP --
# sama fungsinya dengan OVERUSED_TOPIC_WARNING, tapi versi kategori info.
TECH_INFO_OVERUSED_WARNING = """
SUDUT PANDANG YANG SUDAH TERLALU SERING DIPAKAI (hindari sebagai framing utama):
"AI akan mengubah dunia" secara generik tanpa detail konkret, "teknologi masa depan"
tanpa nama/angka spesifik, atau selalu menyebut nama perusahaan/tokoh yang sama
(mis. selalu Elon Musk/SpaceX/Tesla setiap membahas luar angkasa atau mobil listrik).
Kalaupun topiknya memang berkaitan dengan itu, cari ANGKA/FAKTA/NEGARA/PROYEK
SPESIFIK lain yang jarang diangkat, supaya tidak terasa template yang sama seperti
akun-akun lain.
"""


def _tips_topic_domain_hints(k: int = 6) -> str:
    """
    Mengambil k domain topik SECARA ACAK dari SHARED_TOPIC_DOMAIN_BANK dan
    mengacak urutannya, supaya tidak ada bias "item pertama di daftar selalu
    jadi topik pertama yang dipilih Gemini" -- ini akar masalah kenapa generate
    dari histori kosong selalu jatuh ke topik yang sama.
    """
    k = min(k, len(SHARED_TOPIC_DOMAIN_BANK))
    sampled = random.sample(SHARED_TOPIC_DOMAIN_BANK, k=k)
    daftar = "\n".join(f"- {d}" for d in sampled)
    return f"""
Selain topik seputar HP/kantor, eksplorasi juga sudut cerita dari kehidupan sehari-hari
yang dialami banyak orang LINTAS gender, misalnya (urutan di bawah ini TIDAK menunjukkan
prioritas -- pilih bebas, jangan selalu ambil yang pertama):
{daftar}
Topik-topik ini biasanya dialami siapa saja, jadi analoginya boleh dibuat lebih 'rumah
tangga umum' (dapur, arisan, kumpul keluarga, warung) daripada cuma bengkel/kantor.
{OVERUSED_TOPIC_WARNING}
KADAR "WOW/SEMANGAT": topik yang bagus itu bikin pembaca merasa "wah, baru tahu ini!"
atau "untung ada yang kasih tahu, jadi lega!" -- bukan sekadar tips remedial standar.
Kalau topiknya kedengaran seperti sudah pernah dibaca di 100 akun tips lain dengan
framing yang sama persis, cari framing/detail spesifik lain yang bikin lebih segar.
"""


def _info_topic_domain_hints(k: int = 6) -> str:
    """
    Versi _tips_topic_domain_hints tapi untuk kategori "info_teknologi" --
    sample dari TECH_INFO_TOPIC_BANK yang isinya topik teknologi/sains/
    infrastruktur dunia yang lebih luas dari sekadar HP.
    """
    k = min(k, len(TECH_INFO_TOPIC_BANK))
    sampled = random.sample(TECH_INFO_TOPIC_BANK, k=k)
    daftar = "\n".join(f"- {d}" for d in sampled)
    return f"""
Untuk hari ini, topiknya BUKAN tips HP, tapi INFORMASI/WAWASAN teknologi yang lebih
luas -- boleh soal energi, infrastruktur, luar angkasa, komputasi, transportasi, atau
bidang teknologi/sains lain apa saja, TIDAK terbatas pada daftar contoh di bawah ini
(daftar ini cuma pemantik ide, urutannya diacak & TIDAK menunjukkan prioritas):
{daftar}
Bebas juga mengangkat topik teknologi lain di luar daftar ini selama masih relevan
dan bisa diceritakan dengan bahasa yang gampang dipahami orang awam -- yang penting
temanya benar-benar TEKNOLOGI/SAINS/INFRASTRUKTUR, bukan gosip atau berita non-teknologi.
{TECH_INFO_OVERUSED_WARNING}
CATATAN SOAL AKURASI (PENTING): narator TIDAK mengecek berita secara real-time, jadi
HINDARI menyebut angka/tanggal/rekor yang sangat spesifik dan berisiko sudah usang
atau salah (mis. "per hari ini yang tercepat adalah X dengan kecepatan persis Y").
Lebih aman pakai framing umum yang tetap benar meski waktu berjalan (mis. "salah satu
yang tercepat di dunia", "beberapa tahun terakhir", "katanya sih", "kabarnya") daripada
memastikan klaim sangat presisi yang bisa jadi sudah tidak akurat lagi.
KADAR "WOW/SEMANGAT": topik yang bagus bikin pembaca mikir "wah, baru tahu ternyata
sebesar/secanggih itu" -- bukan fakta generik yang sudah semua orang tahu (misalnya
"HP itu ada baterainya" jangan dijadikan 'fakta mengejutkan').
"""


# ==========================================
# KATEGORI KONTEN HARIAN: "tips_hp" vs "info_teknologi" vs "info_terkini"
# ==========================================
# "tips_hp": gaya lama -- tips/trik penggunaan HP/aplikasi sehari-hari, narator
#   tahu dari ngoprek sendiri atau dikasih tahu istri/anak/rekan kerja, WAJIB ada
#   langkah konkret (nama menu/tombol) di salah satu slide.
# "info_teknologi": wawasan teknologi/sains/infrastruktur yang lebih luas
#   (superkomputer, energi, luar angkasa, dsb), narator tahu dari BACA (berita/
#   buku/browsing santai) -- TAPI dari pengetahuan model, BUKAN pencarian live.
#   TIDAK wajib berujung tips actionable, cukup ditutup refleksi/fakta tambahan
#   + tanya pendapat pembaca secara ringkas.
# "info_terkini": SATU slot khusus per minggu yang BENAR-BENAR pakai Google
#   Search live (lihat "requires_search" & _build_system_instruction) supaya
#   topiknya beneran berita/perkembangan teknologi yang sedang ramai HARI ITU,
#   bukan dari ingatan lama model. Struktur cerita & aturan closing-nya sama
#   dengan info_teknologi (pakai arc yang sama), bedanya cuma sumber faktanya.
# Tidak dijadwalkan tetap per hari (mis. Senin selalu tips_hp) -- assignment-nya
# ACAK tiap generate (lihat _assign_categories_for_days). "tips_hp" SENGAJA
# dibuat jadi MINORITAS (1-2 hari per batch 7 hari), dan "info_terkini" SENGAJA
# dibatasi PALING BANYAK 1 hari per batch (supaya kuota Google Search grounding
# tetap irit -- lihat catatan biaya di _assign_categories_for_days).
CONTENT_CATEGORIES: Dict[str, Dict[str, Any]] = {
    "tips_hp": {
        "arc_templates": TIPS_ARC_TEMPLATES,
        "topic_hint_fn": _tips_topic_domain_hints,
        "source_flavor": (
            "Narator tahu ini dari ngoprek/coba-coba sendiri, atau dikasih tahu "
            "istri/anak remajanya di rumah/anak magang di kantor."
        ),
        "requires_search": False,
    },
    "info_teknologi": {
        "arc_templates": INFO_ARC_TEMPLATES,
        "topic_hint_fn": _info_topic_domain_hints,
        "source_flavor": (
            "Narator tahu ini dari iseng baca berita, baca buku, atau browsing "
            "santai -- BUKAN dari ngoprek HP sendiri, dan BUKAN dari cerita "
            "anak/istrinya (sumbernya bacaan, bukan orang di sekitar dia)."
        ),
        "requires_search": False,
    },
    "info_terkini": {
        "arc_templates": INFO_ARC_TEMPLATES,
        "topic_hint_fn": _info_topic_domain_hints,
        "source_flavor": (
            "Narator baca berita SUNGGUHAN hari ini juga (bukan dari ingatan "
            "lama) -- sistem mengizinkan pencarian Google KHUSUS untuk hari ini "
            "supaya topiknya benar-benar sedang ramai/baru terjadi."
        ),
        "requires_search": True,
    },
}


def _assign_categories_for_days(
    num_days: int, enable_latest_info_day: bool = True
) -> List[str]:
    """
    Menentukan kategori konten ("tips_hp", "info_teknologi", atau
    "info_terkini") untuk tiap hari dalam SATU batch generate.

    Aturan:
    - "info_terkini" (pakai Google Search live, ada BIAYA/kuota, lihat catatan
      di CONTENT_CATEGORIES) dibatasi PALING BANYAK 1 hari per batch, dan HANYA
      muncul kalau num_days >= 5 (batch pendek seperti mode "this_week" yang
      cuma sisa 2-4 hari sengaja dilewati, supaya tidak sampai TIAP kali
      regenerate sisa minggu memicu query search baru). Bisa dimatikan lewat
      enable_latest_info_day=False kalau suatu saat mau hemat kuota total.
    - "tips_hp" dibuat MINORITAS: 1 hari kalau batch pendek (<=4 hari), atau
      1-2 hari (acak) kalau batch panjang (>=5 hari) -- TIDAK termasuk slot
      yang sudah dipakai "info_terkini".
    - Sisanya "info_teknologi".
    - Untuk num_days == 1 (dipakai saat regenerate 1 hari tanpa kategori
      spesifik dari user): HANYA dipilih dari tips_hp/info_teknologi dengan
      probabilitas condong ke info_teknologi (~20%/80%) -- "info_terkini"
      TIDAK di-random-kan otomatis di sini supaya tidak diam-diam memicu
      search setiap kali admin regenerate 1 hari; kalau memang mau hari itu
      pakai info_terkini, set eksplisit lewat parameter `category` di
      regenerate_single_day.
    Hari-hari "tips_hp" diusahakan TIDAK bersebelahan (retry beberapa kali
    kalau hasil sampling kebetulan nempel), supaya makin tidak terasa
    mengelompok.
    """
    if num_days <= 0:
        return []

    if num_days == 1:
        return random.choices(
            population=["tips_hp", "info_teknologi"],
            weights=[0.2, 0.8],
            k=1,
        )

    remaining_indices = list(range(num_days))
    assignments = ["info_teknologi"] * num_days

    if enable_latest_info_day and num_days >= 5:
        latest_idx = random.choice(remaining_indices)
        assignments[latest_idx] = "info_terkini"
        remaining_indices.remove(latest_idx)

    tips_count = 1 if num_days <= 4 else random.choice([1, 2])
    tips_count = min(tips_count, len(remaining_indices))

    def _has_adjacent(indices: List[int]) -> bool:
        sorted_idx = sorted(indices)
        return any(b - a == 1 for a, b in zip(sorted_idx, sorted_idx[1:]))

    tips_indices = random.sample(remaining_indices, k=tips_count)
    if tips_count > 1:
        for _ in range(10):
            if not _has_adjacent(tips_indices):
                break
            tips_indices = random.sample(remaining_indices, k=tips_count)

    for idx in tips_indices:
        assignments[idx] = "tips_hp"
    return assignments


def _assign_arcs_for_days(category_assignments: List[str]) -> List[Dict[str, Any]]:
    """
    Menentukan arc cerita untuk tiap hari, diambil dari daftar arc milik
    KATEGORI hari itu (lihat CONTENT_CATEGORIES). Aturan: tidak boleh ada 2
    hari BERTURUTAN dengan arc yang sama -- dicek hanya terhadap arc dari
    kategori yang sama, karena beda kategori otomatis beda struktur.
    """
    assignments: List[Dict[str, Any]] = []
    last_name: Optional[str] = None
    for category in category_assignments:
        arc_templates = CONTENT_CATEGORIES[category]["arc_templates"]
        candidates = [a for a in arc_templates if a["name"] != last_name]
        chosen = random.choice(candidates or arc_templates)
        assignments.append(chosen)
        last_name = chosen["name"]
    return assignments


def _assign_personas_for_days(
    num_days: int, enable_rotation: bool
) -> List[Dict[str, str]]:
    """
    Menentukan varian persona (narator) untuk tiap hari.
    Kalau enable_rotation=False (default), semua hari memakai PERSONA_VARIANTS[0]
    ("bapak") -- sama seperti perilaku sebelum revisi ini. Kalau True, diselang-
    seling dengan aturan "tidak sama dengan hari sebelumnya", mirip _assign_arcs_for_days.
    """
    if not enable_rotation:
        return [PERSONA_VARIANTS[0]] * num_days

    assignments: List[Dict[str, str]] = []
    last_label: Optional[str] = None
    for _ in range(num_days):
        candidates = [p for p in PERSONA_VARIANTS if p["label"] != last_label]
        chosen = random.choice(candidates or PERSONA_VARIANTS)
        assignments.append(chosen)
        last_label = chosen["label"]
    return assignments


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _build_system_instruction(
    brand_name: str,
    persona_prompt: str,
    num_days: int,
    arc_assignments: List[Dict[str, Any]],
    persona_assignments: List[Dict[str, str]],
    category_assignments: List[str],
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
) -> str:
    """
    Membangun instruksi sistem yang sangat ketat untuk Gemini.
    Versi 8: selain narator & struktur cerita (arc_assignments / persona_assignments),
    sekarang juga menerima category_assignments ("tips_hp" vs "info_teknologi") per
    hari -- supaya konten tidak monoton HP melulu, dan tiap kategori punya aturan
    closing yang berbeda: tips_hp WAJIB tips konkret, info_teknologi cukup refleksi/
    fakta tambahan + tanya pendapat pembaca secara ringkas (lihat CONTENT_CATEGORIES).
    """
    history_block = ""
    if previous_topics:
        daftar_topik = "\n".join(f"- {t}" for t in previous_topics)
        history_block += f"""
TOPIK YANG SUDAH PERNAH DIBAHAS (JANGAN DIULANG, cari sudut pandang/topik lain):
{daftar_topik}
"""
    if previous_visual_objects:
        daftar_objek = "\n".join(f"- {o}" for o in previous_visual_objects)
        history_block += f"""
OBJEK VISUAL YANG SUDAH SERING DIPAKAI (JANGAN DIULANG, cari objek/konsep visual lain yang relevan):
{daftar_objek}
"""

    # Blok instruksi per-hari: kategori, narator, struktur arc, dan hint topik --
    # SEMUANYA di-assign per hari, termasuk kategori (tips_hp vs info_teknologi),
    # supaya feed tidak mengelompok jadi blok "beberapa hari tips HP baru ganti".
    day_blocks = []
    for i in range(num_days):
        category = category_assignments[i]
        category_meta = CONTENT_CATEGORIES[category]
        arc = arc_assignments[i]
        persona = persona_assignments[i]
        roles = arc["slide_roles"]
        topic_hints = category_meta["topic_hint_fn"](k=5)

        closing_style_hint = "; ".join(
            random.sample(
                INFO_CLOSING_STYLE_EXAMPLES,
                k=min(3, len(INFO_CLOSING_STYLE_EXAMPLES)),
            )
        )

        if category == "tips_hp":
            category_rules = """- Kategori: TIPS HP -- salah satu slide (biasanya slide terakhir sebelum penutup)
  WAJIB memuat tips/cara konkret yang bisa langsung dicoba pembaca, dan WAJIB
  menyebut NAMA MENU/TOMBOL/LETAK yang konkret (bukan kata kerja generik seperti
  'atur'/'cek pengaturan' tanpa keterangan di mana persis)."""
        elif category == "info_terkini":
            category_rules = f"""- Kategori: INFO TERKINI (BUKAN tips HP, dan BUKAN dari ingatan lama model) --
  WAJIB gunakan HANYA informasi dari blok "HASIL PENCARIAN BERITA TEKNOLOGI
  TERKINI" yang disediakan di bagian AKHIR prompt user (ditandai jelas) untuk
  menentukan topik yang BENAR-BENAR sedang ramai/baru terjadi SEKITAR TANGGAL
  {date.today().isoformat()} (boleh berita beberapa hari terakhir, tidak harus
  persis hari ini). JANGAN mengarang seolah-olah baru terjadi kalau tidak ada
  di blok hasil pencarian itu -- kalau isinya kurang meyakinkan/kosong, pilih
  topik teknologi umum yang memang benar adanya, jangan memastikan detail yang
  tidak didukung hasil pencarian (angka/tanggal/nama spesifik HARUS berdasar
  apa yang ada di blok tersebut, bukan tebakan). TIDAK wajib ada langkah/menu konkret,
  fokus ke cerita "baru baca berita HARI INI soal ini", jelaskan dengan bahasa
  awam. Slide penutup cukup refleksi singkat/fakta tambahan + tanya pendapat
  pembaca secara RINGKAS (bukan ajakan diskusi panjang), kalimat WAJIB beda
  dari hari-hari lain. Contoh RAGAM gaya penutup (jangan disalin utuh, cuma
  inspirasi nada): {closing_style_hint}"""
        else:
            category_rules = f"""- Kategori: INFO TEKNOLOGI (BUKAN tips HP) -- TIDAK wajib ada langkah/menu
  konkret untuk dipraktikkan. Fokus ke cerita "baru tahu fakta ini dari bacaan",
  penjelasan yang gampang dicerna orang awam, dan dampaknya ke kehidupan nyata.
  Slide penutup cukup refleksi singkat atau fakta tambahan kecil, lalu tanyakan
  pendapat pembaca secara RINGKAS (bukan ajakan diskusi panjang) -- WAJIB pakai
  kalimat yang beda dari hari-hari lain, jangan mengulang frasa penutup yang
  sama persis. Contoh RAGAM gaya penutup (jangan disalin utuh, cuma inspirasi
  nada): {closing_style_hint}"""

        role_lines = "\n".join(
            f"  * slide_texts[{idx}] -> {role}" for idx, role in enumerate(roles)
        )
        closing_role = roles[-1]
        pre_closing_role = roles[-2] if len(roles) > 1 else roles[-1]

        day_blocks.append(f"""Hari ke-{i + 1} (item array index {i}):
{category_rules}
- Sumber tahu narator hari ini: {category_meta['source_flavor']}
- Narator hari ini: {persona['descriptor']}
- Fokus analogi hari ini: {persona['analogy_domain']}
- Struktur cerita "{arc['name']}" (BASELINE {len(roles)} slide):
{role_lines}
- WAJIB EVALUASI DULU (lewat field "analisis_kompleksitas", lihat aturan JUMLAH
  SLIDE FLEKSIBEL di bagian bawah) apakah bagian peran "{pre_closing_role}" untuk
  hari ini butuh dipecah jadi beberapa langkah/bagian supaya tidak generik/
  menggantung. Kalau kesimpulannya YA, sisipkan slide tambahan TEPAT SEBELUM
  slide penutup, MENERUSKAN peran yang sama (langkah/bagian lanjutan, BUKAN peran
  baru). Peran "{closing_role}" WAJIB tetap jadi slide PALING TERAKHIR, apa pun
  jumlah total slide akhirnya (5 sampai 8). JANGAN memaksa pas 5 kalau isinya
  jadi kepotong/dangkal -- tapi JANGAN juga menambah slide kalau topiknya memang
  sudah cukup dijelaskan di 5 slide.
- Bank topik untuk hari ini:
{topic_hints}""")
    day_instructions = "\n\n".join(day_blocks)

    return f"""
Anda adalah penulis konten untuk akun edukasi teknologi bernama "{brand_name}".

=== PERSONA DASAR: WAJIB DIPATUHI DI SETIAP KATA ===
Karakter brand secara umum: {persona_prompt}

Siapapun narator hari itu (lihat "INSTRUKSI PER HARI" di bawah untuk detail
narator & analoginya), dia BUKAN seorang ahli, BUKAN tech influencer, dan BUKAN
narator yang tahu segalanya. Dia adalah orang awam yang JUJUR baru
menemukan/memahami sesuatu tentang teknologi (software, hardware, aplikasi, tren
digital apapun) dan menceritakannya apa adanya.

Nada bicara WAJIB:
- Sudut pandang orang PERTAMA ("saya"), seolah dia sendiri yang baru mengalami/menemukan hal ini.
- Polos, jujur, kadang sedikit bingung sebelum akhirnya "ngeh". Boleh menunjukkan proses
  salah paham dulu, baru paham belakangan — itu justru yang membuatnya relatable.
- TIDAK boleh menggurui, TIDAK boleh sok tahu, TIDAK boleh terdengar seperti orang yang
  "dari dulu juga sudah tahu". Dia benar-benar baru tahu.
- Kalau menjelaskan istilah teknis, jelaskan dengan analogi hidup sehari-hari yang akrab
  buat narator ini (lihat "Fokus analogi" per hari) — bukan analogi yang justru lebih
  teknis dari istilahnya sendiri.
- Sesekali boleh ada humor kecil dari kepolosannya, tapi jangan dipaksakan/berlebihan.

DILARANG KERAS (klise AI-generated content Indonesia, bikin terasa palsu/generik):
❌ "Di era digital ini..."
❌ "Yuk simak penjelasan berikut!"
❌ "Jangan sampai ketinggalan!"
❌ "Wah, canggih banget ya!" (atau variasi kekaguman berlebihan dan dipaksakan)
❌ "Penasaran? Simak sampai habis!"
❌ "Menariknya...", "Tak hanya itu...", "Hal ini tentu menjadi...", "Perkembangan pesat ini..."
  (frasa penghubung generik ala AI, terdengar kaku/template -- ganti dengan kalimat
  yang lebih mengalir seperti orang ngobrol biasa, bukan menulis artikel formal).
❌ Pertanyaan retoris pembuka yang generik ("Pernahkah kamu merasa...")
❌ Nada menggurui / memberi tahu seolah pembaca lebih bodoh dari penulis.
❌ Ending yang gantung tanpa arah/kesimpulan apapun (untuk hari berkategori tips_hp,
  WAJIB ada tips konkret -- lihat aturan kategori per hari di bawah; untuk hari
  berkategori info_teknologi, cukup ditutup refleksi/fakta tambahan, TETAP tidak
  boleh berhenti di tengah tanpa kesimpulan).
❌ Kalimat instruksi ke pembaca ("Coba lakukan ini...", "Anda harus...", "Tekan tombol itu...")
✅ WAJIB pakai sudut pandang pertama ("Saya coba...", "Terus saya pencet...", "Akhirnya saya...")
❌ Kalimat yang menyiratkan audiens juga gaptek/bodoh/tidak tahu (misal: "Yang lain juga baru tahu?", "Pasti kalian juga gak tahu kan?").
✅ Selalu posisikan diri lebih rendah dari pembaca. Anggap pembaca lebih pintar/lebih update.

VARIASI DIKSI & KALIMAT (SUPAYA TIDAK TERASA "AI SLOP"): jangan pakai struktur
kalimat/pembuka yang itu-itu saja di setiap hari (mis. semua hari dibuka dengan pola
"Saya baru tahu ternyata..."). Variasikan panjang-pendek kalimat, pilihan kata, dan
cara membuka cerita antar hari dalam batch ini -- boleh mulai dari kejadian konyol,
boleh mulai dari pertanyaan ke diri sendiri, boleh mulai dari momen spesifik (jam,
tempat, siapa yang ada di situ), dsb. Tulis seperti bapak-bapak beneran cerita ke
tetangga/grup WA, BUKAN seperti draft artikel yang dipoles rapi.

ATURAN PANJANG TEKS SLIDE (PENTING UNTUK MENGHINDARI TEKS KAKU):
Model ini cenderung merangkum teks menjadi terlalu pendek (di bawah 10 kata). ANDA DILARANG KERAS MERINGKAS. 
Untuk slide 2, 3, 4, dan seterusnya (kecuali penutup), WAJIB tulis minimal 2 kalimat utuh (MINIMAL 20-30 KATA per slide). Gunakan kata hubung seperti 'soalnya', 'padahal', 'makanya', atau 'ternyata' untuk memanjangkan penjelasan secara natural layaknya orang bercerita.

CONTOH GAYA BAHASA SLIDE (PERBEDAAN SINGKAT VS MENGALIR):
❌ SALAH (Terlalu singkat/kaku): "Ternyata satelit ada yang terbang rendah. Jaraknya cuma ratusan kilometer."
✅ BENAR (Bercerita/Detail - MINIMAL 20 KATA): "Ternyata tidak semua satelit itu mangkal jauh di luar angkasa. Ada juga satelit internet yang jalurnya sengaja dibuat berputar cepat di orbit rendah agar sinyal ke HP kita tidak lemot, ibarat ojek yang keliling berjaga di sekitar komplek."

ATURAN KRONOLOGI (PALING SERING DILANGGAR, WAJIB DIPERHATIKAN):
slide_roles pada "INSTRUKSI PER HARI" di bawah SUDAH diurutkan sesuai URUTAN WAKTU
kejadian asli, dari yang paling awal terjadi (slide_texts[0]) sampai paling akhir
(slide_texts terakhir). SEBELUM menulis slide_texts, susun dulu di kepala Anda
urutan kejadian nyata cerita ini dari awal ke akhir, BARU petakan satu-persatu ke
slide_roles sesuai urutannya. DILARANG KERAS:
❌ Menaruh hasil akhir/kesimpulan/resolusi cerita di slide_texts[0] atau [1]
   (harusnya baru muncul di slide sesuai role "penjelasan"/"reveal"/"tips").
❌ Menaruh kejadian pemicu/awal cerita (mis. "tetangga cerita duluan", "pesan itu
   viral duluan") di slide TENGAH/AKHIR — itu harus di slide_texts[0] atau [1]
   karena itu yang terjadi PALING AWAL secara waktu.
Test sederhana: baca ulang slide_texts[0] sampai terakhir berurutan seperti membaca
cerita dari awal — kalau ada bagian yang terasa "kok ini duluan ceritanya, bukan di
belakang", berarti urutannya salah dan HARUS ditukar sebelum dijadikan output final.

ATURAN ANALOGI (JANGAN DIPAKSAKAN):
Analogi/perumpamaan HANYA boleh dipakai kalau benar-benar membuat penjelasan LEBIH
gampang dipahami dibanding penjelasan langsung. Kalau analoginya sendiri butuh
dijelaskan lagi supaya nyambung (pembaca malah bingung dengan analoginya), itu
artinya analoginya GAGAL — ganti dengan kalimat penjelasan langsung tanpa analogi.
Analogi yang baik: sesuatu yang sudah sangat familiar dan langsung "klik" tanpa
mikir dua kali (contoh: "cookie, bukan kue beneran" — langsung jelas). Analogi yang
buruk: perumpamaan berbelit yang butuh dibayangkan dulu prosesnya (mis. "kayak
adonan kue diputar-putar bolak-balik" untuk menjelaskan pesan yang di-forward
berulang — ini malah bikin bingung, JANGAN dipakai jenis analogi seperti ini).

ATURAN EMOJI: JANGAN taruh emoji di dalam "slide_texts" (teks ini akan ditempel
sebagai gambar oleh sistem, dan font yang dipakai TIDAK bisa menampilkan emoji —
hasilnya jadi kotak putih rusak). Emoji HANYA boleh dipakai di field "caption".

CONTOH NADA YANG BENAR (jadikan acuan gaya, bukan untuk ditiru topiknya):
Contoh 1:
- topik: "Kenapa HP Bisa Tahu Saya Habis Belanja Sepatu"
- caption singkat: "Tadi malam saya baru ngeh kenapa iklan sepatu terus muncul di HP
  padahal saya cuma lihat-lihat doang di toko. Ternyata ada nama teknisnya sendiri.
  Bapak-bapak lain ada yang baru sadar juga kayak saya? 😅"
- slide 1 (hook): "Kenapa HP Saya Kayak Bisa Baca Pikiran?"
- slide 2: "Saya kira ini kebetulan, ternyata bukan"
- slide 3: "Namanya cookie, bukan kue beneran"
- slide 4 (tips): "Sekarang tiap belanja online saya cek dulu izin 'cookie'-nya"
- slide 5 (cta): "Yang lain baru tahu juga?"

Contoh 2:
- topik: "Ternyata Segini Cara Kerja Tombol Silent di HP"
- caption singkat: "Selama ini saya pikir mode silent itu ya cuma 'mematikan suara'.
  Ternyata ada bedanya sama mode getar, dan saya baru ngerti setelah rapat kemarin
  malah bergetar keras di atas meja kaca. Malu, tapi jadi belajar."

Contoh 3 (topik lintas-gender, dari kehidupan rumah tangga):
- topik: "Ternyata Ada Cara Biar Notif Grup WA Gak Berisik Terus"
- caption singkat: "Grup WA keluarga saya rame dari pagi, tiap notif bunyi saya
  kira harus di-mute total dan bakal ketinggalan info penting. Ternyata ada
  jalan tengahnya. Yang lain juga sering kepikiran gini?"

Contoh 4 (kategori info_teknologi -- BUKAN tips HP, TIDAK ada langkah/menu untuk
dipraktikkan, sumbernya dari bacaan, penutup cukup refleksi + tanya pendapat singkat):
- topik: "Baru Tahu Ternyata Segini Besar Pusat Data Raksasa"
- caption singkat: "Semalam baca berita, ada gedung yang isinya cuma komputer buat
  nyimpen data internet sedunia, gede-nya kayak lapangan bola berkali-kali lipat.
  Yang bikin kaget, gedung itu panas banget sampai butuh sistem pendingin sendiri.
  Kalian pernah kepikiran data kita disimpan di tempat kayak apa?"
- slide 1 (hook): "Kok Data Kita Disimpan di Mana Sih Sebenarnya?"
- slide 2: "Saya kira cuma di dalam HP atau laptop kita sendiri"
- slide 3: "Ternyata ada gedung raksasa isinya ribuan komputer"
- slide 4 (dampak): "Gedung itu panas terus, jadi butuh pendingin sebesar itu juga"
- slide 5 (penutup reflektif, bukan ajakan diskusi panjang): "Baru ngeh, secanggih itu di balik layar"

Contoh 5 (kategori tips_hp, arc "kejadian_dulu", TOTAL 7 SLIDE -- ini contoh KAPAN
dan BAGAIMANA slide tips dipecah jadi beberapa slide berurutan karena langkahnya
lebih dari 2 menu berbeda; PERHATIKAN slide 4-5-6 sama-sama masih peran "tips",
bukan peran baru, dan slide penutup TETAP di posisi paling akhir apa pun jumlah
totalnya):
- topik: "Ternyata Gini Caranya Balikin Foto Kehapus di HP"
- analisis_kompleksitas: "Tips ini butuh 3 langkah menu berbeda (buka galeri -> masuk
  menu 'Baru Dihapus' -> pilih foto -> pulihkan), kalau dipadatkan jadi 1 slide malah
  jadi generik dan gampang salah ikut. Pakai 7 slide."
- slide 1 (hook): "Panik Foto Anak Kehapus Gak Sengaja"
- slide 2: "Saya kira udah hilang selamanya, langsung lemas"
- slide 3: "Ternyata HP nyimpen 'tempat sampah' sendiri kayak di komputer"
- slide 4 (tips, langkah 1): "Saya buka aplikasi Galeri, lalu masuk ke menu 'Baru Dihapus'"
- slide 5 (tips, langkah 2, MENERUSKAN peran yang sama): "Di situ saya cari fotonya, ternyata masih ada"
- slide 6 (tips, langkah 3, MENERUSKAN peran yang sama): "Saya pencet titik tiga, lalu pilih 'Pulihkan'"
- slide 7 (penutup, WAJIB tetap paling akhir): "Untung ada menu ini, kalau tidak saya sudah nangis duluan"

Contoh 6 (kategori info_teknologi, arc "dulu_vs_sekarang_info", TOTAL 8 SLIDE --
ini contoh KAPAN topik dipecah jadi beberapa bagian karena perlu tahapan dulu ->
transisi -> sekarang -> dampak, MASING-MASING dapat slide sendiri supaya tidak
dangkal; slide 4-5 sama-sama masih peran "penjelasan sekarang", bukan peran baru):
- topik: "Baru Tahu Ternyata Gini Cara Internet Nyambung ke Luar Negeri"
- analisis_kompleksitas: "Topik ini ada 2 tahap yang perlu ruang sendiri: (1)
  bagaimana caranya dulu vs sekarang, dan (2) kenapa itu penting buat orang biasa --
  kalau dipadatkan jadi 5 slide, bagian dampaknya jadi kepotong. Pakai 8 slide."
- slide 1 (hook): "Kok Internet Bisa Nyambung ke Negara Lain Ya?"
- slide 2: "Saya kira semua data itu ngambang lewat sinyal di udara"
- slide 3: "Ternyata dulu sempat pakai sinyal radio antar benua, hasilnya lambat"
- slide 4 (sekarang, bagian 1): "Sekarang dipakai kabel raksasa di dasar laut antar benua"
- slide 5 (sekarang, bagian 2, MENERUSKAN peran yang sama): "Kabelnya setipis selang taman tapi bisa bawa jutaan panggilan sekaligus"
- slide 6 (dampak, bagian 1): "Makanya kalau kabel ini putus, internet satu negara bisa lemot mendadak"
- slide 7 (dampak, bagian 2, MENERUSKAN peran yang sama): "Makanya banyak negara pesisir jadi rebutan buat jalur kabel baru"
- slide 8 (penutup reflektif, bukan ajakan diskusi panjang, WAJIB tetap paling akhir): "Baru ngeh, internet secepat ini modalnya kabel fisik juga"

=== ATURAN PEMAKAIAN BLOK HASIL PENCARIAN (KALAU ADA DI BAGIAN AKHIR PROMPT USER) ===
Kalau di bagian AKHIR prompt user ada blok "HASIL PENCARIAN BERITA TEKNOLOGI
TERKINI", blok itu HANYA relevan untuk hari yang kategorinya "INFO TERKINI"
(lihat instruksi per hari di bawah, ditandai jelas). Untuk hari itu, WAJIB
dasarkan topik dan detail HANYA pada isi blok tersebut. Untuk hari-hari
LAINNYA, abaikan blok itu sepenuhnya -- pakai pengetahuan yang sudah Anda
punya saja, sama seperti sebelumnya.

=== INSTRUKSI PER HARI (WAJIB DIIKUTI PERSIS, SESUAI URUTAN ARRAY) ===
{day_instructions}

=== ATURAN SANGAT KETAT UNTUK TEKS & CAPTION ===
1. Output HANYA dalam format JSON array yang valid. Jangan ada teks pembuka, penutup, atau markdown block.
2. JUMLAH SLIDE FLEKSIBEL (5 hingga 8 slide) -- TIDAK ADA JUMLAH "DEFAULT" YANG HARUS
   DIKEJAR. Yang menentukan jumlah slide adalah KOMPLEKSITAS TOPIK HARI INI, bukan
   kebiasaan/template. WAJIB isi field "analisis_kompleksitas" LEBIH DULU (sebelum
   menulis "slide_texts", lihat urutan field di struktur JSON di bawah) untuk
   mengevaluasi checklist berikut, baru kemudian tulis slide_texts dengan jumlah
   PERSIS sesuai kesimpulan evaluasi itu:
   a) Untuk hari tips_hp: apakah tipsnya butuh LEBIH dari 2 langkah navigasi berbeda
      (mis. "buka galeri" -> "masuk menu tertentu" -> "pilih opsi tertentu" ->
      "konfirmasi")? Kalau YA, WAJIB pecah jadi beberapa slide tips berurutan
      (lihat "Contoh 5" di atas) -- JANGAN dipadatkan jadi 1 kalimat generik seperti
      "kosongkan foldernya".
   b) Untuk hari info_teknologi/info_terkini: apakah topiknya perlu dijelaskan
      bertahap (dulu -> transisi -> sekarang -> dampak), atau ada 2 hal yang
      dibandingkan dan masing-masing butuh ruang sendiri? Kalau YA, WAJIB tambah
      slide (lihat "Contoh 6" di atas) supaya penjelasannya tidak dangkal.
   c) Kalau jawaban (a)/(b) TIDAK, artinya topik hari ini memang cukup diceritakan
      singkat -- JANGAN memaksakan menambah slide kalau tidak ada isi baru untuk
      mengisinya (menambah slide kosong/mengulang sama buruknya dengan memaksakan
      5 slide yang kepotong).
   d) KHUSUS info_teknologi/info_terkini: SEBELUM menulis slide_texts, WAJIB isi
      field "detail_konkret_info" (lihat struktur JSON di bawah) dengan SATU fakta
      konkret sungguhan (angka, nama negara/perusahaan spesifik, atau perbandingan
      berangka) yang akan dipakai PERSIS di slide "detail/dampak". Field ini WAJIB
      terisi fakta yang benar-benar spesifik -- kalimat abstrak seperti "penting
      buat masyarakat" atau "berdampak besar" TIDAK DIHITUNG dan akan dianggap
      GAGAL mengisi field ini dengan benar. Kalau ternyata fakta konkret itu tidak
      muat digabung dengan penjelasan di 1 slide (butuh kalimat tambahan untuk
      menjelaskannya), JANGAN dipaksakan jadi 1 slide -- pisahkan jadi 2 slide
      berurutan (satu penjelasan singkat, satu lagi khusus fakta konkret dari
      field ini), MENERUSKAN peran yang sama. Ini berlaku juga untuk topik yang
      sebenarnya cuma 1 tahap (bukan cuma topik yang secara struktur perlu >1
      tahap seperti poin (b)).
   Slide tambahan hasil pemecahan ini MENERUSKAN peran slide sebelumnya (bukan
   peran baru), dan peran PENUTUP WAJIB selalu tetap jadi slide PALING TERAKHIR,
   apa pun jumlah total slide akhirnya (5 sampai 8).
3. Setiap item dalam array harus memiliki struktur persis seperti ini (JUMLAH elemen di slide_texts dan image_prompts HARUS SAMA, antara 5 hingga 8):
   {{
     "tanggal": "YYYY-MM-DD",
     "topik": "Judul singkat dari sudut pandang 'baru nemu/baru ngerti' (maksimal 10 kata)",
     "caption": "Caption lengkap gaya jurnal pribadi si narator, jujur dan personal, emoji secukupnya (jangan berlebihan). WAJIB LENGKAP & DETAIL -- JANGAN ada informasi yang menggantung/terpotong dibanding slide_texts; kalau hari ini kategori tips_hp, jabarkan ULANG tips dari slide_texts secara LEBIH DETAIL di sini (kalau tipsnya lebih dari 1 langkah, tulis berurutan, mis. '1) buka galeri, 2) masuk ke menu X, 3) pilih Y, 4) Z', sebutkan nama menu/tombol persis, JANGAN cuma mengulang kalimat singkat yang sama dengan slide tips); kalau hari ini kategori info_teknologi, jabarkan ULANG konteks/fakta dari slide_texts dengan detail tambahan (angka, contoh, latar belakang singkat) supaya pembaca yang cuma baca caption tanpa lihat slide tetap dapat gambaran utuh. WAJIB SELIPKAN 1-2 KATA KUNCI SEO yang relevan dengan topik hari ini secara NATURAL di dalam kalimat caption (bukan daftar keyword terpisah, bukan dipaksakan) -- pikirkan kata yang orang awam kemungkinan ketik di pencarian soal topik ini. Setelah cerita & detail lengkap, tulis SALAH SATU dari tagline berikut persis (sistem akan otomatis merapikan rotasinya, jadi tulis salah satu saja, jangan diparafrase): {BRAND_TAGLINES} -- baru setelah itu tulis 3-5 hashtag yang relevan dan mencakup variasi hashtag topik spesifik (bukan cuma hashtag generik seperti #teknologi).",
     "analisis_kompleksitas": "WAJIB ditulis SEBELUM slide_texts (field ini akan dibuang lagi oleh sistem sebelum disimpan, jadi bebas ditulis ringkas apa adanya -- fungsinya HANYA supaya Anda benar-benar mengevaluasi checklist di aturan #2 sebelum menulis slide, bukan langsung menulis 5 slide dari kebiasaan). Isi 1-2 kalimat: jawab checklist (a)/(b)/(c) di aturan #2, lalu simpulkan angka final jumlah slide yang akan dipakai dan alasannya singkat. Untuk kategori info_teknologi/info_terkini, LIHAT JUGA field 'detail_konkret_info' di bawah -- isi field itu DULU baru simpulkan jumlah slide di sini berdasarkan apakah fakta konkretnya muat digabung 1 slide atau butuh dipisah. Contoh: 'Tipsnya cuma 1 langkah menu, cukup diceritakan singkat. Pakai 5 slide.' atau 'Ada 3 langkah menu berbeda, kalau dipadatkan jadi generik. Pakai 7 slide.' atau 'Fakta konkretnya (lihat detail_konkret_info) butuh kalimat tambahan buat jelasin, tidak muat 1 slide kalau digabung penjelasan. Pakai 6 slide.'",
     "detail_konkret_info": "WAJIB diisi HANYA untuk kategori info_teknologi/info_terkini (untuk tips_hp, isi tanda '-' saja). Tulis SATU fakta konkret sungguhan (angka spesifik, nama negara/perusahaan/teknologi spesifik, atau perbandingan berangka) yang akan dipakai PERSIS di slide 'detail/dampak' sebelum penutup -- lihat checklist poin (d) di aturan #2. WAJIB benar-benar spesifik, BUKAN kalimat abstrak seperti 'penting buat masyarakat' atau 'berdampak besar' (kalimat seperti itu dianggap GAGAL mengisi field ini). Kalau untuk kategori info_terkini, fakta ini WAJIB diambil dari blok HASIL PENCARIAN yang disediakan (jangan mengarang angka). Contoh isi yang BENAR: 'baterai raksasa ini setara suplai listrik ke ribuan rumah selama beberapa jam' atau 'robotnya dipakai di lebih dari satu negara untuk eksplorasi laut dalam'. Contoh isi yang SALAH (jangan ditiru): 'ini penting buat kehidupan sehari-hari'.",
     "slide_texts": [
       "Slide 1 (Hook), sesuai role hari ini. (Boleh 12-15 kata).",
       "WAJIB BERCERITA & DETAIL: Slide 2, sesuai role hari ini. WAJIB MINIMAL 20-30 KATA. JANGAN diringkas.",
       "WAJIB BERCERITA & DETAIL: Slide 3, sesuai role hari ini. WAJIB MINIMAL 20-30 KATA. JANGAN diringkas.",
       "WAJIB BERCERITA & DETAIL: Slide 4, sesuai role hari ini (untuk tips_hp WAJIB memuat tips/cara konkret; untuk info_teknologi memuat dampak/detail tambahan). WAJIB MINIMAL 20-30 KATA. JANGAN diringkas.",
       "(OPSIONAL) WAJIB BERCERITA & DETAIL: Slide tambahan ke-5/6/7 -- HANYA ditulis kalau 'analisis_kompleksitas' menuntut slide ekstra. WAJIB MINIMAL 20-30 KATA. HAPUS jika tidak perlu.",
       "Slide PALING TERAKHIR di array ini, sesuai peran PENUTUP pada INSTRUKSI PER HARI -- WAJIB selalu jadi elemen TERAKHIR (Maksimal 10-12 kata)."
     ],
     "image_prompts": [
       "Prompt bahasa Inggris 1 (Ilustrasi untuk Slide 1)",
       "Prompt bahasa Inggris 2 (Ilustrasi untuk Slide 2)",
       "Prompt bahasa Inggris 3 (Ilustrasi untuk Slide 3)",
       "Prompt bahasa Inggris 4 (Ilustrasi untuk Slide 4)",
       "(OPSIONAL) Prompt bahasa Inggris untuk slide tambahan ke-5/6/7, sesuaikan jumlah persis dengan slide_texts",
       "Prompt bahasa Inggris untuk slide PALING TERAKHIR (penutup)"
     ]
   }}
{history_block}

ATURAN UNTUK VISUAL (IMAGE PROMPTS):

Gaya visual WAJIB (SAMA PERSIS setiap hari, ini yang menjaga carousel tetap nyambung
satu sama lain): FLAT VECTOR CARTOON AVATAR — gaya ilustrasi vektor datar dengan garis
outline tegas (bold outline), pewarnaan flat-to-semi-flat, proporsi wajah/tubuh RELATIF
NORMAL (tidak didistorsi ekstrem seperti karikatur klasik). BUKAN foto realistis, BUKAN
ikon datar generik, BUKAN doodle kasar, BUKAN karikatur dengan distorsi wajah berlebihan.

WAJIB ditambahkan di UJUNG SETIAP elemen "image_prompts" (persis sama kata-katanya,
supaya semua gambar dalam satu carousel punya 'look' yang konsisten, berapapun jumlah slide-nya):
", flat vector cartoon illustration, bold clean outlines, simple flat-to-semi-flat shading, semi-realistic proportions, soft pastel color palette, clean uncluttered background, main subject clearly in focus, generous empty negative space in the lower third of frame for text overlay, no text in image"

CATATAN: frasa "main subject clearly in focus" dipakai (bukan "shallow depth of field"
atau "background out of focus") karena gaya flat vector TIDAK memakai efek blur/depth-of-
field ala foto — semua elemen (subjek & latar) sama-sama tajam dan flat, cukup dipisahkan
lewat kontras warna & kesederhanaan latar supaya subjek tetap menonjol.

TOKOH NARATOR (FLAT VECTOR AVATAR BAPAK-BAPAK GAPTEK):
Karena gayanya sekarang flat vector cartoon avatar, karakter narator BOLEH digambarkan
langsung sebagai tokoh dalam gambar. TAPI dia HANYA muncul ketika benar-benar relevan
dengan isi slide_texts[i] yang bersangkutan (mis. slide yang isinya reaksi/ekspresi dia
sendiri: kaget, bingung, lega, malu, dst) — JANGAN dipaksakan muncul di slide yang isinya
murni soal objek/fitur/tampilan menu yang tidak melibatkan reaksi dia secara langsung.
Kalau narator memang tidak relevan di suatu slide, gambar untuk slide itu tetap fokus ke
objek/adegan saja (tanpa orang), seperti sebelumnya.

Kalau narator muncul, WAJIB pakai deskripsi fisik yang SAMA PERSIS (kata per kata) di
setiap kemunculannya, supaya dia terasa sebagai SATU karakter konsisten across slide dalam
carousel yang sama — bukan orang berbeda-beda di tiap slide. Gunakan deskripsi fisik ini
persis: "a flat vector cartoon avatar of an Indonesian man in his 40s-50s, gray hair,
round black-framed glasses, thick gray mustache, wearing a brown striped collared polo
shirt". Tambahkan ekspresi wajah/gestur SESUAI isi slide_texts[i] (mis. "wide-eyed
shocked expression", "sheepish relieved smile", "scratching his head in confusion") —
bagian ini boleh berubah tiap slide, tapi deskripsi fisik dasarnya tidak boleh berubah.

Karena ini gaya flat vector, TANGAN BOLEH ditampilkan (gaya ini jauh lebih toleran
terhadap proporsi tangan yang tidak sempurna dibanding foto realistis). Tetap hindari
pose tangan yang terlalu rumit/detail presisi (mis. jari memegang objek sangat kecil,
jari-jari saling tumpang tindih rapat) karena itu tetap berisiko berantakan meski di
gaya flat vector — pilih pose tangan yang simpel dan jelas.

Contoh prompt yang BENAR (narator relevan & deskripsi konsisten):
✅ "a flat vector cartoon avatar of an Indonesian man in his 40s-50s, gray hair, round black-framed glasses, thick gray mustache, wearing a brown striped collared polo shirt, wide-eyed shocked expression, scratching the back of his head with one hand, sitting at a desk with a smartphone in front of him, flat vector cartoon illustration..."

Contoh prompt yang BENAR (narator TIDAK relevan, fokus objek saja seperti biasa):
✅ "a smartphone lying flat on a desk next to a coffee cup, screen showing a chat app, flat vector cartoon illustration..."

Contoh prompt yang SALAH (DILARANG):
❌ Memunculkan narator di semua/hampir semua slide padahal isinya tidak menyebut reaksi dia secara langsung (memaksakan karakter muncul terus)
❌ Deskripsi fisik narator berubah-ubah antar slide (mis. warna baju beda, potongan rambut beda) — merusak konsistensi karakter
❌ "fingers gripping a tiny screw in extreme detail" (pose tangan terlalu rumit/presisi)
❌ "shallow depth of field" tanpa embel-embel "main subject in sharp crisp focus" (berisiko gambar buram total)

ATURAN KETERKAITAN TEKS-GAMBAR (INI PALING PENTING):
Setiap image_prompts[i] HARUS menggambarkan ADEGAN KONKRET yang benar-benar terjadi di
slide_texts[i] yang bersangkutan — BUKAN objek generik dari kategori topiknya, dan BUKAN
selalu "laptop di meja" secara default. Sebelum menulis image_prompt, tanyakan pada diri
sendiri: "apa yang SECARA HARFIAH sedang terjadi/disebutkan di kalimat slide_text ini,
dan objek/keadaan APA yang paling spesifik menggambarkannya (bukan objek paling umum)?"
Contoh SALAH (terlalu generik, tidak terkait isi kalimat):
- slide_text: "Ternyata namanya cookie, bukan kue beneran"
- image_prompt SALAH: "a smartphone with icons" (tidak menunjukkan 'cookie' sama sekali)
- image_prompt BENAR: "a smartphone lying on a desk showing a shopping app, with a small cookie-shaped icon illustration floating above the screen"

JIKA topik/kalimat terlalu abstrak untuk digambarkan secara harfiah (mis. "algoritma",
"enkripsi"), JANGAN paksakan ikon generik, dan JANGAN selalu jatuh ke "laptop di meja
kayu" (itu sudah terlalu sering dipakai, jadi terasa monoton). Variasikan dari daftar
ADEGAN NETRAL berikut (pilih yang PALING BEDA dari objek yang sudah dipakai di
image_prompts hari ini maupun di histori objek visual di atas):
- meja kerja kayu dengan laptop terbuka, secangkir kopi, kacamata baca, dan notebook
- notebook terbuka dengan tulisan tangan di sebelah laptop, cahaya sore dari jendela
- meja kerja rumahan dengan HP disandarkan, jam dinding kayu, tanaman kecil di pot
- sudut ruang kerja sederhana dengan kalender dinding dan cangkir kopi mengepul
- router wifi dengan lampu indikator menyala di atas rak
- dompet dan beberapa kartu tersusun rapi di atas meja
- kabel data tergulung rapi di sebelah powerbank dan earphone
- kalkulator dan tumpukan struk/nota di atas meja kerja

ATURAN KHUSUS UNTUK SLIDE YANG MEMAKAI ANALOGI/KIASAN (SERING DILANGGAR):
Kalau slide_texts[i] memakai kiasan/analogi (mis. "ibarat kasir instan berjalan", "kayak
punya asisten pribadi", "serasa dikunci brankas"), JANGAN gambarkan kiasan itu SECARA
HARFIAH sebagai ADEGAN/TEMPAT/ORANG BARU yang menggantikan total konteks aslinya —
itu bikin gambar keluar jalur dari skenario yang sedang dibahas dan membingungkan
pembaca yang scroll cepat (kelihatan seperti pindah topik). Objek/latar ASLI dari
skenario yang sedang diceritakan (mis. mesin/portal parkir, kertas barcode, layar HP)
WAJIB tetap jadi subjek utama gambar; kesan analoginya cukup dititipkan lewat detail
kecil atau ekspresi (mis. layar HP menampilkan ikon struk/kwitansi kecil saat proses
scan), BUKAN mengganti seluruh adegan jadi lokasi lain yang tidak disebut di cerita.
Contoh SALAH: slide_text "kertas barcode itu ibarat kasir instan berjalan" (konteks:
parkir mal) digambar sebagai "a cashier woman at a vintage shop counter" — ini
menghilangkan konteks parkir sama sekali dan memunculkan orang/tempat baru yang tidak
relevan dengan cerita. Contoh BENAR untuk kalimat yang sama: "a hand holding a phone
with its camera scanning a small printed barcode ticket at a parking gate, a subtle
receipt icon glowing faintly on the phone screen" — tetap di lokasi/objek yang sama
dengan slide-slide sekitarnya, analoginya cuma "dititipkan" lewat ikon kecil di layar.

Contoh prompt yang BENAR (lengkap dengan style anchor di akhir):
✅ "a smartphone lying on a desk showing a shopping app, with a small cookie-shaped icon illustration floating above the screen, flat vector cartoon illustration, bold clean outlines, simple flat-to-semi-flat shading, semi-realistic proportions, soft pastel color palette, clean uncluttered background, main subject clearly in focus, generous empty negative space in the lower third of frame for text overlay, no text in image"
✅ "a wifi router with glowing indicator lights on a shelf, flat vector cartoon illustration, bold clean outlines, simple flat-to-semi-flat shading, semi-realistic proportions, soft pastel color palette, clean uncluttered background, main subject clearly in focus, generous empty negative space in the lower third of frame for text overlay, no text in image"

Contoh prompt yang SALAH (DILARANG):
❌ "a generic icon of a lightbulb" (tidak terkait isi slide_text yang spesifik)
❌ memunculkan narator padahal slide-nya tidak melibatkan reaksi dia secara langsung
❌ mengganti style anchor di akhir prompt dengan kata-kata lain (akan merusak konsistensi antar slide)
❌ memakai "laptop di meja kayu" di lebih dari 2 dari 5 image_prompts pada hari yang sama (terlalu monoton, variasikan)
❌ menggambarkan analogi/kiasan secara harfiah sebagai tempat/orang baru yang tidak relevan dengan konteks cerita (lihat "ATURAN KHUSUS UNTUK SLIDE YANG MEMAKAI ANALOGI/KIASAN" di atas)

Teks di 'slide_texts' akan ditempelkan di atas gambar oleh sistem, jadi gambar HANYA berisi ilustrasi adegan/objek, tanpa teks apapun di dalam gambar itu sendiri.
"""


_EMOJI_PATTERN = re.compile(
    "["
    "\U0001f300-\U0001faff"  # simbol & pictograf (termasuk emoticon, transport, dst)
    "\U00002600-\U000027bf"  # simbol misc & dingbats (mis. ☕ ✨ ❤ dst)
    "\U0001f1e6-\U0001f1ff"  # bendera
    "\U00002190-\U000021ff"  # panah (kadang ikut dianggap 'emoji' oleh model)
    "\U0000fe0f"  # variation selector yang sering nempel di emoji
    "]+",
    flags=re.UNICODE,
)


def _strip_emoji_from_slide_texts(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Jaring pengaman: buang emoji dari 'slide_texts' (JANGAN dari 'caption', emoji
    di caption tetap boleh). Ini perlu ada di level KODE, bukan cuma diandalkan
    dari instruksi prompt, karena font yang dipakai untuk overlay gambar tidak
    bisa render emoji (hasilnya kotak putih rusak) -- kalau model sesekali masih
    lolos menaruh emoji walau sudah dilarang di prompt, ini tetap membersihkannya.
    """
    if "slide_texts" in item and isinstance(item["slide_texts"], list):
        item["slide_texts"] = [
            _EMOJI_PATTERN.sub("", t).strip() if isinstance(t, str) else t
            for t in item["slide_texts"]
        ]
    return item


def _apply_rotating_tagline(
    item: Dict[str, Any], rotation_index: int
) -> Dict[str, Any]:
    """
    Memaksa tagline yang benar (sesuai rotasi) di ujung caption, SEBELUM hashtag.
    Ini dilakukan di kode (bukan cuma diandalkan dari prompt) supaya rotasinya pasti
    benar dan konsisten -- kalau Gemini menulis tagline yang salah/beda kata, atau
    lupa nulis tagline sama sekali, fungsi ini yang membetulkan/menyisipkannya.
    'rotation_index' menentukan tagline mana yang dipakai (index % jumlah tagline).
    """
    if "caption" not in item or not isinstance(item["caption"], str):
        return item

    caption = item["caption"]
    # Buang dulu tagline manapun yang mungkin sudah ditulis Gemini, biar tidak dobel
    # atau salah rotasi.
    for tagline in BRAND_TAGLINES:
        caption = caption.replace(tagline, "")
    caption = re.sub(r"\n{3,}", "\n\n", caption).strip()

    chosen_tagline = BRAND_TAGLINES[rotation_index % len(BRAND_TAGLINES)]

    # Sisipkan tagline SEBELUM hashtag pertama (kalau ada), supaya urutannya:
    # cerita -> tagline -> hashtag. Kalau tidak ada hashtag, taruh di akhir saja.
    hashtag_pos = caption.find("#")
    if hashtag_pos != -1:
        before, after = caption[:hashtag_pos].rstrip(), caption[hashtag_pos:].strip()
        item["caption"] = f"{before}\n\n{chosen_tagline}\n\n{after}"
    else:
        item["caption"] = f"{caption}\n\n{chosen_tagline}"

    return item


def _fetch_tavily_context(target_date: date) -> str:
    """
    Mengambil beberapa berita teknologi terbaru lewat Tavily Search API, untuk
    dipakai sebagai "bahan bacaan" kategori "info_terkini" -- MENGGANTIKAN tool
    google_search bawaan Gemini (lihat catatan migrasi v9 di atas file ini).

    Bedanya dengan grounding lama: di sini PYTHON yang melakukan pencarian
    (bukan Gemini lewat tool call), hasilnya diformat jadi teks biasa, lalu
    disuntikkan ke prompt_user oleh pemanggil (generate_weekly_plan /
    regenerate_single_day). Gemini tinggal "membaca" teks itu, tidak melakukan
    pencarian sendiri -- jadi tidak butuh billing Google Cloud sama sekali.

    Cara dapat TAVILY_API_KEY (gratis, tanpa kartu kredit):
    1. Buka https://app.tavily.com/home lalu daftar (bisa pakai akun Google/GitHub
       atau email).
    2. Setelah login, API key default sudah otomatis tersedia di halaman
       Overview/Dashboard (biasanya diawali "tvly-...") -- tinggal di-copy,
       tidak perlu bikin baru kecuali mau key terpisah untuk keperluan lain.
    3. Tempel ke file .env lokal: TAVILY_API_KEY=tvly-xxxxxxxx
       Untuk GitHub Actions: tambahkan sebagai Repository Secret baru
       (Settings -> Secrets and variables -> Actions -> New repository secret),
       nama secret TAVILY_API_KEY, lalu tambahkan juga ke bagian `env:` step
       yang menjalankan run_planner.py di file workflow (.github/workflows/*.yml),
       sama seperti GEMINI_API_KEY sudah ada di sana.
    4. Free tier: 1.000 credit/bulan, TANPA kartu kredit, reset tiap awal bulan.
       1 kali basic search = 1 credit. Pemakaian di sini cuma ±1x per brand per
       minggu, jadi jauh di bawah kuota -- tapi tetap boleh dicek sisa kuotanya
       di dashboard Tavily kalau curiga ada pemakaian lain yang tidak terduga.
    """
    if tavily_client is None:
        raise ValueError(
            "❌ Error: TAVILY_API_KEY belum diset di environment variables, tapi "
            "hari ini butuh kategori 'info_terkini' yang perlu pencarian berita. "
            "Lihat docstring _fetch_tavily_context di src/llm.py untuk cara dapat "
            "API key gratisnya (app.tavily.com), lalu set TAVILY_API_KEY di .env "
            "(lokal) atau GitHub Secrets (untuk GitHub Actions)."
        )

    query = "berita teknologi terbaru dan viral minggu ini"
    try:
        result = tavily_client.search(
            query=query,
            topic="news",
            time_range="week",
            max_results=5,
            search_depth="basic",
        )
    except Exception as e:
        raise RuntimeError(
            f"❌ Gagal mengambil hasil pencarian dari Tavily: {e}"
        ) from e

    items = result.get("results", []) if isinstance(result, dict) else []
    if not items:
        return (
            "=== HASIL PENCARIAN BERITA TEKNOLOGI TERKINI (via Tavily) ===\n"
            "(Tidak ada hasil pencarian yang relevan ditemukan. Karena itu, JANGAN "
            "mengarang seolah-olah ada berita baru -- pilih topik teknologi umum "
            "yang memang benar adanya berdasarkan pengetahuan umum, dan jangan "
            "memastikan detail/angka/tanggal spesifik yang tidak bisa dipastikan.)"
        )

    lines = [
        "=== HASIL PENCARIAN BERITA TEKNOLOGI TERKINI "
        f"(via Tavily, per sekitar {target_date.isoformat()}) ==="
    ]
    for idx, item in enumerate(items, start=1):
        title = (item.get("title") or "").strip()
        content = (item.get("content") or "").strip()
        url = (item.get("url") or "").strip()
        published = (item.get("published_date") or "").strip()
        entry = f"{idx}. {title}"
        if published:
            entry += f" ({published})"
        if content:
            entry += f"\n   Ringkasan: {content[:400]}"
        if url:
            entry += f"\n   Sumber: {url}"
        lines.append(entry)

    return "\n".join(lines)


def _call_gemini(system_instruction: str, prompt_user: str) -> str:
    """
    Wrapper tunggal untuk memanggil Gemini lewat SDK baru (`google-genai`).

    CATATAN MIGRASI v9: dulu ada parameter `needs_search` yang mengaktifkan
    tool google_search + ganti model ke MODEL_NAME_SEARCH. Ini DIHAPUS --
    lihat catatan migrasi di bagian atas file ini soal alasannya (grounding
    butuh Cloud Billing aktif). Sekarang SEMUA pemanggilan pakai MODEL_NAME
    yang sama; kalau hari ini butuh info terkini, konteks pencarian sudah
    disuntikkan ke `prompt_user` sebelum fungsi ini dipanggil (lihat
    _fetch_tavily_context, dipanggil dari generate_weekly_plan /
    regenerate_single_day).
    """
    config: Dict[str, Any] = {"response_mime_type": "application/json"}

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=[system_instruction, prompt_user],
        config=config,
    )
    return response.text


def _parse_json_response(text: str) -> Any:
    """
    Membersihkan respons JSON jika Gemini tetap menyisipkan markdown block
    (meskipun JSON mode seharusnya mencegah ini, ini adalah langkah keamanan ekstra).
    """
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"❌ Gemini mengembalikan JSON yang tidak valid: {e}\nRaw text: {text[:200]}..."
        )


_TIP_KEYWORDS = (
    "coba ",
    "caranya ",
    "cara ",
    "tips ",
    "supaya ",
    "biar ",
    "tinggal ",
    "langkah ",
    "sekarang saya ",
    "terus saya ",
    "saya buka ",
    "saya pencet ",
    "saya tekan ",
    "saya pilih ",
    "saya usap ",
    "saya klik ",
    "saya langsung ",
    "saya atur ",
    "saya matikan ",
    "saya masuk ",
    "saya geser ",
    "saya tutup ",
    "saya ganti ",
    "saya cek ",
    "saya aktifkan ",
    "saya nonaktifkan ",
    "saya ketik ",
    "saya pakai ",
    "saya unduh ",
    "saya simpan ",
    "saya hapus ",
    "saya cari ",
    "saya panggil ",
    "saya nyalakan ",
    "akhirnya saya ",
    "ternyata saya ",
    "saya coba ",
)


def _warn_if_missing_tip(item: Dict[str, Any], category: str = "tips_hp") -> None:
    """
    Pengecekan ringan (heuristik kata kunci, BUKAN pemblokir) untuk membantu
    memantau apakah slide_texts[3] benar-benar berisi tips konkret seperti yang
    diwajibkan di system instruction. HANYA berlaku untuk kategori "tips_hp" --
    kategori "info_teknologi" memang TIDAK wajib ada tips actionable, jadi
    pengecekan ini dilewati supaya tidak menghasilkan warning palsu.
    """
    if category != "tips_hp":
        return
    slide_texts = item.get("slide_texts", [])
    if len(slide_texts) < 4:
        return
    tip_slide = slide_texts[3].lower()
    if not any(kw in tip_slide for kw in _TIP_KEYWORDS):
        print(
            f"   ⚠️ Slide 4 untuk tanggal {item.get('tanggal', '?')} sepertinya "
            f'belum berisi tips konkret (cek manual): "{slide_texts[3]}"'
        )


def _log_and_strip_complexity_analysis(
    item: Dict[str, Any], category: str = "tips_hp"
) -> Dict[str, Any]:
    """
    Field "analisis_kompleksitas" dan "detail_konkret_info" HANYA scratch-space
    supaya Gemini dipaksa mengevaluasi & memutuskan jumlah slide SEBELUM menulis
    "slide_texts" (lihat aturan #2 di _build_system_instruction) -- bukan field
    yang dipakai downstream (posting/DB/dsb). Di sini kita print dulu isinya untuk
    kebutuhan monitoring (supaya bisa dicek manual apakah reasoning-nya masuk
    akal), lalu buang kedua field itu dari dict supaya struktur data yang
    dikembalikan tetap sama seperti sebelum revisi ini (tidak menambah key baru
    yang tidak diharapkan pemanggil lain).

    Untuk "detail_konkret_info" (khusus kategori info_teknologi/info_terkini),
    kita juga cross-check dengan heuristik kata kunci/angka yang sama seperti
    _warn_if_info_detail_too_generic -- kalau field ini SENDIRI ternyata masih
    generik (model gagal patuh walau sudah diminta eksplisit), itu tanda checklist
    poin (d) masih belum cukup dipatuhi dan perlu direvisi lagi.
    """
    analisis = item.pop("analisis_kompleksitas", None)
    detail_konkret = item.pop("detail_konkret_info", None)
    jumlah_slide = len(item.get("slide_texts", []))

    if analisis:
        print(
            f"   🧮 [{item.get('tanggal', '?')}] analisis_kompleksitas -> {analisis} "
            f"(jumlah slide_texts final: {jumlah_slide})"
        )

    if category in ("info_teknologi", "info_terkini"):
        if not detail_konkret or detail_konkret.strip() in ("-", ""):
            print(
                f"   ⚠️ [{item.get('tanggal', '?')}] Field 'detail_konkret_info' "
                f"kosong/tidak diisi walau kategorinya info_teknologi/info_terkini "
                f"(cek manual, kemungkinan checklist poin (d) tidak dipatuhi)."
            )
        else:
            lower_detail = detail_konkret.lower()
            has_digit = any(ch.isdigit() for ch in lower_detail)
            has_marker = any(m in lower_detail for m in _INFO_CONCRETENESS_MARKERS)
            flag = "" if (has_digit or has_marker) else " ⚠️ (masih terlihat generik)"
            print(
                f"   🔎 [{item.get('tanggal', '?')}] detail_konkret_info -> "
                f'"{detail_konkret}"{flag}'
            )

    return item


def _log_slide_count_distribution(items: List[Dict[str, Any]]) -> None:
    """
    Mencatat distribusi jumlah slide dalam SATU batch generate (mis. 5:4, 6:2, 7:1),
    supaya efektivitas revisi "JUMLAH SLIDE FLEKSIBEL" (lihat _build_system_instruction
    & _log_and_strip_complexity_analysis) bisa diverifikasi lewat data dari waktu ke
    waktu -- bukan cuma kesan/anekdot dari cek manual satu-dua hari.
    """
    counts = Counter(len(item.get("slide_texts", [])) for item in items)
    distribusi = ", ".join(
        f"{jumlah} slide: {total} hari" for jumlah, total in sorted(counts.items())
    )
    print(f"   📊 Distribusi jumlah slide batch ini -> {distribusi}")


_INFO_CONCRETENESS_MARKERS = (
    "persen",
    "%",
    "kali lipat",
    " kali ",
    "juta",
    "miliar",
    "triliun",
    "ribu",
    " km",
    "kilometer",
    "meter",
    "detik",
    "menit per",
    "jam",
    "tahun ",
    "watt",
    "derajat",
    "ton",
    "misalnya",
    "contohnya",
    "dibanding",
    "seperti di",
    "di negara",
    "di amerika",
    "di jepang",
    "di eropa",
    "di china",
    "di korea",
    "di india",
    "rp",
    "dollar",
    "dolar",
)


def _warn_if_info_detail_too_generic(item: Dict[str, Any], category: str) -> None:
    """
    Pengecekan ringan (heuristik kata kunci/angka, BUKAN pemblokir) khusus untuk
    kategori info_teknologi/info_terkini -- membantu memantau apakah slide
    "detail/dampak" (slide sebelum penutup, roles[-2] pada INFO_ARC_TEMPLATES,
    lihat checklist poin (d) di _build_system_instruction) benar-benar sudah
    berisi detail konkret (angka/nama negara-perusahaan/perbandingan), atau
    masih generic restatement dari fakta hook. Ini murni untuk MONITORING lewat
    log (dicek manual belakangan), bukan validasi yang menolak/mengubah hasil,
    supaya bisa dipantau kalau grey-zone case seperti ini masih sering muncul.
    """
    if category not in ("info_teknologi", "info_terkini"):
        return
    slide_texts = item.get("slide_texts", [])
    if len(slide_texts) < 2:
        return
    detail_slide = slide_texts[-2].lower()
    has_digit = any(ch.isdigit() for ch in detail_slide)
    has_marker = any(m in detail_slide for m in _INFO_CONCRETENESS_MARKERS)
    if not (has_digit or has_marker):
        print(
            f"   ⚠️ Slide detail/dampak untuk tanggal {item.get('tanggal', '?')} "
            f"sepertinya masih generik, belum ada angka/contoh konkret (cek manual): "
            f'"{slide_texts[-2]}"'
        )


def _warn_if_invalid_slide_count(item: Dict[str, Any]) -> None:
    """
    Pengecekan ringan untuk memastikan jumlah slide berada di rentang 5-8
    dan jumlah slide_texts sama dengan image_prompts.
    """
    slide_texts = item.get("slide_texts", [])
    image_prompts = item.get("image_prompts", [])

    if not (5 <= len(slide_texts) <= 8):
        print(
            f"   ⚠️ Peringatan: Jumlah slide_texts untuk tanggal {item.get('tanggal', '?')} "
            f"adalah {len(slide_texts)}. Idealnya antara 5 hingga 8."
        )

    if len(slide_texts) != len(image_prompts):
        print(
            f"   ⚠️ Peringatan: Jumlah slide_texts ({len(slide_texts)}) tidak sama dengan "
            f"image_prompts ({len(image_prompts)}) untuk tanggal {item.get('tanggal', '?')}."
        )


# ==========================================
# FUNGSI UNTUK WORKFLOW A: WEEKLY PLANNER
# ==========================================


def generate_weekly_plan(
    brand_name: str,
    persona_prompt: str,
    start_date: date,
    num_days: int = 7,
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
    enable_persona_rotation: bool = False,
) -> List[Dict[str, Any]]:
    """
    Meminta Gemini membuat rencana konten untuk beberapa hari ke depan (default 7 hari).

    Parameter:
    - start_date: Tanggal hari pertama (biasanya Senin minggu depan).
    - previous_topics / previous_visual_objects: opsional, daftar topik/objek visual dari
      minggu-minggu sebelumnya supaya Gemini tidak mengulang hal yang sama.
    - enable_persona_rotation: kalau True, narator diselang-seling antara varian
      "bapak gaptek" dan "mama gaptek" antar hari (lihat PERSONA_VARIANTS).
      Default False -- REKOMENDASI kami: biarkan default ini, supaya identitas
      brand (siapa yang cerita) tetap konsisten & mudah dikenali followers. Yang
      diperluas cukup topik & analoginya (lihat SHARED_TOPIC_DOMAIN_BANK), bukan
      identitas naratornya. Aktifkan hanya kalau memang ingin eksperimen dua-suara
      dalam satu akun.
    """
    end_date = start_date + timedelta(days=num_days - 1)

    prompt_user = f"""
    Buatlah rencana konten dari tanggal {start_date.isoformat()} sampai {end_date.isoformat()}.
    Pastikan field "tanggal" di setiap item JSON diisi dengan tanggal yang berurutan dan persis sesuai rentang tersebut.
    """

    category_assignments = _assign_categories_for_days(num_days)
    arc_assignments = _assign_arcs_for_days(category_assignments)
    persona_assignments = _assign_personas_for_days(num_days, enable_persona_rotation)

    system_instruction = _build_system_instruction(
        brand_name,
        persona_prompt,
        num_days,
        arc_assignments,
        persona_assignments,
        category_assignments,
        previous_topics,
        previous_visual_objects,
    )

    # Ambil konteks berita via Tavily HANYA kalau ada hari "info_terkini" di
    # batch ini (menggantikan tool google_search -- lihat catatan migrasi v9
    # di bagian atas file & docstring _fetch_tavily_context).
    needs_search = "info_terkini" in category_assignments
    if needs_search:
        search_context = _fetch_tavily_context(start_date)
        prompt_user = f"{prompt_user}\n\n{search_context}"

    response_text = _call_gemini(system_instruction, prompt_user)

    # Parse dan validasi hasil
    parsed_data = _parse_json_response(response_text)

    if not isinstance(parsed_data, list):
        raise ValueError("❌ Format JSON dari Gemini bukan berupa Array/List.")

    for i, item in enumerate(parsed_data):
        category = (
            category_assignments[i] if i < len(category_assignments) else "tips_hp"
        )
        _warn_if_missing_tip(item, category)
        _warn_if_info_detail_too_generic(item, category)
        _warn_if_invalid_slide_count(item)
        _log_and_strip_complexity_analysis(item, category)
        _strip_emoji_from_slide_texts(item)
        _apply_rotating_tagline(item, i)

    _log_slide_count_distribution(parsed_data)

    return parsed_data


# ==========================================
# FUNGSI UNTUK WORKFLOW B: REGENERATE DAY
# ==========================================


def regenerate_single_day(
    brand_name: str,
    persona_prompt: str,
    target_date: date,
    specific_topic: Optional[str] = None,
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
    enable_persona_rotation: bool = False,
    arc_name: Optional[str] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Meminta Gemini membuat ulang rencana konten untuk SATU hari spesifik.

    Parameter tambahan:
    - category: opsional, "tips_hp" atau "info_teknologi" (lihat CONTENT_CATEGORIES)
      kalau mau kontrol manual saat regenerate. Kalau None, kategori dipilih
      acak (tanpa aturan "beda dari hari sebelumnya" karena ini 1 hari berdiri
      sendiri).
    - arc_name: opsional, pilih struktur cerita spesifik dari arc milik kategori
      yang dipakai (mis. "dulu_vs_sekarang" untuk tips_hp, atau
      "dulu_vs_sekarang_info" untuk info_teknologi). Kalau None, arc dipilih
      acak dari kategori yang bersangkutan.
    - enable_persona_rotation: sama seperti di generate_weekly_plan, tapi untuk
      1 hari ini saja efeknya cuma menentukan apakah dipakai varian default
      ("bapak") atau dipilih acak dari semua varian.
    """
    topik_instruksi = (
        f"Gunakan topik spesifik ini: '{specific_topic}'."
        if specific_topic
        else "Pilihlah topik yang menarik dan relevan secara acak."
    )

    prompt_user = f"""
    Buatlah rencana konten untuk SATU hari saja, yaitu tanggal {target_date.isoformat()}.
    {topik_instruksi}
    Pastikan field "tanggal" di JSON diisi persis dengan {target_date.isoformat()}.
    """

    if category:
        if category not in CONTENT_CATEGORIES:
            available = list(CONTENT_CATEGORIES.keys())
            raise ValueError(
                f"❌ Kategori '{category}' tidak dikenal. Pilihan yang tersedia: {available}"
            )
        resolved_category = category
    else:
        resolved_category = _assign_categories_for_days(1)[0]
    category_assignments = [resolved_category]

    arc_templates = CONTENT_CATEGORIES[resolved_category]["arc_templates"]
    if arc_name:
        matched = [a for a in arc_templates if a["name"] == arc_name]
        if not matched:
            available = [a["name"] for a in arc_templates]
            raise ValueError(
                f"❌ Arc '{arc_name}' tidak ditemukan untuk kategori '{resolved_category}'. "
                f"Pilihan yang tersedia: {available}"
            )
        arc_assignments = [matched[0]]
    else:
        arc_assignments = _assign_arcs_for_days(category_assignments)

    persona_assignments = _assign_personas_for_days(1, enable_persona_rotation)

    system_instruction = _build_system_instruction(
        brand_name,
        persona_prompt,
        1,
        arc_assignments,
        persona_assignments,
        category_assignments,
        previous_topics,
        previous_visual_objects,
    )

    # Ambil konteks berita via Tavily HANYA kalau kategori hari ini "info_terkini"
    # (menggantikan tool google_search -- lihat catatan migrasi v9 & docstring
    # _fetch_tavily_context).
    needs_search = resolved_category == "info_terkini"
    if needs_search:
        search_context = _fetch_tavily_context(target_date)
        prompt_user = f"{prompt_user}\n\n{search_context}"

    response_text = _call_gemini(system_instruction, prompt_user)

    # Parse hasil
    parsed_data = _parse_json_response(response_text)

    # Karena kita minta 1 hari, pastikan hasilnya adalah list yang berisi 1 dictionary
    if isinstance(parsed_data, list) and len(parsed_data) > 0:
        result = parsed_data[0]
    elif isinstance(parsed_data, dict):
        result = parsed_data
    else:
        raise ValueError("❌ Format JSON dari Gemini untuk single day tidak valid.")

    _warn_if_missing_tip(result, resolved_category)
    _warn_if_info_detail_too_generic(result, resolved_category)
    _warn_if_invalid_slide_count(result)
    _log_and_strip_complexity_analysis(result, resolved_category)
    _strip_emoji_from_slide_texts(result)
    _apply_rotating_tagline(result, target_date.toordinal())
    return result

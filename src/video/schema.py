# src/video_schema.py
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, PrivateAttr


class BigNumber(BaseModel):
    value: str = Field(description="Angka, misal '603'")
    unit: str = Field(description="Satuan, misal 'KM/JAM'")


class HookCounter(BaseModel):
    value: int = Field(description="Angka counter, misal 603")
    unit: str = Field(description="Satuan, misal 'KM/JAM'")
    start_word: str = Field(description="Kata pemicu mulai, misal 'enam'")
    end_word: str = Field(description="Kata pemicu akhir, misal 'tiga'")


class AnimItem(BaseModel):
    label: str = Field(default="", description="Label singkat item diagram")
    sub: str = Field(default="", description="Keterangan singkat item")
    val: Optional[int] = Field(default=None, description="Nilai angka 0-100 untuk diagram batang/gauge")
    text: str = Field(default="", description="Teks nilai tampil, misal '85%'")


class AnimSpec(BaseModel):
    title: str = Field(default="", description="Judul singkat diagram")
    note: str = Field(default="", description="Catatan kesimpulan singkat di bawah diagram")
    left: str = Field(default="", description="Label sisi kiri (untuk perbandingan sinyal)")
    right: str = Field(default="", description="Label sisi kanan (untuk perbandingan sinyal)")
    ok: str = Field(default="", description="Teks kondisi normal/aman")
    bad: str = Field(default="", description="Teks kondisi risiko/masalah")
    val: Optional[int] = Field(default=None, description="Nilai persentase utama 0-100")
    items: Optional[List[AnimItem]] = Field(default=None, description="Daftar item singkat (maks 4)")


class VideoScene(BaseModel):
    text: str = Field(
        description="Kalimat yang diucapkan VO. Tiap kalimat diakhiri . ? !. Maks 15 kata per kalimat."
    )
    prompt_gambar: str = Field(
        description="Prompt gambar bahasa Inggris. Tanpa teks, logo, angka. Subjek di tengah."
    )
    fx: Optional[str] = Field(
        default=None,
        description="Efek kamera. Isi 'hook' untuk adegan pembuka (atau kosongkan untuk gaya tenang). JANGAN pakai 'vib' untuk cerita misteri/urban stories.",
    )

    label: Optional[str] = Field(
        default=None,
        description="MITOS, FAKTA, SALAH, BENAR, HOAKS, BAHAYA, AMAN, TIPS",
    )

    step: Optional[int] = Field(
        default=None, description="Angka 1, 2, 3 untuk format langkah"
    )
    num: Optional[int] = Field(default=None, description="Angka countdown 3, 2, 1")
    time: Optional[str] = Field(
        default=None, description="Format jam '08.15' untuk format kasus"
    )

    big: Optional[BigNumber] = Field(default=None, description="Angka raksasa")

    chips: Optional[List[List[str]]] = Field(
        default=None,
        description="List chip. Format: [['kata_pemicu', 'JUDUL CHIP', 'sub judul']]",
    )
    pills: Optional[List[List[Any]]] = Field(
        default=None,
        description="Label pil singkat. Format: [['kata_pemicu', 'TEKS PIL', 0.5, 0.35]]",
    )
    anim: Optional[str] = Field(
        default=None,
        description="Jenis sorotan visual pada gambar untuk adegan teknis: flow (alur gerak) | wave_filter (pemindaian/sensor) | compare_bar (fokus perbandingan) | gauge_particles (titik aktivitas/energi) | dual_state (status kondisi) | steps_meter (tahap kerja), atau null.",
    )
    anim_word: Optional[str] = Field(
        default=None,
        description="1 kata kunci di field `text` adegan ini saat sorotan gambar mulai muncul.",
    )
    anim_spec: Optional[AnimSpec] = Field(
        default=None,
        description="Label penjelas komponen pada gambar: isi `title` (2-3 kata nama komponen/bagian di gambar) dan `note` (3-5 kata fungsi/cara kerjanya sesuai penjelasan adegan).",
    )


class VideoHook(BaseModel):
    line1: str = Field(
        description="Baris 1 teks hook raksasa (2-4 kata, huruf kapital)"
    )
    line2: str = Field(
        description="Baris 2 teks hook raksasa (2-5 kata, huruf kapital)"
    )

    counter: Optional[HookCounter] = Field(
        default=None, description="Counter angka opsional"
    )


class VideoScript(BaseModel):
    judul: str = Field(description="Judul video (maks 60 karakter)")
    slug: str = Field(
        description="Nama file unik tanpa spasi (huruf kecil, garis bawah)"
    )
    hook: VideoHook
    scenes: List[VideoScene] = Field(
        description="7-10 adegan. Adegan terakhir adalah penutup + ajakan."
    )
    prompt_cover: str = Field(description="Prompt gambar cover 9:16")
    judul_cover: List[str] = Field(
        description="List 2-3 baris teks untuk cover (huruf kapital)"
    )
    _animation_plan: List[Dict[str, Any]] = PrivateAttr(default_factory=list)

    @property
    def animation_plan(self) -> List[Dict[str, Any]]:
        return self._animation_plan

    @animation_plan.setter
    def animation_plan(self, value: List[Dict[str, Any]]) -> None:
        self._animation_plan = value


class VisualScene(BaseModel):
    kutipan: str = Field(
        default="",
        description="2-5 kata berurutan yang DISALIN PERSIS dari teks VO adegan yang sedang digambarkan.",
    )
    tampilkan_inti: bool = Field(
        default=False, description="True bila subjek_inti terlihat jelas di gambar ini."
    )
    jenis_visual: str = Field(
        default="foto", description="Salah satu: foto | cutaway | skema | proses"
    )
    subjek: str = Field(
        description="OBJEK/LOKASI utama yang harus terlihat, spesifik: bentuk, bahan, warna (Inggris)."
    )
    detail: str = Field(
        default="",
        description="Detail permukaan konkret: bahan, tekstur, warna, keausan, jumlah, ukuran relatif (Inggris).",
    )
    aksi: str = Field(default="", description="Apa yang sedang terjadi / bagian yang disorot (Inggris).")
    komposisi: str = Field(
        default="",
        description="Penataan ruang: apa di depan/tengah/belakang, kiri/kanan, ruang kosong (Inggris).",
    )
    latar: str = Field(default="", description="Latar tempat (Inggris).")
    kamera: str = Field(default="", description="Sudut + lensa + framing (Inggris).")
    cahaya: str = Field(default="", description="Pencahayaan (Inggris).")
    kata_wajib: List[str] = Field(
        default_factory=list,
        description="2-4 kata benda Inggris dari subjek yang HARUS terlihat dan tertulis di subjek/aksi/latar.",
    )


class VisualPlan(BaseModel):
    subjek_inti: str = Field(
        description="Fenomena/objek/tempat inti cerita yang harus sering terlihat (Inggris, spesifik)."
    )
    lokasi: str = Field(description="Lokasi nyata + ciri lanskap/arsitekturnya (Inggris, maks 14 kata).")
    era_musim: str = Field(description="Era dan musim/waktu hari dominan (Inggris, maks 8 kata).")
    palet: str = Field(description="Palet warna + mood yang selaras dengan gaya akun (Inggris, maks 10 kata).")
    adegan: List[VisualScene] = Field(description="TEPAT satu per adegan VO, urut.")
    cover: VisualScene = Field(description="Gambar cover: paling ikonik, menampilkan subjek_inti.")

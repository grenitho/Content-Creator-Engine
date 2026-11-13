# src/video_schema.py
from typing import List, Optional
from pydantic import BaseModel, Field


class BigNumber(BaseModel):
    value: str = Field(description="Angka, misal '603'")
    unit: str = Field(description="Satuan, misal 'KM/JAM'")


class HookCounter(BaseModel):
    value: int = Field(description="Angka counter, misal 603")
    unit: str = Field(description="Satuan, misal 'KM/JAM'")
    start_word: str = Field(description="Kata pemicu mulai, misal 'enam'")
    end_word: str = Field(description="Kata pemicu akhir, misal 'tiga'")


class VideoScene(BaseModel):
    text: str = Field(
        description="Kalimat yang diucapkan VO. Tiap kalimat diakhiri . ? !. Maks 15 kata per kalimat."
    )
    prompt_gambar: str = Field(
        description="Prompt gambar bahasa Inggris. Tanpa teks, logo, angka. Subjek di tengah."
    )
    fx: Optional[str] = Field(
        default=None,
        description="Efek kamera. Isi 'hook' untuk adegan pembuka (getar keras), 'vib' untuk adegan menegangkan (getar halus), atau biarkan kosong untuk zoom halus.",
    )

    label: Optional[str] = Field(
        default=None,
        description="MITOS, FAKTA, SALAH, BENAR, HOAKS, BAHAYA, AMAN, TIPS",
    )

    step: Optional[int] = Field(
        default=None, description="Angka 1, 2, 3 untuk format langkah"
    )
    num: Optional[int] = Field(default=None, description="Angka countdown 3, 2, 1")
    who: Optional[str] = Field(
        default=None, description="'anak' atau 'bapak' untuk format chat"
    )
    time: Optional[str] = Field(
        default=None, description="Format jam '08.15' untuk format kasus"
    )

    # Perubahan di sini: Ganti Dict menjadi BigNumber
    big: Optional[BigNumber] = Field(default=None, description="Angka raksasa")

    chips: Optional[List[List[str]]] = Field(
        default=None,
        description="List chip. Format: [['kata_pemicu', 'JUDUL CHIP', 'sub judul']]",
    )


class VideoHook(BaseModel):
    line1: str = Field(
        description="Baris 1 teks hook raksasa (2-4 kata, huruf kapital)"
    )
    line2: str = Field(
        description="Baris 2 teks hook raksasa (2-5 kata, huruf kapital)"
    )

    # Perubahan di sini: Ganti Dict menjadi HookCounter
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
        description="6-8 adegan. Adegan terakhir adalah ajakan follow."
    )
    prompt_cover: str = Field(description="Prompt gambar cover 9:16")
    judul_cover: List[str] = Field(
        description="List 2-3 baris teks untuk cover (huruf kapital)"
    )

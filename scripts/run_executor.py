# scripts/run_executor.py
#
# Env opsional:
#   DRY_RUN=1                 -> hanya validasi & ringkasan; TIDAK membuat gambar, TIDAK kirim
#                                ke Telegram, TIDAK mengubah database.
#   ALLOW_PARTIAL_CAROUSEL=1  -> tetap kirim carousel walau ada slide yang gagal dibuat
#                                (default: batal, supaya cerita tidak terpotong).
import html
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, image_gen, tg_bot
from src.tg_bot import CAPTION_LIMIT, parse_thread_script, send_thread


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "y")


def _notify(tg_token: str, tg_chat: str, text: str) -> None:
    """Kirim pesan Telegram tanpa menutupi error asli kalau pengiriman ikut gagal."""
    try:
        tg_bot.send_text_message(tg_token, tg_chat, text)
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ Gagal mengirim pesan ke Telegram: {e}")


def process_plan(plan: dict, dry_run: bool, allow_partial: bool) -> str:
    """
    Memproses SATU rencana. Mengembalikan "ok", "partial" (carousel terkirim tapi ada
    yang tidak beres, mis. thread gagal), atau "failed" (carousel tidak terkirim).
    """
    plan_id = plan["id"]
    brand = plan.get("brands") or {}
    brand_name = brand.get("brand_name", "?")
    tg_token = brand.get("tg_bot_token")
    tg_chat = brand.get("tg_chat_id")
    # 'engine' menentukan gaya CTA/prompt cadangan di image_gen (urban_stories vs tech_bapak).
    engine = brand.get("engine") or "tech_bapak"
    image_provider = brand.get("image_provider") or "auto"

    print(
        f"\n--- Memposting untuk Brand: {brand_name} (ID: {plan_id}, engine: {engine}, "
        f"gambar: {image_provider}) ---"
    )

    downloaded_images: list = []
    thread_image_path = None
    carousel_sent = False
    try:
        if not (tg_token and tg_chat):
            raise Exception("Data brand (token/chat Telegram) tidak lengkap.")

        caption = plan.get("caption") or ""
        # Kredit lisensi CC untuk slide yang memakai foto nyata (wajib hukum untuk
        # CC BY-SA dsb.). Bisa dimatikan lewat env PHOTO_CREDIT_ENABLED=0.
        if os.environ.get("PHOTO_CREDIT_ENABLED", "1") not in ("0", "false", "off"):
            meta = getattr(image_gen, "LAST_PHOTO_META", []) or []
            credits = []
            for m in meta:
                lic = (m.get("license") or "").lower()
                if "cc" in lic or "creative" in lic:
                    who = (m.get("title") or "").replace("File:", "").strip()[:60]
                    credits.append(
                        f"{who} via {m.get('provider','wikimedia')} ({m.get('license')})"
                    )
            if credits:
                caption += "\n\nKredit foto: " + "; ".join(dict.fromkeys(credits))
        prompts = plan.get("image_prompts") or []
        slide_texts = plan.get("slide_texts") or []
        tweets = parse_thread_script(plan.get("thread_script"))

        # Validasi: slide_texts harus ada dan jumlahnya sama dengan prompts
        if not slide_texts or len(slide_texts) != len(prompts):
            raise Exception(
                f"Jumlah slide_texts ({len(slide_texts)}) tidak sama dengan "
                f"image_prompts ({len(prompts)}). Data tidak valid."
            )

        # Sabuk pengaman batas media group Telegram (maks 10): bila plan terlanjur
        # berisi lebih, LIPAT slide kelebihan ke slide penutup (teks digabung, prompt
        # terakhir dibuang) supaya informasi tidak hilang dan posting tidak gagal.
        if len(slide_texts) > 10 or len(prompts) > 10:
            n = min(len(slide_texts), len(prompts))
            while n > 10:
                slide_texts[n - 2] = slide_texts[n - 2] + " " + slide_texts[n - 1]
                slide_texts.pop()
                prompts.pop()
                n -= 1
            print(
                f"   ⚠️ Plan berisi >10 slide; dilipat menjadi {len(slide_texts)} slide "
                "(teks digabung ke slide sebelumnya, tidak ada informasi dibuang)."
            )
        # Validasi dini (SEBELUM membuang kuota gambar): batas media group Telegram + data kosong.
        if not (2 <= len(prompts) <= 10):
            raise Exception(
                f"Jumlah slide ({len(prompts)}) di luar batas carousel Telegram (2-10)."
            )
        if any(
            not (isinstance(x, str) and x.strip())
            for x in list(prompts) + list(slide_texts)
        ):
            raise Exception(
                "Ada image_prompt atau slide_text yang kosong. Data tidak valid."
            )

        caption_len = len(html.escape(caption, quote=False))
        if caption_len > CAPTION_LIMIT:
            print(
                f"⚠️ Caption {caption_len} karakter (> {CAPTION_LIMIT}); bagian akhir "
                f"(hashtag) akan terpotong oleh Telegram."
            )

        if dry_run:
            print(
                f"🧪 [DRY RUN] topik: {plan.get('topik')}\n"
                f"   engine: {engine} | gambar: {image_provider}\n"
                f"   slide: {len(slide_texts)} | prompt: {len(prompts)} | "
                f"caption: {caption_len} karakter | thread: {len(tweets)} tweet | "
                f"gambar thread: {'ada prompt' if plan.get('thread_image_prompt') else 'pakai prompt slide 1'} | "
                f"status: {plan.get('status')}"
            )
            return "ok"

        # A. Generate gambar dengan text overlay
        print("🖼️  Memulai generate gambar dengan text overlay...")
        downloaded_images = image_gen.generate_images(
            prompts,
            slide_texts,
            brand_name,
            plan_id,
            image_provider=image_provider,
            engine=engine,
            has_cover=int(plan.get("slide_schema_version") or 1) >= 2,
            photo_queries=plan.get("photo_queries"),
        )

        if len(downloaded_images) < 2:
            raise Exception(
                "Jumlah gambar yang berhasil dibuat kurang dari 2. Tidak bisa membuat carousel."
            )
        if len(downloaded_images) < len(prompts):
            msg = (
                f"Hanya {len(downloaded_images)}/{len(prompts)} gambar berhasil dibuat."
            )
            if not allow_partial:
                raise Exception(
                    msg
                    + " Carousel tidak dikirim supaya cerita tidak terpotong "
                    + "(jalankan ulang, atau set ALLOW_PARTIAL_CAROUSEL=1)."
                )
            print(f"⚠️ {msg} Tetap dikirim karena ALLOW_PARTIAL_CAROUSEL aktif.")

        # A2. Mode PRATINJAU: simpan gambar lokal, JANGAN kirim, JANGAN ubah status.
        if _env_flag("NO_POST"):
            import shutil

            prev = os.path.join(
                "preview_executor",
                str(plan.get("tanggal_rencana", "")),
                (brand_name or "brand").replace(" ", "_"),
            )
            os.makedirs(prev, exist_ok=True)
            for i, im in enumerate(downloaded_images, 1):
                dst = os.path.join(prev, "slide_%02d.jpg" % i)
                shutil.copy(im, dst)
                print("   💾 tersimpan:", dst)
            print(
                "🧪 NO_POST aktif: gambar hanya disimpan lokal, tidak dikirim ke "
                "Telegram dan status plan tidak diubah."
            )
            return "preview"

        # B. Kirim carousel
        print("📤 Mengirim carousel ke Telegram...")
        tg_bot.send_carousel(tg_token, tg_chat, caption, downloaded_images)
        carousel_sent = True

        # C. Tandai 'done' SEGERA setelah carousel terkirim. Kalau thread gagal nanti,
        # menjalankan ulang executor tidak akan memposting carousel yang sama dua kali.
        status = "ok"
        print("✅ Menandai konten sebagai 'done'...")
        try:
            db.mark_plan_as_done(plan_id)
        except Exception as e:  # noqa: BLE001
            status = "partial"
            print(f"❌ Carousel terkirim tapi gagal menandai 'done': {e}")
            _notify(
                tg_token,
                tg_chat,
                f"⚠️ <b>Executor:</b> carousel {html.escape(brand_name)} SUDAH terkirim, "
                f"tetapi status di database gagal diubah ke 'done'. Ubah manual di "
                f"Supabase supaya tidak terkirim ulang.\n\nDetail: {html.escape(str(e)[:200])}",
            )

        # D. Kirim draf thread (terisolasi: kegagalannya tidak membatalkan carousel)
        if tweets:
            # Gambar pembuka thread (polos, tanpa teks). Gagal -> thread tetap terkirim tanpa gambar.
            thread_prompt = (plan.get("thread_image_prompt") or "").strip()
            if not thread_prompt and prompts:
                # Baris lama (dibuat sebelum kolom thread_image_prompt ada): turunkan dari slide 1.
                thread_prompt = image_gen.prompt_for_thread_from_slide(prompts[0])
            thread_image_path = image_gen.generate_thread_image(
                thread_prompt,
                brand_name,
                plan_id,
                image_provider=image_provider,
                engine=engine,
            )

            import re as _re
            raw_ts = plan.get("thread_script") or ""
            x_tweets = [m.strip() for m in _re.findall(r"\[TWEET\s+\d+\]\s*(.*?)(?=\n\s*\[(?:TWEET|THREADS)\s+\d+\]|\Z)", raw_ts, _re.S) if m.strip()]
            th_posts = [m.strip() for m in _re.findall(r"\[THREADS\s+\d+\]\s*(.*?)(?=\n\s*\[(?:TWEET|THREADS)\s+\d+\]|\Z)", raw_ts, _re.S) if m.strip()]
            if not x_tweets:
                x_tweets = tweets
            print(f"?? Mengirim draf {'X' if th_posts else 'Thread'} ke Telegram ({len(x_tweets)} tweet)...")
            try:
                sent = send_thread(
                    tg_token,
                    tg_chat,
                    plan.get("topik") or "",
                    x_tweets,
                    image_path=thread_image_path,
                    platform_label="X (H-F-K-T)" if th_posts else "X/Threads",
                    item_label="tweet",
                )
                print(f"? Draf X berhasil dikirim! ({sent} tweet)")
                if th_posts:
                    print(f"?? Mengirim draf Threads ke Telegram ({len(th_posts)} post)...")
                    sent_th = send_thread(
                        tg_token,
                        tg_chat,
                        plan.get("topik") or "",
                        th_posts,
                        image_path=None,
                        platform_label="Threads (H-P-B-J-T)",
                        item_label="post",
                    )
                    print(f"? Draf Threads berhasil dikirim! ({sent_th} post)")
            except Exception as e:  # noqa: BLE001
                status = "partial"
                print(f"❌ Draf thread gagal/terpotong: {e}")
                _notify(
                    tg_token,
                    tg_chat,
                    f"⚠️ <b>Executor:</b> carousel {html.escape(brand_name)} terkirim, "
                    f"tetapi draf thread gagal/terpotong. Teks lengkap thread ada di "
                    f"kolom thread_script (Supabase).\n\nDetail: {html.escape(str(e)[:200])}",
                )
        else:
            print("⚠️ Tidak ada thread_script untuk hari ini.")

        print(f"🎉 Brand {brand_name} berhasil diposting!")
        return status

    except Exception as e:  # noqa: BLE001
        print(f"❌ Gagal memposting untuk {brand_name}: {e}")
        if tg_token and tg_chat:
            _notify(
                tg_token,
                tg_chat,
                f"❌ <b>Error Executor:</b> Gagal posting konten hari ini untuk "
                f"{html.escape(brand_name)}.\n\nDetail: {html.escape(str(e)[:200])}",
            )
        return "partial" if carousel_sent else "failed"
    finally:
        leftovers = downloaded_images + (
            [thread_image_path] if thread_image_path else []
        )
        if leftovers:
            print("🧹 Membersihkan file gambar sementara...")
            image_gen.cleanup_images(leftovers)


def main():
    dry_run = _env_flag("DRY_RUN")
    allow_partial = _env_flag("ALLOW_PARTIAL_CAROUSEL")

    print(
        "📤 [EXECUTOR] Memulai proses posting harian..."
        + (" (DRY RUN)" if dry_run else "")
    )

    # Kalau TARGET_DATE diisi, ambil plan untuk tanggal itu (untuk pratinjau/uji).
    # Tanpa TARGET_DATE, tetap pakai hari ini (perilaku normal).
    _target_date_env = os.environ.get("TARGET_DATE", "").strip()
    if _target_date_env:
        today_plans = db.get_plans_for_date(_target_date_env)
    else:
        today_plans = db.get_today_plans()
    # Filter opsional untuk pratinjau/operasi per brand & per tanggal:
    #   TARGET_DATE=2026-10-10  TARGET_BRAND=bapakgaptek
    target_date = os.environ.get("TARGET_DATE", "").strip()
    target_brand = os.environ.get("TARGET_BRAND", "").strip().lower()
    if target_date:
        today_plans = [
            p for p in today_plans if p.get("tanggal_rencana") == target_date
        ]
    if target_brand:
        today_plans = [
            p
            for p in today_plans
            if (p.get("brands") or {}).get("brand_name", "").lower() == target_brand
        ]
    if target_date or target_brand:
        print(
            f"🎯 Filter aktif: tanggal={target_date or 'hari ini'} "
            f"brand={target_brand or 'semua'} -> {len(today_plans)} plan."
        )
    # === TAMBAHKAN FILTER INI ===
    target_brand_env = os.environ.get("TARGET_BRAND", "").strip()
    if target_brand_env:
        today_plans = [
            p
            for p in today_plans
            if p.get("brands", {}).get("brand_name", "").lower()
            == target_brand_env.lower()
        ]
        if not today_plans:
            print(
                f"⚠️ Tidak ada rencana untuk brand '{target_brand_env}' hari ini. Selesai."
            )
            return
        print(f"🎯 [FILTER] Hanya memproses brand: {target_brand_env}")
    # ============================

    if not today_plans:
        print("⚠️ Tidak ada rencana konten untuk hari ini. Selesai.")
        return

    print(f"📋 Ditemukan {len(today_plans)} konten untuk diposting hari ini.")

    results = [process_plan(p, dry_run, allow_partial) for p in today_plans]

    print("\n🏁 [EXECUTOR] Selesai memproses semua konten hari ini!")
    if any(r != "ok" for r in results):
        print(f"⚠️ Ringkasan: {results}")
        sys.exit(1)  # tandai run GitHub Actions sebagai gagal supaya terlihat


if __name__ == "__main__":
    main()

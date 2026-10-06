-- ============================================================
--  MIGRASI: slide_schema_version  (fitur Cover Slide)
--  Jalankan di Supabase Dashboard > SQL Editor SEBELUM merge branch
--  feat/cover-slide ke main.
-- ============================================================
-- Arti nilai:
--   1 = struktur LAMA  : slide_texts[0] adalah hook narasi (tanpa cover)
--   2 = struktur BARU  : slide_texts[0] adalah judul cover; hook narasi di index 1
--
-- Default 1 membuat SELURUH baris lama (31 baris, termasuk 10 draft) otomatis
-- dianggap struktur lama -> executor merendernya seperti sebelumnya.
-- Tidak ada data yang diubah atau dihapus oleh migrasi ini.
-- ============================================================

alter table public.content_plans
  add column if not exists slide_schema_version smallint not null default 1;

comment on column public.content_plans.slide_schema_version is
  '1 = slide_texts tanpa cover (lama); 2 = slide_texts[0] adalah judul cover.';

-- ---------- VERIFIKASI ----------
select column_name, data_type, column_default, is_nullable
from information_schema.columns
where table_schema = 'public'
  and table_name = 'content_plans'
  and column_name = 'slide_schema_version';
-- harus: slide_schema_version | smallint | 1 | NO

select slide_schema_version, count(*)
from public.content_plans
group by 1;
-- harus: 1 | 31   (semua baris lama otomatis versi 1)

-- ---------- ROLLBACK (bila diperlukan) ----------
-- alter table public.content_plans drop column if exists slide_schema_version;

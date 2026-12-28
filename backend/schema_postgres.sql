-- Skema PostgreSQL Sales Dashboard (gabungan semua file *_schema.sql, tanpa hal khusus Supabase).
-- AMAN dijalankan berulang: tidak menghapus tabel/data; hanya membuat yang belum ada.
-- Dipakai oleh: python setup_postgres.py   (atau: psql -d <db> -f schema_postgres.sql)

CREATE TABLE IF NOT EXISTS public.agg_brand_customer_month (
    brand text NOT NULL,
    customer_code text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    revenue numeric,
    bills integer
);

CREATE TABLE IF NOT EXISTS public.agg_category_month (
    kategori text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric,
    bills integer,
    customer_aktif integer
);

CREATE TABLE IF NOT EXISTS public.agg_category_pairing (
    kategori_a text NOT NULL,
    kategori_b text NOT NULL,
    tahun integer NOT NULL,
    jumlah_nota_bersama integer,
    support numeric,
    confidence numeric,
    lift numeric
);

CREATE TABLE IF NOT EXISTS public.agg_cohort_retention (
    cohort_bulan text NOT NULL,
    bulan_ke_n integer NOT NULL,
    customer_aktif integer,
    revenue numeric,
    pct_retained numeric
);

CREATE TABLE IF NOT EXISTS public.agg_customer_category (
    customer_code text NOT NULL,
    kategori text NOT NULL,
    revenue numeric,
    qty_bills integer,
    last_purchase_date date
);

CREATE TABLE IF NOT EXISTS public.agg_customer_category_month (
    customer_code text NOT NULL,
    kategori text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric,
    bills integer
);

CREATE TABLE IF NOT EXISTS public.agg_customer_month (
    customer_code text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric,
    bills integer,
    status_lifecycle text
);

CREATE TABLE IF NOT EXISTS public.agg_discount_category_month (
    kategori text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    revenue_gross numeric,
    revenue_net numeric,
    disc_amount numeric,
    disc_pct_rata2 numeric
);

CREATE TABLE IF NOT EXISTS public.agg_province_category (
    province_code text NOT NULL,
    kategori text NOT NULL,
    tahun integer NOT NULL,
    revenue numeric,
    jumlah_customer integer
);

CREATE TABLE IF NOT EXISTS public.agg_province_month (
    province_code text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    revenue numeric,
    bills integer,
    customer_aktif integer,
    customer_baru integer,
    customer_lost integer,
    revenue_at_risk numeric,
    customer_overdue integer,
    aov numeric
);

CREATE TABLE IF NOT EXISTS public.agg_province_salesperson (
    province_code text NOT NULL,
    slp_name text NOT NULL,
    tahun integer NOT NULL,
    revenue numeric,
    jumlah_customer integer
);

CREATE TABLE IF NOT EXISTS public.agg_revenue_bucket_month (
    kelompok text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric
);

CREATE TABLE IF NOT EXISTS public.agg_salesperson_category_month (
    slp_name text NOT NULL,
    kategori text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric,
    bills integer
);

CREATE TABLE IF NOT EXISTS public.agg_salesperson_customer_month (
    slp_name text NOT NULL,
    customer_code text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric,
    bills integer
);

CREATE TABLE IF NOT EXISTS public.agg_salesperson_month (
    slp_name text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    channel text NOT NULL,
    revenue numeric,
    bills integer,
    aov numeric,
    customer_aktif integer,
    customer_new integer,
    customer_repeat integer,
    customer_reactivated integer,
    customer_lost integer,
    revenue_new numeric,
    revenue_repeat numeric,
    revenue_reactivated numeric,
    revenue_lost numeric
);

CREATE TABLE IF NOT EXISTS public.agg_sku_month (
    item_no text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    revenue numeric,
    quantity numeric,
    unit text,
    jumlah_customer integer,
    harga_rata2 numeric
);

CREATE TABLE IF NOT EXISTS public.agg_sku_year (
    item_no text NOT NULL,
    tahun integer NOT NULL,
    revenue numeric,
    quantity numeric,
    unit text,
    jumlah_customer integer,
    harga_rata2 numeric
);

CREATE TABLE IF NOT EXISTS public.customer_group (
    customer_code text NOT NULL,
    group_name text,
    sales_employee text,
    customer_name text
);

CREATE TABLE IF NOT EXISTS public.customer_master (
    customer_code text NOT NULL,
    customer_name text,
    create_date date,
    wilayah_raw text,
    group_name text,
    pymnt_group text,
    is_active_master boolean,
    master_updated_at timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.dashboard_cache (
    cache_key text NOT NULL,
    payload jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.dim_customer (
    customer_code text NOT NULL,
    customer_name text,
    first_order_date date,
    last_order_date date,
    total_revenue numeric,
    jumlah_bulan_aktif integer,
    avg_spending_per_month_active numeric,
    tier text,
    interval_normal_hari numeric,
    days_since_last_order integer,
    recency_ratio numeric,
    frequency numeric,
    monetary numeric,
    segmen_rfm text,
    status text,
    salesperson_utama text,
    channel_utama text,
    revenue_at_risk numeric,
    jumlah_bills integer,
    jumlah_kategori_pernah_dibeli integer,
    province_code text,
    province_name text,
    region_pulau text,
    is_territory boolean,
    non_territory_type text,
    group_name text,
    pymnt_group text,
    create_date date,
    is_active_master boolean,
    umur_customer_bulan integer,
    kategori_favorit text,
    item_favorit text,
    item_favorit_desc text,
    sub_item_favorit text,
    kode_c text,
    salesperson_history jsonb
);

CREATE TABLE IF NOT EXISTS public.dim_item (
    item_no text NOT NULL,
    item_desc text,
    kategori text,
    is_produk_inti boolean,
    brand text,
    first_sold date,
    last_sold date
);

CREATE TABLE IF NOT EXISTS public.dim_province (
    province_code text NOT NULL,
    province_name text,
    region_pulau text,
    geojson_id text
);

CREATE TABLE IF NOT EXISTS public.dim_province_stats (
    province_code text NOT NULL,
    tahun integer NOT NULL,
    customer_terdaftar integer,
    customer_aktif integer,
    customer_tidur integer,
    tingkat_aktivasi numeric
);

CREATE TABLE IF NOT EXISTS public.dim_salesperson (
    slp_name text NOT NULL,
    spv text,
    is_tim_inti_k25 boolean,
    is_non_person boolean,
    total_revenue numeric,
    tipe text,
    kode_sp text,
    tim text,
    aktif_q4 boolean,
    branch_utama text,
    display_group text,
    first_txn date,
    tenure_bulan integer,
    n_customer integer,
    n_aktif integer,
    n_tidak_aktif integer,
    n_hilang integer,
    churn_rate numeric,
    net_avg_cust numeric,
    pct_cust_tumbuh numeric,
    aov_tahun_ini numeric,
    aov_tahun_lalu numeric,
    aov_trend numeric,
    retention_rate numeric,
    retensi_aktif double precision
);

CREATE TABLE IF NOT EXISTS public.kode_c_meta (
    kode_c text NOT NULL,
    is_non_sales boolean DEFAULT false NOT NULL,
    catatan text
);

CREATE TABLE IF NOT EXISTS public.map_c_salesperson (
    kode_c text NOT NULL,
    slp_name text NOT NULL,
    valid_from date NOT NULL,
    valid_to date
);

CREATE TABLE IF NOT EXISTS public.map_c_spv (
    kode_c text NOT NULL,
    spv text NOT NULL,
    valid_from date NOT NULL,
    valid_to date
);

CREATE TABLE IF NOT EXISTS public.map_customer_c (
    customer_code text NOT NULL,
    kode_c text NOT NULL,
    valid_from date NOT NULL,
    valid_to date
);

CREATE TABLE IF NOT EXISTS public.settings_salesperson (
    slp_name text NOT NULL,
    tahun integer NOT NULL,
    channel text,
    spv text,
    aktif boolean DEFAULT true
);

CREATE TABLE IF NOT EXISTS public.settings_salesperson_group (
    slp_name text NOT NULL,
    tahun integer NOT NULL,
    grup text
);

CREATE TABLE IF NOT EXISTS public.settings_target (
    slp_name text NOT NULL,
    tahun integer NOT NULL,
    target numeric
);

CREATE TABLE IF NOT EXISTS public.settings_target_branch (
    slp_name text NOT NULL,
    branch text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    target numeric
);

CREATE TABLE IF NOT EXISTS public.sp_master (
    slp_name text NOT NULL,
    tipe text,
    kode_sp text,
    tim text,
    aktif_q4 boolean,
    branch_utama text
);

CREATE TABLE IF NOT EXISTS public.target_c (
    kode_c text NOT NULL,
    tahun integer NOT NULL,
    bulan integer NOT NULL,
    target numeric DEFAULT 0 NOT NULL
);

CREATE TABLE IF NOT EXISTS public.transactions (
    id bigint NOT NULL,
    document_number bigint,
    posting_date date,
    due_date date,
    customer_code text,
    customer_name text,
    item_no text,
    item_description text,
    kategori text,
    warehouse_code text,
    quantity integer,
    unit text,
    harga_awal numeric,
    disc_per_row numeric,
    harga_jual numeric,
    row_total numeric,
    disc_for_document numeric,
    new_row_total numeric,
    slp_name text,
    branch text,
    status_payment text,
    year integer,
    uploaded_at timestamp with time zone DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS public.transactions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.transactions_id_seq OWNED BY public.transactions.id;

CREATE TABLE IF NOT EXISTS public.upload_history (
    id bigint NOT NULL,
    filename text,
    uploaded_at timestamp with time zone DEFAULT now(),
    rows_imported integer,
    rows_skipped integer,
    years_covered text[],
    replace_mode boolean
);

CREATE SEQUENCE IF NOT EXISTS public.upload_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.upload_history_id_seq OWNED BY public.upload_history.id;

ALTER TABLE ONLY public.transactions ALTER COLUMN id SET DEFAULT nextval('public.transactions_id_seq'::regclass);

ALTER TABLE ONLY public.upload_history ALTER COLUMN id SET DEFAULT nextval('public.upload_history_id_seq'::regclass);

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_brand_customer_month
    ADD CONSTRAINT agg_brand_customer_month_pkey PRIMARY KEY (brand, customer_code, tahun, bulan);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_category_month
    ADD CONSTRAINT agg_category_month_pkey PRIMARY KEY (kategori, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_category_pairing
    ADD CONSTRAINT agg_category_pairing_pkey PRIMARY KEY (kategori_a, kategori_b, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_cohort_retention
    ADD CONSTRAINT agg_cohort_retention_pkey PRIMARY KEY (cohort_bulan, bulan_ke_n);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_customer_category_month
    ADD CONSTRAINT agg_customer_category_month_pkey PRIMARY KEY (customer_code, kategori, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_customer_category
    ADD CONSTRAINT agg_customer_category_pkey PRIMARY KEY (customer_code, kategori);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_customer_month
    ADD CONSTRAINT agg_customer_month_pkey PRIMARY KEY (customer_code, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_discount_category_month
    ADD CONSTRAINT agg_discount_category_month_pkey PRIMARY KEY (kategori, tahun, bulan);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_province_category
    ADD CONSTRAINT agg_province_category_pkey PRIMARY KEY (province_code, kategori, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_province_month
    ADD CONSTRAINT agg_province_month_pkey PRIMARY KEY (province_code, tahun, bulan);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_province_salesperson
    ADD CONSTRAINT agg_province_salesperson_pkey PRIMARY KEY (province_code, slp_name, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_revenue_bucket_month
    ADD CONSTRAINT agg_revenue_bucket_month_pkey PRIMARY KEY (kelompok, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_salesperson_category_month
    ADD CONSTRAINT agg_salesperson_category_month_pkey PRIMARY KEY (slp_name, kategori, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_salesperson_customer_month
    ADD CONSTRAINT agg_salesperson_customer_month_pkey PRIMARY KEY (slp_name, customer_code, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_salesperson_month
    ADD CONSTRAINT agg_salesperson_month_pkey PRIMARY KEY (slp_name, tahun, bulan, channel);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_sku_month
    ADD CONSTRAINT agg_sku_month_pkey PRIMARY KEY (item_no, tahun, bulan);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.agg_sku_year
    ADD CONSTRAINT agg_sku_year_pkey PRIMARY KEY (item_no, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.customer_group
    ADD CONSTRAINT customer_group_pkey PRIMARY KEY (customer_code);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.customer_master
    ADD CONSTRAINT customer_master_pkey PRIMARY KEY (customer_code);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.dashboard_cache
    ADD CONSTRAINT dashboard_cache_pkey PRIMARY KEY (cache_key);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.dim_customer
    ADD CONSTRAINT dim_customer_pkey PRIMARY KEY (customer_code);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.dim_item
    ADD CONSTRAINT dim_item_pkey PRIMARY KEY (item_no);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.dim_province
    ADD CONSTRAINT dim_province_pkey PRIMARY KEY (province_code);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.dim_province_stats
    ADD CONSTRAINT dim_province_stats_pkey PRIMARY KEY (province_code, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.dim_salesperson
    ADD CONSTRAINT dim_salesperson_pkey PRIMARY KEY (slp_name);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.kode_c_meta
    ADD CONSTRAINT kode_c_meta_pkey PRIMARY KEY (kode_c);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.map_c_salesperson
    ADD CONSTRAINT map_c_salesperson_pkey PRIMARY KEY (kode_c, valid_from);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.map_c_spv
    ADD CONSTRAINT map_c_spv_pkey PRIMARY KEY (kode_c, valid_from);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.map_customer_c
    ADD CONSTRAINT map_customer_c_pkey PRIMARY KEY (customer_code, valid_from);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.settings_salesperson_group
    ADD CONSTRAINT settings_salesperson_group_pkey PRIMARY KEY (slp_name, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.settings_salesperson
    ADD CONSTRAINT settings_salesperson_pkey PRIMARY KEY (slp_name, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.settings_target_branch
    ADD CONSTRAINT settings_target_branch_pkey PRIMARY KEY (slp_name, branch, tahun, bulan);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.settings_target
    ADD CONSTRAINT settings_target_pkey PRIMARY KEY (slp_name, tahun);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.sp_master
    ADD CONSTRAINT sp_master_pkey PRIMARY KEY (slp_name);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.target_c
    ADD CONSTRAINT target_c_pkey PRIMARY KEY (kode_c, tahun, bulan);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

DO $$ BEGIN
  ALTER TABLE ONLY public.upload_history
    ADD CONSTRAINT upload_history_pkey PRIMARY KEY (id);
EXCEPTION WHEN duplicate_table OR duplicate_object OR invalid_table_definition THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS idx_abcm_brand ON public.agg_brand_customer_month USING btree (brand, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_accm_cust ON public.agg_customer_category_month USING btree (customer_code, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_acm_channel ON public.agg_category_month USING btree (channel, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_acm_kat ON public.agg_category_month USING btree (kategori, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_acustcat_cust ON public.agg_customer_category USING btree (customer_code);

CREATE INDEX IF NOT EXISTS idx_acustm_ch ON public.agg_customer_month USING btree (channel, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_acustm_cust ON public.agg_customer_month USING btree (customer_code, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_adcm_kat ON public.agg_discount_category_month USING btree (kategori, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_apc_prov ON public.agg_province_category USING btree (province_code, tahun);

CREATE INDEX IF NOT EXISTS idx_apm_prov ON public.agg_province_month USING btree (province_code, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_aps_prov ON public.agg_province_salesperson USING btree (province_code, tahun);

CREATE INDEX IF NOT EXISTS idx_ascm_slp ON public.agg_salesperson_customer_month USING btree (slp_name, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_askum_item ON public.agg_sku_month USING btree (item_no, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_aspm_slp ON public.agg_salesperson_month USING btree (slp_name, tahun, bulan);

CREATE INDEX IF NOT EXISTS idx_cg_group ON public.customer_group USING btree (group_name);

CREATE INDEX IF NOT EXISTS idx_dc_channel ON public.dim_customer USING btree (channel_utama);

CREATE INDEX IF NOT EXISTS idx_dc_kode_c ON public.dim_customer USING btree (kode_c);

CREATE INDEX IF NOT EXISTS idx_dc_province ON public.dim_customer USING btree (province_code);

CREATE INDEX IF NOT EXISTS idx_dc_segmen ON public.dim_customer USING btree (segmen_rfm);

CREATE INDEX IF NOT EXISTS idx_dc_slp ON public.dim_customer USING btree (salesperson_utama);

CREATE INDEX IF NOT EXISTS idx_dc_status ON public.dim_customer USING btree (status);

CREATE INDEX IF NOT EXISTS idx_dc_territory ON public.dim_customer USING btree (is_territory);

CREATE INDEX IF NOT EXISTS idx_dc_tier ON public.dim_customer USING btree (tier);

CREATE INDEX IF NOT EXISTS idx_dps_prov ON public.dim_province_stats USING btree (province_code, tahun);

CREATE INDEX IF NOT EXISTS idx_mcc_code ON public.map_customer_c USING btree (customer_code);

CREATE INDEX IF NOT EXISTS idx_mcs_kode ON public.map_c_salesperson USING btree (kode_c);

CREATE INDEX IF NOT EXISTS idx_mcspv_kode ON public.map_c_spv USING btree (kode_c);

CREATE INDEX IF NOT EXISTS idx_skuyear_item ON public.agg_sku_year USING btree (item_no);

CREATE INDEX IF NOT EXISTS idx_skuyear_th ON public.agg_sku_year USING btree (tahun);

CREATE INDEX IF NOT EXISTS idx_ssg_year ON public.settings_salesperson_group USING btree (tahun);

CREATE INDEX IF NOT EXISTS idx_ssp_channel ON public.settings_salesperson USING btree (channel, tahun);

CREATE INDEX IF NOT EXISTS idx_ssp_year ON public.settings_salesperson USING btree (tahun);

CREATE INDEX IF NOT EXISTS idx_star_year ON public.settings_target USING btree (tahun);

CREATE INDEX IF NOT EXISTS idx_stb_slp ON public.settings_target_branch USING btree (slp_name, tahun);

CREATE INDEX IF NOT EXISTS idx_target_c ON public.target_c USING btree (tahun);

CREATE INDEX IF NOT EXISTS idx_transactions_customer_code ON public.transactions USING btree (customer_code);

CREATE INDEX IF NOT EXISTS idx_transactions_kategori ON public.transactions USING btree (kategori);

CREATE INDEX IF NOT EXISTS idx_transactions_posting_date ON public.transactions USING btree (posting_date);

CREATE INDEX IF NOT EXISTS idx_transactions_slp_name ON public.transactions USING btree (slp_name);

CREATE INDEX IF NOT EXISTS idx_transactions_year ON public.transactions USING btree (year);

-- Akun pengguna dashboard (login server-side). Password ter-hash (PBKDF2), tidak pernah disimpan polos.
CREATE TABLE IF NOT EXISTS public.app_users (
    username text PRIMARY KEY,
    password_hash text NOT NULL,
    role text NOT NULL,
    name text,
    spv text,
    self_name text,
    aktif boolean DEFAULT true,
    updated_at timestamp with time zone DEFAULT now()
);

-- ===== Data mentah transaksi di server (Tahap 1: upload otomatis) =====
ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS sub_item text;
CREATE INDEX IF NOT EXISTS idx_transactions_posting_date ON public.transactions (posting_date);

-- Antrean proses upload (riwayat + status). Satu baris = satu file yang di-upload.
CREATE TABLE IF NOT EXISTS public.data_jobs (
    id bigserial PRIMARY KEY,
    kind text NOT NULL DEFAULT 'sales',
    filename text,
    uploaded_by text,
    status text NOT NULL,            -- queued | parsing | held | applying | rebuilding | done | failed | cancelled
    stage text,                      -- keterangan langkah yang sedang berjalan
    range_from date,
    range_to date,
    n_rows integer,
    n_skipped integer,
    report jsonb,
    log text,
    confirmed_by text,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now(),
    finished_at timestamp with time zone
);

-- Tempat sementara isi file sebelum menggantikan data lama (dihapus setelah diterapkan/dibatalkan).
CREATE TABLE IF NOT EXISTS public.transactions_staging (
    job_id bigint NOT NULL,
    document_number bigint,
    posting_date date,
    due_date date,
    customer_code text,
    customer_name text,
    item_no text,
    item_description text,
    kategori text,
    warehouse_code text,
    quantity integer,
    unit text,
    harga_awal numeric,
    disc_per_row numeric,
    harga_jual numeric,
    row_total numeric,
    disc_for_document numeric,
    new_row_total numeric,
    slp_name text,
    branch text,
    status_payment text,
    sub_item text,
    year integer
);
CREATE INDEX IF NOT EXISTS idx_staging_job ON public.transactions_staging (job_id);

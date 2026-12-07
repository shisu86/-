-- 政务公文智能体 · 数据库初始化
-- 依据 docs/12-数据库设计.md、docs/13-知识库设计.md
-- 可重复执行（IF NOT EXISTS / OR REPLACE）

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ① 入库任务
CREATE TABLE IF NOT EXISTS ingest_task (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id      TEXT        NOT NULL UNIQUE,
    file_md5        CHAR(32)    NOT NULL,
    original_name   TEXT        NOT NULL,
    file_path       TEXT        NOT NULL,
    file_size       BIGINT      NOT NULL,
    mime_type       TEXT,
    dept_id         TEXT        NOT NULL,
    security_level  SMALLINT    NOT NULL CHECK (security_level BETWEEN 1 AND 4),
    uploader_id     TEXT        NOT NULL,
    status          TEXT        NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','parsing','embedding','indexing','success','failed','dead')),
    parser_engine   TEXT,
    retry_count     SMALLINT    NOT NULL DEFAULT 0,
    error_msg       TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_task_status ON ingest_task (status);
CREATE INDEX IF NOT EXISTS idx_task_md5 ON ingest_task (file_md5);
CREATE OR REPLACE TRIGGER trg_task_updated BEFORE UPDATE ON ingest_task
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ② 文档元数据
CREATE TABLE IF NOT EXISTS document (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id         UUID REFERENCES ingest_task(id) ON DELETE SET NULL,
    md5             CHAR(32)    NOT NULL,
    title           TEXT        NOT NULL,
    dept_id         TEXT        NOT NULL,
    security_level  SMALLINT    NOT NULL CHECK (security_level BETWEEN 1 AND 4),
    doc_type        TEXT,
    source_path     TEXT,
    page_count      INT,
    chunk_count     INT         NOT NULL DEFAULT 0,
    index_status    TEXT        NOT NULL DEFAULT 'pending'
                    CHECK (index_status IN ('pending','chunking','embedding','indexing','indexed','failed','dead','offline')),
    version         INT         NOT NULL DEFAULT 1,
    created_by      TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (md5, dept_id)
);
CREATE INDEX IF NOT EXISTS idx_doc_scope ON document (dept_id, security_level);
CREATE INDEX IF NOT EXISTS idx_doc_index_status ON document (index_status);
CREATE INDEX IF NOT EXISTS idx_doc_title_trgm ON document USING gin (title gin_trgm_ops);
CREATE OR REPLACE TRIGGER trg_doc_updated BEFORE UPDATE ON document
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ③ 切片原文
CREATE TABLE IF NOT EXISTS doc_chunk (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID        NOT NULL REFERENCES document(id) ON DELETE CASCADE,
    seq          INT         NOT NULL,
    content      TEXT        NOT NULL,
    token_count  INT         NOT NULL DEFAULT 0,
    page_no      INT,
    milvus_id    BIGINT,
    es_doc_id    TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_chunk_doc ON doc_chunk (document_id);
CREATE INDEX IF NOT EXISTS idx_chunk_content ON doc_chunk USING gin (content gin_trgm_ops);

-- ④ 审计日志（按月 RANGE 分区，主键含分区键）
CREATE TABLE IF NOT EXISTS audit_log (
    id                BIGSERIAL,
    request_id        TEXT,
    trace_id          TEXT,
    user_id           TEXT        NOT NULL,
    role              TEXT,
    dept_id           TEXT,
    action            TEXT        NOT NULL,
    resource_type     TEXT,
    resource_id       TEXT,
    prompt            TEXT,
    retrieved_doc_ids UUID[],
    edited_diff       JSONB,
    latency_ms        INT,
    degraded          BOOLEAN     NOT NULL DEFAULT false,
    result_status     TEXT        NOT NULL DEFAULT 'ok',
    ip                INET,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

CREATE TABLE IF NOT EXISTS audit_log_2026_12 PARTITION OF audit_log
  FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
CREATE TABLE IF NOT EXISTS audit_log_2027_01 PARTITION OF audit_log
  FOR VALUES FROM ('2027-01-01') TO ('2027-02-01');

CREATE INDEX IF NOT EXISTS idx_audit_user_time ON audit_log (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_action_time ON audit_log (action, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_request ON audit_log (request_id);

-- ⑤ 会话
CREATE TABLE IF NOT EXISTS conversation (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      TEXT        NOT NULL,
    dept_id      TEXT        NOT NULL,
    biz_type     TEXT        NOT NULL CHECK (biz_type IN ('qa','draft')),
    thread_id    TEXT        UNIQUE,
    title        TEXT,
    status       TEXT        NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active','archived')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_conv_user ON conversation (user_id, created_at DESC);
CREATE OR REPLACE TRIGGER trg_conv_updated BEFORE UPDATE ON conversation
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ⑥ 草稿
CREATE TABLE IF NOT EXISTS draft (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id   UUID REFERENCES conversation(id) ON DELETE CASCADE,
    thread_id         TEXT        NOT NULL,
    request_id        TEXT        NOT NULL,
    title             TEXT,
    original_content  TEXT,
    content           TEXT        NOT NULL DEFAULT '',
    diff              JSONB,
    status            TEXT        NOT NULL DEFAULT 'drafting'
                      CHECK (status IN ('drafting','awaiting_confirm','confirmed','saved','aborted')),
    confirmed_by      TEXT,
    confirmed_at      TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_draft_thread ON draft (thread_id);
CREATE INDEX IF NOT EXISTS idx_draft_status ON draft (status);
CREATE OR REPLACE TRIGGER trg_draft_updated BEFORE UPDATE ON draft
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ⑦ 幂等
CREATE TABLE IF NOT EXISTS idempotency (
    request_id   TEXT        PRIMARY KEY,
    user_id      TEXT        NOT NULL,
    action       TEXT        NOT NULL,
    status       TEXT        NOT NULL DEFAULT 'processing'
                 CHECK (status IN ('processing','done','failed')),
    response_ref TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_idem_expires ON idempotency (expires_at);

-- ⑧ 索引 outbox
CREATE TABLE IF NOT EXISTS index_outbox (
    id            BIGSERIAL   PRIMARY KEY,
    chunk_id      UUID        NOT NULL,
    document_id   UUID        NOT NULL,
    target        TEXT        NOT NULL CHECK (target IN ('milvus','es')),
    payload       JSONB,
    status        TEXT        NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','retrying','done','dead')),
    retry_count   SMALLINT    NOT NULL DEFAULT 0,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error    TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (chunk_id, target)
);
CREATE INDEX IF NOT EXISTS idx_outbox_due ON index_outbox (status, next_retry_at);
CREATE OR REPLACE TRIGGER trg_outbox_updated BEFORE UPDATE ON index_outbox
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ⑨ 系统配置
CREATE TABLE IF NOT EXISTS app_config (
    key         TEXT PRIMARY KEY,
    value       JSONB       NOT NULL,
    updated_by  TEXT        NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE OR REPLACE TRIGGER trg_config_updated BEFORE UPDATE ON app_config
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Greenfield SaaS baseline only. Run with a trusted migration owner;
-- the serving role must never be owner, superuser or BYPASSRLS.
BEGIN;

CREATE ROLE bp_saas_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE SCHEMA bp_saas;
REVOKE ALL ON SCHEMA bp_saas FROM PUBLIC;
GRANT USAGE ON SCHEMA bp_saas TO bp_saas_runtime;

CREATE TABLE bp_saas.organization (
    tenant_id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE bp_saas.work_items (
    tenant_id uuid NOT NULL REFERENCES bp_saas.organization(tenant_id),
    id uuid NOT NULL,
    idem_key text NOT NULL CHECK (length(idem_key) BETWEEN 1 AND 128),
    work_kind text NOT NULL CHECK (work_kind IN ('research','experiment','import')),
    status text NOT NULL CHECK (status IN ('queued','running','completed','failed','cancelled')),
    input jsonb NOT NULL CHECK (jsonb_typeof(input) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,id),
    UNIQUE (tenant_id,idem_key)
);

CREATE TABLE bp_saas.outbox (
    tenant_id uuid NOT NULL,
    id uuid NOT NULL,
    work_id uuid NOT NULL,
    event_kind text NOT NULL CHECK (length(event_kind) BETWEEN 1 AND 64),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    PRIMARY KEY(tenant_id,id),
    FOREIGN KEY(tenant_id,work_id) REFERENCES bp_saas.work_items(tenant_id,id)
);
CREATE INDEX outbox_ready ON bp_saas.outbox(tenant_id,created_at,id) WHERE published_at IS NULL;

CREATE TABLE bp_saas.dataset_manifests (
    tenant_id uuid NOT NULL REFERENCES bp_saas.organization(tenant_id),
    id uuid NOT NULL,
    dataset_scope text NOT NULL CHECK (length(dataset_scope) BETWEEN 1 AND 256),
    object_version text NOT NULL CHECK (length(object_version) BETWEEN 1 AND 1024),
    sha256 text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    source_available_at timestamptz,
    captured_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id,id),
    UNIQUE(tenant_id,dataset_scope,sha256)
);

-- An authenticated app sets bp.tenant_id from verified membership with SET LOCAL
-- inside the same transaction. Values supplied by clients are not identities.
-- Missing context evaluates to NULL and denies. Invalid UUID fails closed.
DO $policies$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY['work_items','outbox','dataset_manifests'] LOOP
        EXECUTE format('ALTER TABLE bp_saas.%I ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE bp_saas.%I FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format(
           'CREATE POLICY tenant_scope ON bp_saas.%I TO bp_saas_runtime USING
            (tenant_id = NULLIF(current_setting(''bp.tenant_id'',true),'''')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting(''bp.tenant_id'',true),'''')::uuid)', relation);
    END LOOP;
END
$policies$;
GRANT SELECT,INSERT,UPDATE ON bp_saas.work_items TO bp_saas_runtime;
GRANT SELECT,INSERT ON bp_saas.outbox TO bp_saas_runtime;
GRANT UPDATE(published_at) ON bp_saas.outbox TO bp_saas_runtime;
GRANT SELECT,INSERT ON bp_saas.dataset_manifests TO bp_saas_runtime;
COMMIT;

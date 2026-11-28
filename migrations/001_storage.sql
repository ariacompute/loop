-- loop structured storage tables with row-level security.
-- Every table carries `subject`; RLS compares it to current_setting('app.subject').
-- loop sets that value per transaction with a parameterised set_config(..., true).

CREATE TABLE IF NOT EXISTS loop_knowledge (
    subject TEXT NOT NULL,
    id TEXT NOT NULL,
    PRIMARY KEY (subject, id),
    type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    stale_after INTEGER,
    version INTEGER NOT NULL DEFAULT 1,
    citation_count INTEGER NOT NULL DEFAULT 0
);
-- Older databases used PRIMARY KEY (id); converge to the RLS-safe composite key.
DO $$
DECLARE
    pk_name TEXT;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'loop_knowledge'::regclass
          AND contype = 'p'
          AND pg_get_constraintdef(oid) = 'PRIMARY KEY (subject, id)'
    ) THEN
        -- Older databases may have renamed the single-column primary key.
        SELECT conname INTO pk_name
        FROM pg_constraint
        WHERE conrelid = 'loop_knowledge'::regclass
          AND contype = 'p';
        IF pk_name IS NOT NULL THEN
            EXECUTE format('ALTER TABLE loop_knowledge DROP CONSTRAINT %I', pk_name);
        END IF;
        ALTER TABLE loop_knowledge ADD PRIMARY KEY (subject, id);
    END IF;
END $$;
ALTER TABLE loop_knowledge ENABLE ROW LEVEL SECURITY;
ALTER TABLE loop_knowledge FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS loop_knowledge_rls ON loop_knowledge;
CREATE POLICY loop_knowledge_rls ON loop_knowledge
    USING (subject = current_setting('app.subject', true))
    WITH CHECK (subject = current_setting('app.subject', true));

CREATE TABLE IF NOT EXISTS loop_graph_edges (
    subject TEXT NOT NULL,
    source TEXT NOT NULL,
    relation TEXT NOT NULL,
    target TEXT NOT NULL,
    PRIMARY KEY (subject, source, relation, target)
);
DO $$
DECLARE
    pk_name TEXT;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'loop_graph_edges'::regclass
          AND contype = 'p'
          AND pg_get_constraintdef(oid) = 'PRIMARY KEY (subject, source, relation, target)'
    ) THEN
        SELECT conname INTO pk_name
        FROM pg_constraint
        WHERE conrelid = 'loop_graph_edges'::regclass
          AND contype = 'p';
        IF pk_name IS NOT NULL THEN
            EXECUTE format('ALTER TABLE loop_graph_edges DROP CONSTRAINT %I', pk_name);
        END IF;
        ALTER TABLE loop_graph_edges ADD PRIMARY KEY (subject, source, relation, target);
    END IF;
END $$;
ALTER TABLE loop_graph_edges ENABLE ROW LEVEL SECURITY;
ALTER TABLE loop_graph_edges FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS loop_graph_edges_rls ON loop_graph_edges;
CREATE POLICY loop_graph_edges_rls ON loop_graph_edges
    USING (subject = current_setting('app.subject', true))
    WITH CHECK (subject = current_setting('app.subject', true));

CREATE TABLE IF NOT EXISTS loop_events (
    seq BIGSERIAL PRIMARY KEY,
    subject TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb
);
ALTER TABLE loop_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE loop_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS loop_events_rls ON loop_events;
CREATE POLICY loop_events_rls ON loop_events
    USING (subject = current_setting('app.subject', true))
    WITH CHECK (subject = current_setting('app.subject', true));

CREATE TABLE IF NOT EXISTS loop_notifications (
    seq BIGSERIAL PRIMARY KEY,
    subject TEXT NOT NULL,
    channel TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT ''
);
ALTER TABLE loop_notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE loop_notifications FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS loop_notifications_rls ON loop_notifications;
CREATE POLICY loop_notifications_rls ON loop_notifications
    USING (subject = current_setting('app.subject', true))
    WITH CHECK (subject = current_setting('app.subject', true));

-- Idempotent indexes for the hot query paths. Safe to re-run.
CREATE INDEX IF NOT EXISTS idx_loop_knowledge_type ON loop_knowledge (type);
CREATE INDEX IF NOT EXISTS idx_loop_knowledge_stale ON loop_knowledge (stale_after, citation_count);
CREATE INDEX IF NOT EXISTS idx_loop_graph_source ON loop_graph_edges (source, relation);
CREATE INDEX IF NOT EXISTS idx_loop_graph_target ON loop_graph_edges (target);
CREATE INDEX IF NOT EXISTS idx_loop_events_subject_seq ON loop_events (subject, seq DESC);

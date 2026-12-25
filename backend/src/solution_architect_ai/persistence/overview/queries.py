from typing import Final

# One statement gives all sections the same PostgreSQL snapshot. Project JSON on
# the server: no extraction trees, model nodes, coverage blobs or answer history
# cross the database boundary. History/views are bounded; explicit old runs work.
OVERVIEW_QUERY: Final[str] = """
WITH scope AS (
    SELECT t.*, p.title AS project_title FROM tasks t
    JOIN projects p ON p.id = t.project_id
    WHERE t.id = :task_id AND p.workspace_id = :workspace_id
      AND t.repository_id = :repository_id
), selected_run AS (
    SELECT e.*, CASE WHEN pg_input_is_valid(e.command_json, 'jsonb')
      THEN coalesce(e.command_json::jsonb ->> 'analysis_scope', '') END AS analysis_scope,
      coalesce(c.cycle, 0) AS cycle,
      coalesce(c.resume_version, 0) AS resume_version,
      coalesce(c.resume_pending, false) AS resume_pending,
      CASE WHEN pg_input_is_valid(e.snapshot_json, 'jsonb')
        THEN e.snapshot_json::jsonb END AS snapshot
    FROM requirements_extractions e
    LEFT JOIN clarification_runs c ON c.run_id = e.id
    WHERE e.task_id = :task_id
      AND (CAST(:run_id AS uuid) IS NULL OR e.id = CAST(:run_id AS uuid))
    ORDER BY e.created_at DESC, e.id DESC LIMIT 1
), history AS (
    SELECT e.id, e.status, e.created_at, coalesce(c.cycle, 0) AS cycle,
      CASE WHEN pg_input_is_valid(e.snapshot_json, 'jsonb')
        THEN e.snapshot_json::jsonb ->> 'model' END AS model
    FROM requirements_extractions e
    LEFT JOIN clarification_runs c ON c.run_id = e.id
    WHERE e.task_id = :task_id ORDER BY e.created_at DESC, e.id DESC LIMIT 31
), questions AS (
    SELECT q.id, q.created_at, l.revision, q.gap_key, r.status,
      CASE WHEN pg_input_is_valid(r.snapshot_json, 'jsonb')
        THEN r.snapshot_json::jsonb END AS snapshot,
      CASE WHEN pg_input_is_valid(l.requirement_ids_json, 'jsonb')
        THEN l.requirement_ids_json::jsonb END AS requirement_ids
    FROM clarification_question_links l
    JOIN clarification_questions q ON q.id = l.question_id AND q.task_id = :task_id
    LEFT JOIN clarification_question_revisions r
      ON r.question_id = l.question_id AND r.revision = l.revision
    WHERE l.run_id = (SELECT id FROM selected_run)
), open_questions AS (
    SELECT * FROM questions WHERE status = 'open'
    ORDER BY created_at DESC NULLS LAST, revision DESC, gap_key DESC, id DESC LIMIT 2
), actionable_question AS (
    SELECT * FROM questions WHERE status = 'open' OR
      (status = 'assumed' AND snapshot ->> 'mandatory_conflict' IS NOT NULL AND
       coalesce(snapshot -> 'mandatory_conflict_resolved', 'false'::jsonb) = 'false'::jsonb)
    ORDER BY (snapshot -> 'blocking' = 'true'::jsonb) DESC,
      created_at DESC NULLS LAST, revision DESC, gap_key DESC, id DESC LIMIT 1
), projected_questions AS (
    SELECT q.id, jsonb_build_object(
      'id', q.id, 'revision', q.revision,
      'text', q.snapshot ->> 'text', 'basis', q.snapshot ->> 'basis',
      'dependent_decision', q.snapshot ->> 'dependent_decision',
      'blocking', q.snapshot -> 'blocking', 'requirement_ids', q.requirement_ids,
      'requirements', coalesce((SELECT jsonb_agg(jsonb_build_object(
        'id', req.item ->> 'id',
        'text', left(req.item ->> 'normalized_text', 500)) ORDER BY req.position)
        FROM selected_run e, jsonb_array_elements(CASE
          WHEN jsonb_typeof(e.snapshot -> 'requirements') = 'array'
          THEN e.snapshot -> 'requirements' ELSE '[]'::jsonb END)
          WITH ORDINALITY req(item, position)
        WHERE q.requirement_ids ? (req.item ->> 'id')), '[]'::jsonb)
    ) AS item FROM questions q
    WHERE q.id IN (SELECT id FROM open_questions UNION SELECT id FROM actionable_question)
), current_revision AS (
    SELECT r.*, CASE WHEN pg_input_is_valid(r.canonical_json, 'jsonb')
      THEN r.canonical_json::jsonb END AS model
    FROM architecture_drafts d
    JOIN architecture_draft_revisions r ON r.task_id = d.task_id AND r.version = d.version
    WHERE d.task_id = :task_id
)
SELECT jsonb_build_object(
  'project', jsonb_build_object('id', s.project_id, 'title', s.project_title),
  'task', jsonb_build_object('id', s.id, 'title', s.title),
  'documents_count', (SELECT count(*) FROM documents d
    WHERE d.task_id = :task_id AND d.archived_at IS NULL AND EXISTS (
      SELECT 1 FROM document_versions v
      WHERE v.file_id = d.file_id AND v.task_id = d.task_id AND v.archived_at IS NULL
    )),
  'analyses', coalesce((SELECT jsonb_agg(jsonb_build_object(
    'id', h.id, 'status', h.status, 'created_at', h.created_at,
    'cycle', h.cycle, 'model', h.model) ORDER BY h.created_at DESC, h.id DESC)
    FROM history h), '[]'::jsonb),
  'selected_analysis', (SELECT jsonb_build_object(
    'id', e.id, 'status', e.status, 'created_at', e.created_at,
    'cycle', e.cycle, 'resume_version', e.resume_version,
    'model', e.snapshot ->> 'model',
    'analysis_scope', e.analysis_scope,
    'coverage_complete', CASE WHEN jsonb_typeof(e.snapshot -> 'coverage') = 'object'
      THEN coalesce(e.snapshot -> 'coverage' -> 'complete', 'false'::jsonb) END,
    'requirements_count', CASE WHEN jsonb_typeof(e.snapshot -> 'requirements') = 'array'
      THEN jsonb_array_length(e.snapshot -> 'requirements') END,
    'questions_count', (SELECT count(*) FROM questions),
    'open_risks_count', (SELECT count(*) FROM clarification_risks risk
      JOIN clarification_decisions decision ON decision.id = risk.decision_id
      JOIN questions q ON q.id = decision.question_id AND decision.question_revision <= q.revision
      WHERE CASE WHEN pg_input_is_valid(risk.snapshot_json, 'jsonb')
        THEN risk.snapshot_json::jsonb ->> 'status' END = 'open'),
    'open_questions_count', (SELECT count(*) FROM questions WHERE status = 'open'),
    'blocking_questions_count', (SELECT count(*) FROM questions WHERE
      (status = 'open' AND snapshot -> 'blocking' = 'true'::jsonb) OR
      (snapshot ->> 'mandatory_conflict' IS NOT NULL AND
       coalesce(snapshot -> 'mandatory_conflict_resolved', 'false'::jsonb) = 'false'::jsonb)),
    'invalid_questions_count', (SELECT count(*) FROM questions WHERE snapshot IS NULL
      OR status IS NULL OR coalesce(snapshot ->> 'status', 'open') IS DISTINCT FROM status),
    'resume_pending', e.resume_pending
  ) FROM selected_run e),
  'architecture', (SELECT jsonb_build_object(
    'draft_version', r.version, 'last_valid_version', r.last_valid_version,
    'valid', r.canonical_json IS NOT NULL,
    'artifacts_available', EXISTS (SELECT 1 FROM architecture_analysis_bindings b
      WHERE b.task_id = :task_id AND b.run_id::text = r.model -> 'analysis' ->> 'run_id'
        AND b.cycle::text = r.model -> 'analysis' ->> 'cycle'),
    'analysis_id', r.model -> 'analysis' ->> 'run_id',
    'cycle', r.model -> 'analysis' -> 'cycle',
    'resume_version', r.model -> 'analysis' -> 'resume_version',
    'views_count', CASE WHEN r.canonical_json IS NULL THEN 0
      WHEN jsonb_typeof(r.model -> 'views') = 'array'
      THEN jsonb_array_length(r.model -> 'views') END,
    'views', coalesce((SELECT jsonb_agg(jsonb_build_object(
      'id', v.item ->> 'id', 'name', v.item ->> 'name', 'kind', v.item ->> 'viewpoint')
      ORDER BY v.position) FROM jsonb_array_elements(CASE
        WHEN jsonb_typeof(r.model -> 'views') = 'array' THEN r.model -> 'views'
        ELSE '[]'::jsonb END) WITH ORDINALITY v(item, position)
      WHERE v.position <= 20), '[]'::jsonb)
  ) FROM current_revision r),
  'questions', coalesce((SELECT jsonb_agg(p.item
    ORDER BY q.created_at DESC NULLS LAST, q.revision DESC, q.gap_key DESC, q.id DESC)
    FROM open_questions q JOIN projected_questions p ON p.id = q.id), '[]'::jsonb),
  'next_question', (SELECT p.item FROM actionable_question q
    JOIN projected_questions p ON p.id = q.id)
) FROM scope s
"""

import { createHash } from 'crypto';
import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';
import { buildLibraryIntegrityReport } from '@waterfall/db';
import { FieldCompiler } from '@waterfall/field-compiler';

const EDITABLE_COLUMNS = [
  'field_name', 'section', 'field_mode', 'waterfall_level', 'depends_on', 'outputs_to',
  'si_objective', 'si_must_do', 'si_must_not_do', 'si_decision_rules', 'si_quality_requirements',
  'si_failure_conditions', 'dp_template', 'dp_required_vars', 'dp_optional_vars',
  'dp_empty_value_behavior', 'provider_id', 'model_id', 'modality', 'temperature', 'max_tokens',
  'top_p', 'retry_limit', 'execution_policy', 'timeout_seconds', 'validation_rule_ids',
  'hard_fail_rule_ids', 'output_type', 'json_schema', 'media_profile_id', 'is_active', 'notes'
];

type FieldRow = Record<string, any>;

function artifactHash(input: unknown) {
  return createHash('sha256').update(JSON.stringify(input)).digest('hex');
}

function parseTemplateFieldIds(input: unknown): string[] {
  if (!input) return [];
  if (Array.isArray(input)) return input.map(String);
  if (typeof input === 'string') {
    try {
      const parsed = JSON.parse(input);
      return Array.isArray(parsed) ? parsed.map(String) : [];
    } catch {
      return input.split(/[;,]/).map((value) => value.trim()).filter(Boolean);
    }
  }
  return [];
}

function getExecutionGroup(row: Record<string, any>) {
  const raw = row?.si_decision_rules?.execution_group;
  if (!raw || typeof raw !== 'object') return null;
  return raw as {
    group_id: string;
    leader_field_id: string;
    member_field_ids: string[];
    output_key: string;
    shared_objective?: string;
    shared_must_do?: string[];
    shared_must_not_do?: string[];
    shared_prompt_template?: string;
  };
}

function normalizeStringArray(input: unknown) {
  if (!input) return [];
  if (Array.isArray(input)) return input.map(String).map((value) => value.trim()).filter(Boolean);
  return String(input)
    .split(/\r?\n|,/)
    .map((value) => value.trim())
    .filter(Boolean);
}

function normalizeNumber(input: unknown) {
  if (input === null || input === undefined || input === '') return null;
  const parsed = Number(input);
  return Number.isFinite(parsed) ? parsed : null;
}

function normalizeBoolean(input: unknown) {
  if (typeof input === 'boolean') return input;
  if (input === 'true' || input === '1' || input === 1) return true;
  if (input === 'false' || input === '0' || input === 0) return false;
  return Boolean(input);
}

function normalizeJson(input: unknown) {
  if (input === null || input === undefined || input === '') return null;
  if (typeof input === 'object') return input;
  if (typeof input !== 'string') return input;
  try {
    return JSON.parse(input);
  } catch {
    return input;
  }
}

function normalizeFieldOverrides(body: Record<string, any>) {
  const overrides = Object.fromEntries(Object.entries(body).filter(([key]) => EDITABLE_COLUMNS.includes(key)));
  if (overrides.depends_on !== undefined) overrides.depends_on = normalizeStringArray(overrides.depends_on);
  if (overrides.outputs_to !== undefined) overrides.outputs_to = normalizeStringArray(overrides.outputs_to);
  if (overrides.si_must_do !== undefined) overrides.si_must_do = normalizeStringArray(overrides.si_must_do);
  if (overrides.si_must_not_do !== undefined) overrides.si_must_not_do = normalizeStringArray(overrides.si_must_not_do);
  if (overrides.si_quality_requirements !== undefined) overrides.si_quality_requirements = normalizeStringArray(overrides.si_quality_requirements);
  if (overrides.si_failure_conditions !== undefined) overrides.si_failure_conditions = normalizeStringArray(overrides.si_failure_conditions);
  if (overrides.dp_required_vars !== undefined) overrides.dp_required_vars = normalizeStringArray(overrides.dp_required_vars);
  if (overrides.dp_optional_vars !== undefined) overrides.dp_optional_vars = normalizeStringArray(overrides.dp_optional_vars);
  if (overrides.validation_rule_ids !== undefined) overrides.validation_rule_ids = normalizeStringArray(overrides.validation_rule_ids);
  if (overrides.hard_fail_rule_ids !== undefined) overrides.hard_fail_rule_ids = normalizeStringArray(overrides.hard_fail_rule_ids);
  if (overrides.waterfall_level !== undefined) overrides.waterfall_level = normalizeNumber(overrides.waterfall_level);
  if (overrides.temperature !== undefined) overrides.temperature = normalizeNumber(overrides.temperature);
  if (overrides.max_tokens !== undefined) overrides.max_tokens = normalizeNumber(overrides.max_tokens);
  if (overrides.top_p !== undefined) overrides.top_p = normalizeNumber(overrides.top_p);
  if (overrides.retry_limit !== undefined) overrides.retry_limit = normalizeNumber(overrides.retry_limit);
  if (overrides.timeout_seconds !== undefined) overrides.timeout_seconds = normalizeNumber(overrides.timeout_seconds);
  if (overrides.is_active !== undefined) overrides.is_active = normalizeBoolean(overrides.is_active);
  if (overrides.si_decision_rules !== undefined) overrides.si_decision_rules = normalizeJson(overrides.si_decision_rules) ?? {};
  if (overrides.json_schema !== undefined) overrides.json_schema = normalizeJson(overrides.json_schema);
  return overrides;
}

async function loadActiveFields() {
  const { rows } = await pool.query(
    `SELECT * FROM (
       SELECT DISTINCT ON (field_id) *
       FROM field_library
       WHERE is_active = true AND valid_to IS NULL
       ORDER BY field_id, valid_from DESC
     ) current_fields
     ORDER BY waterfall_level, field_id`
  );
  return rows;
}

function buildExecutionGroupRecords(rows: Record<string, any>[]) {
  const compiled = FieldCompiler.compileFields(rows);
  const byId = new Map(compiled.map((field) => [field.field_id, field]));
  return FieldCompiler.getExecutionGroups(compiled).map((group) => {
    const leader = byId.get(group.leader_field_id);
    const leaderConfig = getExecutionGroup(leader as any);
    return {
      ...group,
      leader_field_name: leader?.field_name ?? group.leader_field_id,
      leader_model_id: leader?.model_id ?? null,
      leader_temperature: leader?.temperature ?? null,
      leader_max_tokens: leader?.max_tokens ?? null,
      shared_objective: leaderConfig?.shared_objective ?? null,
      shared_must_do: leaderConfig?.shared_must_do ?? [],
      shared_must_not_do: leaderConfig?.shared_must_not_do ?? [],
      shared_prompt_template: leaderConfig?.shared_prompt_template ?? null
    };
  });
}

async function loadActiveField(fieldId: string): Promise<FieldRow | null> {
  const { rows } = await pool.query(
    `SELECT * FROM field_library WHERE field_id = $1 AND is_active = true AND valid_to IS NULL ORDER BY valid_from DESC LIMIT 1`,
    [fieldId]
  );
  return rows[0] ?? null;
}

async function createVersionedField(fieldId: string, overrides: Record<string, any>) {
  const current = await loadActiveField(fieldId);
  if (!current) {
    throw new Error(`Active field not found: ${fieldId}`);
  }

  await pool.query(`UPDATE field_library SET valid_to = now(), updated_at = now() WHERE id = $1`, [current.id]);

  const next = { ...current, ...overrides };
  const values = [
    next.field_id,
    next.field_name,
    next.section,
    next.field_mode,
    next.waterfall_level,
    next.depends_on ?? [],
    next.outputs_to ?? [],
    next.si_objective,
    next.si_must_do ?? [],
    next.si_must_not_do ?? [],
    next.si_decision_rules ?? {},
    next.si_quality_requirements ?? [],
    next.si_failure_conditions ?? [],
    next.dp_template,
    next.dp_required_vars ?? [],
    next.dp_optional_vars ?? [],
    next.dp_empty_value_behavior ?? 'fail',
    next.provider_id ?? null,
    next.model_id ?? null,
    next.modality ?? 'text',
    next.temperature ?? 0.7,
    next.max_tokens ?? 2000,
    next.top_p ?? 1.0,
    next.retry_limit ?? 3,
    next.execution_policy ?? 'run_once',
    next.timeout_seconds ?? 60,
    next.validation_rule_ids ?? [],
    next.hard_fail_rule_ids ?? [],
    next.output_type ?? 'string',
    next.json_schema ?? null,
    next.media_profile_id ?? null,
    next.is_active ?? true,
    next.created_by ?? current.created_by ?? 'api',
    next.notes ?? current.notes ?? null
  ];

  await pool.query(
    `INSERT INTO field_library (
      field_id, field_name, section, field_mode, waterfall_level, depends_on, outputs_to,
      si_objective, si_must_do, si_must_not_do, si_decision_rules, si_quality_requirements,
      si_failure_conditions, dp_template, dp_required_vars, dp_optional_vars, dp_empty_value_behavior,
      provider_id, model_id, modality, temperature, max_tokens, top_p, retry_limit,
      execution_policy, timeout_seconds, validation_rule_ids, hard_fail_rule_ids, output_type,
      json_schema, media_profile_id, is_active, created_by, notes
    ) VALUES (
      $1,$2,$3,$4,$5,$6,$7,
      $8,$9,$10,$11,$12,
      $13,$14,$15,$16,$17,
      $18,$19,$20,$21,$22,$23,$24,
      $25,$26,$27,$28,$29,
      $30,$31,$32,$33,$34
    )`,
    values
  );

  return loadActiveField(fieldId);
}

export async function fieldRoutes(app: FastifyInstance) {
  async function updateExecutionGroup(groupId: string, body: Record<string, any>) {
    const rows = await loadActiveFields();
    const compiled = FieldCompiler.compileFields(rows);
    const byId = new Map(compiled.map((field) => [field.field_id, field]));
    const group = FieldCompiler.getExecutionGroups(compiled).find((entry) => entry.group_id === groupId);
    if (!group) {
      throw new Error(`Execution group not found: ${groupId}`);
    }

    const shared_must_do = body.shared_must_do === undefined ? undefined : normalizeStringArray(body.shared_must_do);
    const shared_must_not_do = body.shared_must_not_do === undefined ? undefined : normalizeStringArray(body.shared_must_not_do);

    for (const fieldId of group.member_field_ids) {
      const field = byId.get(fieldId);
      const currentGroup = field ? getExecutionGroup(field as any) : null;
      if (!field || !currentGroup) continue;
      const nextGroup = {
        ...currentGroup,
        shared_objective: body.shared_objective ?? currentGroup.shared_objective ?? '',
        shared_must_do: shared_must_do ?? currentGroup.shared_must_do ?? [],
        shared_must_not_do: shared_must_not_do ?? currentGroup.shared_must_not_do ?? [],
        shared_prompt_template: body.shared_prompt_template ?? currentGroup.shared_prompt_template ?? ''
      };
      await createVersionedField(fieldId, {
        si_decision_rules: {
          ...(field.si_decision_rules ?? {}),
          execution_group: nextGroup
        },
        execution_policy: body.execution_policy ?? field.execution_policy,
        model_id: body.leader_model_id && fieldId === group.leader_field_id ? body.leader_model_id : field.model_id,
        temperature: body.leader_temperature != null && fieldId === group.leader_field_id ? Number(body.leader_temperature) : field.temperature,
        max_tokens: body.leader_max_tokens != null && fieldId === group.leader_field_id ? Number(body.leader_max_tokens) : field.max_tokens
      });
    }

    const updatedRows = await loadActiveFields();
    return buildExecutionGroupRecords(updatedRows).find((entry) => entry.group_id === groupId) ?? null;
  }

  app.get('/', async () => {
    return loadActiveFields();
  });

  app.get('/execution-groups', async () => {
    return buildExecutionGroupRecords(await loadActiveFields());
  });

  app.get('/execution-groups/:groupId/history', async (req, reply) => {
    const { groupId } = req.params as { groupId: string };
    const rows = await loadActiveFields();
    const compiled = FieldCompiler.compileFields(rows);
    const group = FieldCompiler.getExecutionGroups(compiled).find((entry) => entry.group_id === groupId);
    if (!group) {
      reply.code(404);
      return { ok: false, message: `Execution group not found: ${groupId}` };
    }

    const leaderHistory = await pool.query(
      `SELECT * FROM field_library WHERE field_id = $1 ORDER BY valid_from DESC`,
      [group.leader_field_id]
    );
    const memberSummaries = await Promise.all(
      group.member_field_ids.map(async (fieldId) => {
        const history = await pool.query(`SELECT id, field_id, valid_from, valid_to, version_hash, updated_at FROM field_library WHERE field_id = $1 ORDER BY valid_from DESC`, [fieldId]);
        return {
          field_id: fieldId,
          revision_count: history.rows.length,
          versions: history.rows
        };
      })
    );

    return {
      group_id: group.group_id,
      leader_field_id: group.leader_field_id,
      member_field_ids: group.member_field_ids,
      history: leaderHistory.rows.map((row) => ({
        id: row.id,
        valid_from: row.valid_from,
        valid_to: row.valid_to,
        updated_at: row.updated_at,
        version_hash: row.version_hash,
        execution_policy: row.execution_policy,
        model_id: row.model_id,
        temperature: row.temperature,
        max_tokens: row.max_tokens,
        shared_objective: row.si_decision_rules?.execution_group?.shared_objective ?? null,
        shared_must_do: row.si_decision_rules?.execution_group?.shared_must_do ?? [],
        shared_must_not_do: row.si_decision_rules?.execution_group?.shared_must_not_do ?? [],
        shared_prompt_template: row.si_decision_rules?.execution_group?.shared_prompt_template ?? null
      })),
      member_summaries: memberSummaries
    };
  });

  app.put('/execution-groups/:groupId', async (req, reply) => {
    const { groupId } = req.params as { groupId: string };
    const body = (req.body as Record<string, any> | undefined) ?? {};
    try {
      const execution_group = await updateExecutionGroup(groupId, body);
      return { ok: true, execution_group };
    } catch (error: any) {
      reply.code(404);
      return { ok: false, message: error.message };
    }
  });

  app.post('/execution-groups/:groupId/restore', async (req, reply) => {
    const { groupId } = req.params as { groupId: string };
    const body = (req.body as Record<string, any> | undefined) ?? {};
    const historyId = String(body.history_id || '');
    if (!historyId) {
      reply.code(400);
      return { ok: false, message: 'history_id is required' };
    }

    const rows = await loadActiveFields();
    const compiled = FieldCompiler.compileFields(rows);
    const group = FieldCompiler.getExecutionGroups(compiled).find((entry) => entry.group_id === groupId);
    if (!group) {
      reply.code(404);
      return { ok: false, message: `Execution group not found: ${groupId}` };
    }

    const historyRows = await pool.query(`SELECT * FROM field_library WHERE id = $1 LIMIT 1`, [historyId]);
    const historyRow = historyRows.rows[0] ?? null;
    if (!historyRow || historyRow.field_id !== group.leader_field_id) {
      reply.code(404);
      return { ok: false, message: `Execution group history row not found: ${historyId}` };
    }

    const execution_group = await updateExecutionGroup(groupId, {
      shared_objective: historyRow.si_decision_rules?.execution_group?.shared_objective ?? null,
      shared_must_do: historyRow.si_decision_rules?.execution_group?.shared_must_do ?? [],
      shared_must_not_do: historyRow.si_decision_rules?.execution_group?.shared_must_not_do ?? [],
      shared_prompt_template: historyRow.si_decision_rules?.execution_group?.shared_prompt_template ?? null,
      leader_model_id: historyRow.model_id ?? null,
      leader_temperature: historyRow.temperature ?? null,
      leader_max_tokens: historyRow.max_tokens ?? null,
      execution_policy: historyRow.execution_policy ?? 'grouped_structured_output'
    });

    return { ok: true, execution_group, restored_from_history_id: historyId };
  });

  app.get('/graph', async () => {
    const rows = await loadActiveFields();
    const compiled = FieldCompiler.compileFields(rows);
    const graph = FieldCompiler.buildExecutionGraph(compiled);
    const [modelsRes, validationsRes] = await Promise.all([
      pool.query(`SELECT id, display_name, modality FROM model_registry WHERE is_allowed = true AND is_deprecated = false`),
      pool.query(`SELECT rule_id, rule_name, severity FROM validation_rules_registry WHERE is_active = true`)
    ]);
    const modelById = new Map(modelsRes.rows.map((row) => [row.id, row]));
    const ruleById = new Map(validationsRes.rows.map((row) => [row.rule_id, row]));
    const modelNodeIds = new Set<string>();
    const validationNodeIds = new Set<string>();
    const modelEdges = compiled.flatMap((field) => {
      if (!field.model_id || !modelById.has(field.model_id)) return [];
      const modelNodeId = `model:${field.model_id}`;
      modelNodeIds.add(field.model_id);
      return [{
        id: `${field.field_id}->${modelNodeId}`,
        source: field.field_id,
        target: modelNodeId,
        type: 'uses_model'
      }];
    });
    const validationEdges = compiled.flatMap((field) =>
      [...(field.validation_rule_ids || []), ...(field.hard_fail_rule_ids || [])].flatMap((ruleId) => {
        if (!ruleById.has(ruleId)) return [];
        validationNodeIds.add(ruleId);
        return [{
          id: `${field.field_id}->rule:${ruleId}`,
          source: field.field_id,
          target: `rule:${ruleId}`,
          type: 'uses_validation'
        }];
      })
    );
    const modelNodes = Array.from(modelNodeIds).map((modelId) => ({
      id: `model:${modelId}`,
      label: modelById.get(modelId)?.display_name || modelId,
      type: 'model',
      model_id: modelId,
      modality: modelById.get(modelId)?.modality || null
    }));
    const validationNodes = Array.from(validationNodeIds).map((ruleId) => ({
      id: `rule:${ruleId}`,
      label: ruleById.get(ruleId)?.rule_name || ruleId,
      type: 'validation',
      rule_id: ruleId,
      severity: ruleById.get(ruleId)?.severity || null
    }));
    return {
      ...graph,
      nodes: [...graph.nodes, ...modelNodes, ...validationNodes],
      edges: [...graph.edges, ...modelEdges, ...validationEdges],
      summary: {
        field_count: compiled.length,
        execution_group_count: graph.execution_groups.length,
        dependency_edge_count: graph.edges.filter((edge) => edge.type === 'depends_on').length,
        execution_group_edge_count: graph.edges.filter((edge) => edge.type === 'execution_group_member').length,
        model_edge_count: modelEdges.length,
        validation_edge_count: validationEdges.length
      }
    };
  });

  app.get('/compiled-artifacts', async () => {
    const { rows } = await pool.query(`SELECT * FROM compiled_artifacts ORDER BY created_at DESC LIMIT 50`);
    return rows;
  });

  app.get('/library-integrity', async () => {
    return buildLibraryIntegrityReport(pool as any);
  });

  app.get('/compiled-artifacts/:artifactId', async (req) => {
    const { artifactId } = req.params as { artifactId: string };
    const { rows } = await pool.query(`SELECT * FROM compiled_artifacts WHERE id = $1 LIMIT 1`, [artifactId]);
    return rows[0] ?? null;
  });

  app.get('/:fieldId', async (req) => {
    const { fieldId } = req.params as { fieldId: string };
    return loadActiveField(fieldId);
  });

  app.get('/:fieldId/history', async (req) => {
    const { fieldId } = req.params as { fieldId: string };
    const { rows } = await pool.query(
      `SELECT * FROM field_library WHERE field_id = $1 ORDER BY valid_from DESC`,
      [fieldId]
    );
    return rows;
  });

  app.put('/:fieldId', async (req) => {
    const { fieldId } = req.params as { fieldId: string };
    const body = req.body as Record<string, any>;
    const overrides = normalizeFieldOverrides(body);
    if (!Object.keys(overrides).length) {
      return { ok: false, message: 'No valid fields to update' };
    }
    const row = await createVersionedField(fieldId, overrides);
    return { ok: true, field: row };
  });

  app.post('/:fieldId/clone', async (req, reply) => {
    const { fieldId } = req.params as { fieldId: string };
    const body = req.body as Record<string, any>;
    const current = await loadActiveField(fieldId);
    if (!current) {
      reply.code(404);
      return { ok: false, message: 'Field not found' };
    }
    const nextFieldId = String(body.new_field_id || `${fieldId}-variant`);
    await pool.query(
      `INSERT INTO field_library (
        field_id, field_name, section, field_mode, waterfall_level, depends_on, outputs_to,
        si_objective, si_must_do, si_must_not_do, si_decision_rules, si_quality_requirements,
        si_failure_conditions, dp_template, dp_required_vars, dp_optional_vars, dp_empty_value_behavior,
        provider_id, model_id, modality, temperature, max_tokens, top_p, retry_limit,
        execution_policy, timeout_seconds, validation_rule_ids, hard_fail_rule_ids, output_type,
        json_schema, media_profile_id, is_active, created_by, notes
      )
      SELECT
        $1, field_name, section, field_mode, waterfall_level, depends_on, outputs_to,
        si_objective, si_must_do, si_must_not_do, si_decision_rules, si_quality_requirements,
        si_failure_conditions, dp_template, dp_required_vars, dp_optional_vars, dp_empty_value_behavior,
        provider_id, model_id, modality, temperature, max_tokens, top_p, retry_limit,
        execution_policy, timeout_seconds, validation_rule_ids, hard_fail_rule_ids, output_type,
        json_schema, media_profile_id, false, created_by, coalesce(notes,'')
      FROM field_library WHERE id = $2`,
      [nextFieldId, current.id]
    );
    reply.code(201);
    return { ok: true, field_id: nextFieldId };
  });

  app.post('/:fieldId/promote', async (req) => {
    const { fieldId } = req.params as { fieldId: string };
    const body = req.body as Record<string, any>;
    const sourceFieldId = String(body.source_field_id || fieldId);
    const source = await loadActiveField(sourceFieldId);
    if (!source) {
      throw new Error(`Source field not found: ${sourceFieldId}`);
    }
    const row = await createVersionedField(fieldId, {
      ...source,
      field_id: fieldId,
      is_active: true,
      notes: `Promoted from ${sourceFieldId} at ${new Date().toISOString()}`
    });
    return { ok: true, field: row };
  });

  app.post('/compile', async (req) => {
    const body = (req.body as Record<string, any> | undefined) ?? {};
    const { rows } = await pool.query(
      `SELECT * FROM (
         SELECT DISTINCT ON (field_id) *
         FROM field_library
         WHERE is_active = true AND valid_to IS NULL
         ORDER BY field_id, valid_from DESC
       ) current_fields
       ORDER BY waterfall_level, field_id`
    );
    const compiled = FieldCompiler.compileFields(rows);

    const templateKey = body.template_key ? String(body.template_key) : null;
    const template = templateKey
      ? (await pool.query(`SELECT * FROM content_type_templates WHERE template_key = $1 AND is_active = true LIMIT 1`, [templateKey])).rows[0] ?? null
      : null;
    const templateFieldIds = parseTemplateFieldIds(template?.default_field_ids);
    const selected = templateFieldIds.length ? FieldCompiler.selectFields(compiled, templateFieldIds) : compiled;
    const order = FieldCompiler.getExecutionOrder(selected);
    const graph = FieldCompiler.buildExecutionGraph(selected);

    const artifact = {
      order,
      fields: selected,
      graph,
      execution_groups: graph.execution_groups,
      template
    };

    const hash = artifactHash(artifact);
    const fieldLibraryVersionHash = selected.length
      ? artifactHash(selected.map((row) => row.version_hash || row.field_id))
      : null;
    await pool.query(
      `INSERT INTO compiled_artifacts (
        artifact_type, content_type_template_id, field_library_version_hash, compile_input_json, artifact_json, artifact_hash, created_by
      ) VALUES (
        'field_manifest',
        $1,
        $2,
        $3,
        $4,
        $5,
        $6
      )`,
      [
        template?.id ?? null,
        fieldLibraryVersionHash,
        JSON.stringify(body),
        JSON.stringify(artifact),
        hash,
        body.created_by || 'api'
      ]
    );

    return { artifact_hash: hash, order, fields: selected, graph, execution_groups: graph.execution_groups, template };
  });
}

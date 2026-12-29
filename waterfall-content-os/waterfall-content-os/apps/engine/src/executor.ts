import { pool } from '@waterfall/db';
import { renderTemplate } from '@waterfall/prompt-renderer';
import { tryParseJsonLenient, validateOutput } from '@waterfall/validators';
import { callOpenAIImage, callOpenAIText } from './providers/openai.js';
import type { FieldDefinition, ValidationRuleRow } from '@waterfall/shared-types';

export type ExecutionGroupConfig = {
  group_id: string;
  leader_field_id: string;
  member_field_ids: string[];
  output_key: string;
  mode?: string;
  shared_objective?: string;
  shared_must_do?: string[];
  shared_must_not_do?: string[];
  shared_prompt_template?: string;
};

function getModelFallbackChain(field: FieldDefinition) {
  const chain = field.si_decision_rules?.model_fallback_chain;
  if (!Array.isArray(chain)) return [];
  return chain.map(String).filter(Boolean);
}

async function resolveAllowedModelCandidates(field: FieldDefinition) {
  const candidates = Array.from(
    new Set(
      [field.model_id, ...getModelFallbackChain(field)].filter((value): value is string => typeof value === 'string' && value.length > 0)
    )
  );
  if (!candidates.length) {
    return { modelCandidates: [], modality: field.modality || 'text' };
  }
  const { rows } = await pool.query(`SELECT * FROM model_registry WHERE id = ANY($1::text[])`, [candidates]);
  const byId = new Map(rows.map((row) => [row.id, row]));
  const allowed = candidates.filter((modelId) => {
    const row = byId.get(modelId);
    return row && !row.is_deprecated && row.is_allowed !== false;
  });
  if (!allowed.length) {
    throw new Error(`No allowed model candidates for ${field.field_id}: ${candidates.join(', ')}`);
  }
  const primaryMeta = byId.get(allowed[0]);
  return {
    modelCandidates: allowed,
    modality: field.modality || primaryMeta?.modality || 'text'
  };
}

export function isResolved(field: FieldDefinition, context: Record<string, any>) {
  return context[field.field_id] !== undefined || context[field.field_name || field.field_id] !== undefined;
}

export function dependenciesReady(field: FieldDefinition, context: Record<string, any>, satisfiedFieldIds: Set<string> = new Set()) {
  return (field.depends_on || []).every((depId) => context[depId] !== undefined || satisfiedFieldIds.has(depId));
}

export function getExecutionGroup(field: FieldDefinition): ExecutionGroupConfig | null {
  const raw = field.si_decision_rules?.execution_group;
  if (!raw || typeof raw !== 'object') return null;
  if (!raw.group_id || !Array.isArray(raw.member_field_ids) || !raw.output_key) return null;
  return raw as ExecutionGroupConfig;
}

export async function loadRules(ruleIds: string[]): Promise<ValidationRuleRow[]> {
  if (!ruleIds.length) return [];
  const { rows } = await pool.query(`SELECT rule_id, rule_name, rule_type, rule_config_json, severity, error_message, is_active FROM validation_rules_registry WHERE rule_id = ANY($1::text[])`, [ruleIds]);
  return rows;
}

async function persistFieldValue(args: {
  field: FieldDefinition;
  jobId: string;
  normalized: any;
  startedAt: Date;
  completedAt: Date;
  modelUsed: string | null;
  latency: number;
}) {
  await pool.query(`INSERT INTO field_values (job_id, field_id, value_text, value_json, output_type, model_used, latency_ms, started_at, completed_at, validation_status) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'passed')`, [
    args.jobId,
    args.field.field_id,
    typeof args.normalized === 'string' ? args.normalized : null,
    JSON.stringify(typeof args.normalized === 'string' ? { value: args.normalized } : args.normalized),
    args.field.output_type || 'json',
    args.modelUsed,
    args.latency,
    args.startedAt,
    args.completedAt
  ]);

  await pool.query(`INSERT INTO runtime_context (job_id, context_key, context_value) VALUES ($1,$2,$3) ON CONFLICT (job_id, context_key) DO UPDATE SET context_value = EXCLUDED.context_value, updated_at = now()`, [args.jobId, args.field.field_name || args.field.field_id, JSON.stringify(args.normalized)]);
  await pool.query(`INSERT INTO runtime_context (job_id, context_key, context_value) VALUES ($1,$2,$3) ON CONFLICT (job_id, context_key) DO UPDATE SET context_value = EXCLUDED.context_value, updated_at = now()`, [args.jobId, args.field.field_id, JSON.stringify(args.normalized)]);
}

function normalizeByOutputType(field: FieldDefinition, raw: any) {
  if ((field.output_type === 'json' || field.output_type === 'list') && typeof raw === 'string') {
    return tryParseJsonLenient(raw);
  }
  return raw;
}

export async function runSingleField(field: FieldDefinition, jobId: string, context: Record<string, any>) {
  const missing = (field.depends_on || []).filter((dep) => !(dep in context));
  if (missing.length) throw new Error(`Missing dependencies for ${field.field_id}: ${missing.join(', ')}`);

  const system = [
    field.si_objective || '',
    ...(Array.isArray(field.si_must_do) ? field.si_must_do : []),
    ...(Array.isArray(field.si_quality_requirements) ? field.si_quality_requirements : []),
    ...(Array.isArray(field.si_must_not_do) ? (field.si_must_not_do as string[]).map((x) => `MUST NOT: ${x}`) : [])
  ].filter(Boolean).join('\n');

  const prompt = renderTemplate(field.dp_template || '', context);
  let raw: any = null;
  const startedAt = new Date();
  const { modelCandidates, modality } = await resolveAllowedModelCandidates(field);

  if (!modelCandidates.length) {
    raw = context[field.field_id] ?? null;
  } else if (modality === 'text') {
    const response = await callOpenAIText({
      model: modelCandidates[0]!,
      model_fallback_chain: modelCandidates.slice(1),
      system,
      prompt,
      max_output_tokens: field.max_tokens ?? 2000,
      temperature: field.temperature ?? 0.7
    });
    raw = response;
  } else if (modality === 'image') {
    raw = await callOpenAIImage({ model: modelCandidates[0]!, prompt });
  } else if (modality === 'video') {
    raw = { status: 'pending', provider: field.provider_id, model: modelCandidates[0], prompt };
  } else {
    raw = { status: 'unsupported_modality', modality };
  }

  const modelUsed = raw?.modelUsed || modelCandidates[0] || field.model_id || null;
  const normalized = normalizeByOutputType(field, raw?.output ?? raw);

  const rules = await loadRules([...(field.validation_rule_ids || []), ...(field.hard_fail_rule_ids || [])]);
  validateOutput(normalized, rules);

  const completedAt = new Date();
  const latency = completedAt.getTime() - startedAt.getTime();

  await persistFieldValue({
    field,
    jobId,
    normalized,
    startedAt,
    completedAt,
    modelUsed,
    latency
  });

  return normalized;
}

export async function runExecutionGroup(leaderField: FieldDefinition, memberFields: FieldDefinition[], jobId: string, context: Record<string, any>) {
  const group = getExecutionGroup(leaderField);
  if (!group) throw new Error(`Field ${leaderField.field_id} is not configured as an execution-group leader`);
  const unresolvedMembers = memberFields.filter((field) => !isResolved(field, context));
  const memberIds = new Set(unresolvedMembers.map((field) => field.field_id));
  const blocked = unresolvedMembers.find((field) => !dependenciesReady(field, context, memberIds));
  if (blocked) {
    throw new Error(`Execution group ${group.group_id} blocked by unresolved dependencies for ${blocked.field_id}`);
  }

  const system = [
    group.shared_objective || leaderField.si_objective || '',
    ...(Array.isArray(group.shared_must_do) ? group.shared_must_do : []),
    ...(Array.isArray(leaderField.si_quality_requirements) ? leaderField.si_quality_requirements : []),
    ...(Array.isArray(group.shared_must_not_do) ? group.shared_must_not_do.map((value) => `MUST NOT: ${value}`) : [])
  ].filter(Boolean).join('\n');
  const prompt = renderTemplate(group.shared_prompt_template || leaderField.dp_template || '', context);
  const startedAt = new Date();
  const { modelCandidates } = await resolveAllowedModelCandidates(leaderField);
  const raw = await callOpenAIText({
    model: modelCandidates[0] || leaderField.model_id || 'gpt-4o',
    model_fallback_chain: modelCandidates.slice(1),
    system,
    prompt,
    max_output_tokens: leaderField.max_tokens ?? 2000,
    temperature: leaderField.temperature ?? 0.2,
    json_schema: leaderField.json_schema,
    json_schema_name: group.group_id
  });

  const parsed = typeof raw.output === 'string' ? tryParseJsonLenient(raw.output) : raw.output;
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error(`Execution group ${group.group_id} did not return an object payload`);
  }

  const completedAt = new Date();
  const latency = completedAt.getTime() - startedAt.getTime();
  const outputs: Record<string, any> = {};

  for (const field of unresolvedMembers) {
    const memberGroup = getExecutionGroup(field);
    const outputKey = memberGroup?.output_key || field.field_name || field.field_id;
    if (!(outputKey in parsed)) {
      throw new Error(`Execution group ${group.group_id} missing output for ${outputKey}`);
    }
    const normalized = normalizeByOutputType(field, (parsed as Record<string, any>)[outputKey]);
    const rules = await loadRules([...(field.validation_rule_ids || []), ...(field.hard_fail_rule_ids || [])]);
    validateOutput(normalized, rules);
    await persistFieldValue({
      field,
      jobId,
      normalized,
      startedAt,
      completedAt,
      modelUsed: raw.modelUsed || leaderField.model_id || null,
      latency
    });
    outputs[field.field_id] = normalized;
    outputs[field.field_name || field.field_id] = normalized;
  }

  return outputs;
}

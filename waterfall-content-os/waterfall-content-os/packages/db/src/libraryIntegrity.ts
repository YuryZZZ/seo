import { createHash } from 'crypto';
import type { Pool } from 'pg';
import { FieldCompiler } from '@waterfall/field-compiler';

type FieldLike = {
  field_id: string;
  field_name?: string | null;
  field_mode?: string | null;
  waterfall_level?: number | null;
  depends_on?: string[] | string | null;
  version_hash?: string | null;
};

type TemplateLike = {
  id: string;
  template_key: string;
  template_name: string;
  default_field_ids?: string[] | string | null;
};

function parseStringList(input: unknown): string[] {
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

function findMissingDependencies(fields: FieldLike[]) {
  const ids = new Set(fields.map((field) => field.field_id));
  return fields.flatMap((field) =>
    parseStringList(field.depends_on)
      .filter((depId) => !ids.has(depId))
      .map((depId) => ({ field_id: field.field_id, missing_dependency: depId }))
  );
}

function findCycleFields(fields: FieldLike[]) {
  try {
    FieldCompiler.getExecutionOrder(FieldCompiler.compileFields(fields as any));
    return [] as string[];
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    const prefix = 'Dependency cycle detected: ';
    if (!message.startsWith(prefix)) return ['unknown'];
    return message.slice(prefix.length).split(',').map((value) => value.trim()).filter(Boolean);
  }
}

function hashFields(fields: FieldLike[]) {
  const payload = fields.map((field) => field.version_hash || field.field_id);
  return createHash('sha256').update(JSON.stringify(payload)).digest('hex');
}

export async function buildLibraryIntegrityReport(pool: Pool) {
  const [currentFieldRows, duplicateRows, templateRows] = await Promise.all([
    pool.query(
      `SELECT * FROM (
         SELECT DISTINCT ON (field_id) *
         FROM field_library
         WHERE is_active = true AND valid_to IS NULL
         ORDER BY field_id, valid_from DESC
       ) current_fields
       ORDER BY waterfall_level, field_id`
    ),
    pool.query(
      `SELECT field_id, COUNT(*)::int AS duplicate_count
       FROM field_library
       WHERE is_active = true AND valid_to IS NULL
       GROUP BY field_id
       HAVING COUNT(*) > 1
       ORDER BY field_id`
    ),
    pool.query(
      `SELECT id, template_key, template_name, default_field_ids
       FROM content_type_templates
       WHERE is_active = true
       ORDER BY template_key`
    )
  ]);

  const currentFields = FieldCompiler.compileFields(currentFieldRows.rows as any);
  const templates = templateRows.rows as TemplateLike[];
  const globalMissingDependencies = findMissingDependencies(currentFields);
  const globalCycleFields = findCycleFields(currentFields);
  const sectionCounts = currentFields.reduce<Record<string, number>>((acc, field) => {
    const key = String(field.section || 'unknown');
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const modeCounts = currentFields.reduce<Record<string, number>>((acc, field) => {
    const key = String(field.field_mode || 'unknown');
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});

  const templatesReport = templates.map((template) => {
    const declaredFieldIds = parseStringList(template.default_field_ids);
    const selectedFields = declaredFieldIds.length ? FieldCompiler.selectFields(currentFields, declaredFieldIds) : currentFields;
    const selectedIds = new Set(selectedFields.map((field) => field.field_id));
    const missingDeclaredFieldIds = declaredFieldIds.filter((fieldId) => !selectedIds.has(fieldId));
    const missingDependencies = findMissingDependencies(selectedFields);
    const cycleFields = findCycleFields(selectedFields);
    const executionOrder = cycleFields.length ? [] : FieldCompiler.getExecutionOrder(selectedFields);

    return {
      template_key: template.template_key,
      template_name: template.template_name,
      declared_field_count: declaredFieldIds.length,
      selected_field_count: selectedFields.length,
      execution_order_count: executionOrder.length,
      declared_field_ids: declaredFieldIds,
      missing_declared_field_ids: missingDeclaredFieldIds,
      missing_dependencies: missingDependencies,
      cycle_field_ids: cycleFields,
      field_library_version_hash: hashFields(selectedFields),
      ok: missingDeclaredFieldIds.length === 0 && missingDependencies.length === 0 && cycleFields.length === 0
    };
  });

  return {
    generated_at: new Date().toISOString(),
    summary: {
      active_field_count: currentFields.length,
      active_template_count: templates.length,
      duplicate_current_field_ids: duplicateRows.rows.length,
      global_missing_dependency_count: globalMissingDependencies.length,
      global_cycle_field_count: globalCycleFields.length
    },
    sections: sectionCounts,
    field_modes: modeCounts,
    global: {
      duplicate_current_field_ids: duplicateRows.rows,
      missing_dependencies: globalMissingDependencies,
      cycle_field_ids: globalCycleFields,
      field_library_version_hash: hashFields(currentFields)
    },
    templates: templatesReport,
    ok:
      duplicateRows.rows.length === 0 &&
      globalMissingDependencies.length === 0 &&
      globalCycleFields.length === 0 &&
      templatesReport.every((template) => template.ok)
  };
}


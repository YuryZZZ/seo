import 'dotenv/config';
import { readFileSync } from 'fs';
import { pool } from './index.js';

interface JsonField {
  field_id: string;
  field_name: string;
  section: string;
  field_mode: string;
  waterfall_level: number;
  depends_on?: string[];
  execution_policy?: string;
  system_instruction?: {
    objective?: string;
    must_do?: string[];
    must_not_do?: string[];
    decision_rules?: any;
    quality_requirements?: string[];
    failure_conditions?: string[];
  };
  dynamic_prompt?: string;
  execution_config?: {
    provider_id?: string | null;
    model_id?: string | null;
    modality?: string;
    temperature?: number;
    max_tokens?: number;
  };
  validation_rule_ids?: string[];
  hard_fail_rule_ids?: string[];
  output_type?: string;
  json_schema?: any;
  is_active?: boolean;
}

async function main() {
  const path = process.argv[2];
  if (!path) throw new Error('Usage: tsx packages/db/src/importFieldLibrary.ts <json-file>');
  const json = JSON.parse(readFileSync(path, 'utf-8')) as JsonField[];

  await pool.query('BEGIN');
  try {
    for (const f of json) {
      await pool.query(`UPDATE field_library SET valid_to = now(), updated_at = now() WHERE field_id = $1 AND valid_to IS NULL`, [f.field_id]);
      await pool.query(
        `INSERT INTO field_library (
          field_id, field_name, section, field_mode, waterfall_level, depends_on,
          execution_policy, si_objective, si_must_do, si_must_not_do, si_decision_rules,
          si_quality_requirements, si_failure_conditions,
          dp_template, provider_id, model_id, modality, temperature, max_tokens,
          validation_rule_ids, hard_fail_rule_ids, output_type, is_active, created_by
          , json_schema
        ) VALUES (
          $1,$2,$3,$4,$5,$6,
          $7,$8,$9,$10,$11,
          $12,$13,
          $14,$15,$16,$17,$18,$19,
          $20,$21,$22,$23,$24,
          $25
        )`,
        [
          f.field_id,
          f.field_name,
          f.section,
          f.field_mode,
          f.waterfall_level,
          f.depends_on || [],
          f.execution_policy || 'run_once',
          f.system_instruction?.objective || '',
          f.system_instruction?.must_do || [],
          f.system_instruction?.must_not_do || [],
          JSON.stringify(f.system_instruction?.decision_rules || {}),
          f.system_instruction?.quality_requirements || [],
          f.system_instruction?.failure_conditions || [],
          f.dynamic_prompt || '',
          f.execution_config?.provider_id || null,
          f.execution_config?.model_id || null,
          f.execution_config?.modality || 'text',
          f.execution_config?.temperature ?? 0.7,
          f.execution_config?.max_tokens ?? 2000,
          f.validation_rule_ids || [],
          f.hard_fail_rule_ids || [],
          f.output_type || 'string',
          f.is_active ?? true,
          'importFieldLibrary',
          JSON.stringify(f.json_schema ?? null)
        ]
      );
    }
    await pool.query('COMMIT');
  } catch (err) {
    await pool.query('ROLLBACK');
    throw err;
  }

  console.log(`Imported ${json.length} fields`);
  await pool.end();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

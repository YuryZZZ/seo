import 'dotenv/config';
import { mkdirSync, writeFileSync } from 'fs';
import { join, resolve } from 'path';
import { buildLibraryIntegrityReport } from './libraryIntegrity.js';
import { pool } from './index.js';

function renderMarkdown(report: any) {
  const lines: string[] = [];
  lines.push('# Field Library Integrity Report');
  lines.push('');
  lines.push(`Generated: ${report.generated_at}`);
  lines.push(`Overall status: ${report.ok ? 'OK' : 'NOT OK'}`);
  lines.push('');
  lines.push('## Summary');
  lines.push('');
  lines.push(`- Active fields: ${report.summary.active_field_count}`);
  lines.push(`- Active templates: ${report.summary.active_template_count}`);
  lines.push(`- Duplicate current field IDs: ${report.summary.duplicate_current_field_ids}`);
  lines.push(`- Global missing dependencies: ${report.summary.global_missing_dependency_count}`);
  lines.push(`- Global cycle field count: ${report.summary.global_cycle_field_count}`);
  lines.push('');
  lines.push('## Templates');
  lines.push('');
  for (const template of report.templates) {
    lines.push(`### ${template.template_key}`);
    lines.push('');
    lines.push(`- Status: ${template.ok ? 'OK' : 'NOT OK'}`);
    lines.push(`- Declared fields: ${template.declared_field_count}`);
    lines.push(`- Selected fields: ${template.selected_field_count}`);
    lines.push(`- Execution order count: ${template.execution_order_count}`);
    lines.push(`- Missing declared field IDs: ${template.missing_declared_field_ids.length}`);
    lines.push(`- Missing dependencies: ${template.missing_dependencies.length}`);
    lines.push(`- Cycle fields: ${template.cycle_field_ids.length}`);
    lines.push('');
  }
  if (report.global.missing_dependencies.length) {
    lines.push('## Global Missing Dependencies');
    lines.push('');
    for (const item of report.global.missing_dependencies) {
      lines.push(`- ${item.field_id} -> ${item.missing_dependency}`);
    }
    lines.push('');
  }
  return `${lines.join('\n')}\n`;
}

async function main() {
  const report = await buildLibraryIntegrityReport(pool);
  const planningDir = resolve(process.cwd(), '..', 'planning');
  mkdirSync(planningDir, { recursive: true });
  const jsonPath = join(planningDir, 'FIELD_LIBRARY_INTEGRITY_REPORT.json');
  const mdPath = join(planningDir, 'FIELD_LIBRARY_INTEGRITY_REPORT.md');
  writeFileSync(jsonPath, JSON.stringify(report, null, 2), 'utf-8');
  writeFileSync(mdPath, renderMarkdown(report), 'utf-8');
  console.log(JSON.stringify({ ok: report.ok, json_path: jsonPath, md_path: mdPath, summary: report.summary }, null, 2));
  await pool.end();
  process.exit(report.ok ? 0 : 1);
}

main().catch(async (err) => {
  console.error(err);
  await pool.end();
  process.exit(1);
});

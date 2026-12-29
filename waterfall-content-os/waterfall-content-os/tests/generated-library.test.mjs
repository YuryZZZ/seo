import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { FieldCompiler } from '../packages/field-compiler/dist/field-compiler/src/index.js';

const root = new URL('../', import.meta.url);
const readJson = (relativePath) => JSON.parse(readFileSync(new URL(relativePath, root), 'utf8'));
const readText = (relativePath) => readFileSync(new URL(relativePath, root), 'utf8');

test('generated local-service library has expected counts and dependency closure', () => {
  const fields = readJson('./data/imports/complete_waterfall_field_library.json');
  assert.equal(fields.length, 192);

  const ids = new Set(fields.map((field) => field.field_id));
  assert.equal(ids.size, fields.length);

  const levelCounts = fields.reduce((acc, field) => {
    acc[field.waterfall_level] = (acc[field.waterfall_level] || 0) + 1;
    return acc;
  }, {});

  assert.deepEqual(levelCounts, {
    1: 16,
    2: 28,
    3: 28,
    4: 56,
    5: 32,
    6: 20,
    7: 12
  });

  for (const field of fields) {
    for (const depId of field.depends_on || []) {
      assert.ok(ids.has(depId), `${field.field_id} depends on missing ${depId}`);
    }
  }
});

test('generated inventory and docs match the expanded app contract', () => {
  const inventory = readJson('./data/exports/field_library_inventory.json');
  const executionGroupInventory = readJson('./data/exports/execution_group_inventory.json');
  const templateFamilyInventory = readJson('./data/exports/template_family_inventory.json');
  const modelPolicyInventory = readJson('./data/exports/model_policy_inventory.json');
  const evaluationPolicyInventory = readJson('./data/exports/evaluation_policy_inventory.json');
  assert.equal(inventory.field_count, 192);
  assert.equal(inventory.template_count, 10);
  assert.equal(inventory.templates.local_service.field_count, 192);
  assert.ok(executionGroupInventory.execution_group_count >= 12);
  assert.ok(executionGroupInventory.groups.meta_pack);
  assert.ok(templateFamilyInventory.template_count >= 10);
  assert.ok(templateFamilyInventory.templates.local_service_city_page.field_count >= 150);
  assert.ok(templateFamilyInventory.templates.local_service_faq_hub.field_count <= 200);
  assert.ok(modelPolicyInventory.model_counts['gpt-5'] > 0);
  assert.ok(modelPolicyInventory.model_counts['gpt-4o'] > 0);
  assert.ok(modelPolicyInventory.model_counts['gpt-4o-mini'] > 0);
  assert.ok(evaluationPolicyInventory.fields['L4-301']);

  const readme = readText('./README.md');
  const fieldMap = readText('./docs/FIELD_LIBRARY_FULL_MAP.md');
  const templateCatalog = readText('./docs/TEMPLATE_CATALOG.md');
  const executionGroupCatalog = readText('./docs/EXECUTION_GROUP_CATALOG.md');
  const templateFamilyMatrix = readText('./docs/TEMPLATE_FAMILY_MATRIX.md');
  const modelPolicyMatrix = readText('./docs/MODEL_POLICY_MATRIX.md');
  const evaluationPolicyMatrix = readText('./docs/EVALUATION_POLICY_MATRIX.md');

  assert.match(readme, /192 declared fields/);
  assert.match(fieldMap, /192 fields/);
  assert.match(templateCatalog, /local_service_audit_pack/);
  assert.match(templateCatalog, /local_service_city_page/);
  assert.match(executionGroupCatalog, /Execution Group Catalog/);
  assert.match(executionGroupCatalog, /meta_pack/);
  assert.match(templateFamilyMatrix, /Template Family Matrix/);
  assert.match(templateFamilyMatrix, /local_service_review_page/);
  assert.match(modelPolicyMatrix, /Model Policy Matrix/);
  assert.match(modelPolicyMatrix, /gpt-5/);
  assert.match(evaluationPolicyMatrix, /Evaluation Policy Matrix/);
  assert.match(evaluationPolicyMatrix, /eval_meta_title/);
});

test('generated library includes grouped execution packs for small sibling fields', () => {
  const fields = readJson('./data/imports/complete_waterfall_field_library.json');
  const byName = Object.fromEntries(fields.map((field) => [field.field_name, field]));
  const groupIds = new Set(
    fields
      .map((field) => field.system_instruction?.decision_rules?.execution_group?.group_id)
      .filter(Boolean)
  );

  const metaTitle = byName.meta_title;
  const ogTitle = byName.og_title;
  const emailSubjects = byName.email_subject_lines;
  const heroIntro = byName.hero_intro;
  const cmsFieldMap = byName.cms_field_map;
  const serviceVariantPack = byName.service_variant_pack;

  assert.equal(metaTitle.system_instruction.decision_rules.execution_group.group_id, 'meta_pack');
  assert.equal(ogTitle.system_instruction.decision_rules.execution_group.group_id, 'social_meta_pack');
  assert.equal(emailSubjects.system_instruction.decision_rules.execution_group.group_id, 'distribution_copy_pack');
  assert.equal(heroIntro.system_instruction.decision_rules.execution_group.group_id, 'publish_primary_sections_pack');
  assert.equal(cmsFieldMap.system_instruction.decision_rules.execution_group.group_id, 'audit_delivery_pack');
  assert.equal(serviceVariantPack.system_instruction.decision_rules.execution_group.group_id, 'expansion_strategy_pack');
  assert.equal(metaTitle.execution_policy, 'grouped_structured_output');
  assert.ok(metaTitle.json_schema);
  assert.ok(groupIds.size >= 12);
});

test('generated library graph exposes execution-group nodes and edges', () => {
  const fields = FieldCompiler.compileFields(readJson('./data/imports/complete_waterfall_field_library.json'));
  const graph = FieldCompiler.buildExecutionGraph(fields);

  assert.equal(graph.order.length, 192);
  assert.ok(graph.execution_groups.length >= 12);
  assert.ok(graph.nodes.some((node) => node.type === 'execution_group' && node.id === 'group:meta_pack'));
  assert.ok(graph.edges.some((edge) => edge.type === 'execution_group_member' && edge.source === 'group:meta_pack'));
  assert.ok(graph.edges.some((edge) => edge.type === 'depends_on'));

  const metaPack = graph.execution_groups.find((group) => group.group_id === 'meta_pack');
  assert.ok(metaPack);
  assert.ok(metaPack.field_count >= 2);
  assert.ok(metaPack.output_keys.includes('meta_title'));
});

test('generated library assigns model policy by field role', () => {
  const fields = readJson('./data/imports/complete_waterfall_field_library.json');
  const byName = Object.fromEntries(fields.map((field) => [field.field_name, field]));

  assert.equal(byName.body_content.execution_config.model_id, 'gpt-4o');
  assert.equal(byName.quality_report.execution_config.model_id, 'gpt-5');
  assert.equal(byName.meta_title.execution_config.model_id, 'gpt-4o-mini');
  assert.ok(Array.isArray(byName.quality_report.system_instruction.quality_requirements));
  assert.ok(Array.isArray(byName.slug.system_instruction.failure_conditions));
  assert.deepEqual(byName.quality_report.system_instruction.decision_rules.model_fallback_chain, ['gpt-4o', 'gpt-4o-mini']);
  assert.deepEqual(byName.meta_title.system_instruction.decision_rules.model_fallback_chain, ['gpt-4o']);
  assert.ok(byName.meta_title.system_instruction.decision_rules.evaluation_policy);
  assert.ok(byName.body_content.system_instruction.decision_rules.evaluation_policy.rubric.includes('publish_readiness'));
});

test('generated media fields carry production-grade prompt contracts', () => {
  const fields = readJson('./data/imports/complete_waterfall_field_library.json');
  const byName = Object.fromEntries(fields.map((field) => [field.field_name, field]));

  assert.equal(byName.image_shot_plan.execution_config.model_id, 'gpt-5');
  assert.equal(byName.video_shot_plan.execution_config.model_id, 'gpt-5');
  assert.equal(byName.hero_image_prompts.execution_config.model_id, 'gpt-4o');
  assert.match(byName.hero_image_prompts.dynamic_prompt, /negative prompt/i);
  assert.match(byName.video_prompts.dynamic_prompt, /camera motion/i);
  assert.match(byName.image_asset_manifest.dynamic_prompt, /quality_checks/i);
  assert.match(byName.asset_production_queue.dynamic_prompt, /release_order/i);
  assert.ok(byName.hero_image_prompts.system_instruction.must_do.some((line) => /creative direction/i.test(line)));
  assert.ok(byName.video_prompts.system_instruction.quality_requirements.some((line) => /production use/i.test(line)));
  assert.ok(byName.hero_image_prompts.system_instruction.failure_conditions.some((line) => /stock imagery/i.test(line)));
});

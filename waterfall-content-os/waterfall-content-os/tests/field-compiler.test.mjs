import test from 'node:test';
import assert from 'node:assert/strict';

import { FieldCompiler } from '../packages/field-compiler/dist/field-compiler/src/index.js';

test('FieldCompiler parses lists from JSON and delimited strings', () => {
  assert.deepEqual(FieldCompiler.parseJsonList('["A","B"]'), ['A', 'B']);
  assert.deepEqual(FieldCompiler.parseJsonList('A, B; C'), ['A', 'B', 'C']);
  assert.deepEqual(FieldCompiler.parseJsonList(null), []);
});

test('FieldCompiler normalizes nested import-library field contracts', () => {
  const [field] = FieldCompiler.compileFields([
    {
      field_id: 'L2-101',
      field_name: 'meta_title',
      depends_on: ['L1-001'],
      validation_rule_ids: [],
      hard_fail_rule_ids: [],
      system_instruction: {
        objective: 'Produce metadata',
        must_do: ['Stay concise'],
        must_not_do: ['Do not ramble'],
        decision_rules: {
          execution_group: {
            group_id: 'meta_pack',
            leader_field_id: 'L2-101',
            member_field_ids: ['L2-101', 'L2-102'],
            output_key: 'meta_title'
          }
        }
      },
      dynamic_prompt: 'Write the title',
      execution_config: {
        provider_id: 'openai',
        model_id: 'gpt-4o',
        modality: 'text',
        temperature: 0.2,
        max_tokens: 800
      }
    }
  ]);

  assert.equal(field.si_objective, 'Produce metadata');
  assert.deepEqual(field.si_must_do, ['Stay concise']);
  assert.equal(field.dp_template, 'Write the title');
  assert.equal(field.model_id, 'gpt-4o');
  assert.equal(field.temperature, 0.2);
  assert.equal(field.si_decision_rules.execution_group.group_id, 'meta_pack');
});

test('FieldCompiler selects requested fields with transitive dependencies', () => {
  const fields = FieldCompiler.compileFields([
    { field_id: 'L1-001', depends_on: [], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] },
    { field_id: 'L2-101', depends_on: ['L1-001'], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] },
    { field_id: 'L3-201', depends_on: ['L2-101'], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] }
  ]);

  const selected = FieldCompiler.selectFields(fields, ['L3-201']).map((field) => field.field_id);
  assert.deepEqual(selected, ['L1-001', 'L2-101', 'L3-201']);
});

test('FieldCompiler returns topological order and throws on cycles', () => {
  const ordered = FieldCompiler.compileFields([
    { field_id: 'L1-001', depends_on: [], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] },
    { field_id: 'L2-101', depends_on: ['L1-001'], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] },
    { field_id: 'L3-201', depends_on: ['L2-101'], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] }
  ]);
  assert.deepEqual(FieldCompiler.getExecutionOrder(ordered), ['L1-001', 'L2-101', 'L3-201']);

  const cyclic = FieldCompiler.compileFields([
    { field_id: 'L1-001', depends_on: ['L2-101'], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] },
    { field_id: 'L2-101', depends_on: ['L1-001'], outputs_to: [], validation_rule_ids: [], hard_fail_rule_ids: [] }
  ]);
  assert.throws(() => FieldCompiler.getExecutionOrder(cyclic), /Dependency cycle detected/);
});

test('FieldCompiler builds execution-group graph metadata', () => {
  const grouped = FieldCompiler.compileFields([
    {
      field_id: 'L1-001',
      field_name: 'service_name',
      waterfall_level: 1,
      depends_on: [],
      outputs_to: [],
      validation_rule_ids: [],
      hard_fail_rule_ids: []
    },
    {
      field_id: 'L2-101',
      field_name: 'meta_title',
      waterfall_level: 2,
      depends_on: ['L1-001'],
      outputs_to: [],
      validation_rule_ids: [],
      hard_fail_rule_ids: [],
      execution_policy: 'grouped_structured_output',
      si_decision_rules: {
        execution_group: {
          group_id: 'meta_pack',
          leader_field_id: 'L2-101',
          member_field_ids: ['L2-101', 'L2-102'],
          output_key: 'meta_title'
        }
      }
    },
    {
      field_id: 'L2-102',
      field_name: 'meta_description',
      waterfall_level: 2,
      depends_on: ['L2-101'],
      outputs_to: [],
      validation_rule_ids: [],
      hard_fail_rule_ids: [],
      execution_policy: 'grouped_structured_output',
      si_decision_rules: {
        execution_group: {
          group_id: 'meta_pack',
          leader_field_id: 'L2-101',
          member_field_ids: ['L2-101', 'L2-102'],
          output_key: 'meta_description'
        }
      }
    }
  ]);

  const graph = FieldCompiler.buildExecutionGraph(grouped);
  assert.deepEqual(graph.order, ['L1-001', 'L2-101', 'L2-102']);
  assert.equal(graph.execution_groups.length, 1);
  assert.deepEqual(graph.execution_groups[0], {
    group_id: 'meta_pack',
    leader_field_id: 'L2-101',
    member_field_ids: ['L2-101', 'L2-102'],
    output_keys: ['meta_title', 'meta_description'],
    field_count: 2
  });
  assert.ok(graph.nodes.find((node) => node.id === 'group:meta_pack'));
  assert.ok(graph.edges.find((edge) => edge.id === 'group:meta_pack->L2-101'));
  assert.ok(graph.edges.find((edge) => edge.id === 'L1-001->L2-101'));
});

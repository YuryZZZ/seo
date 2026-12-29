import test from 'node:test';
import assert from 'node:assert/strict';

import { pool } from '../apps/api/dist/apps/api/src/db.js';
import { buildApp } from '../apps/api/dist/apps/api/src/app.js';

const TEST_API_TOKEN = 'test-waterfall-api-token-12345';

function authHeaders(token = TEST_API_TOKEN) {
  return { authorization: `Bearer ${token}` };
}

async function withApiToken(token, fn) {
  const prevWaterfallToken = process.env.WATERFALL_API_TOKEN;
  const prevApiAuthToken = process.env.API_AUTH_TOKEN;
  if (token === undefined) {
    delete process.env.WATERFALL_API_TOKEN;
    delete process.env.API_AUTH_TOKEN;
  } else {
    process.env.WATERFALL_API_TOKEN = token;
    delete process.env.API_AUTH_TOKEN;
  }
  try {
    return await fn();
  } finally {
    if (prevWaterfallToken === undefined) {
      delete process.env.WATERFALL_API_TOKEN;
    } else {
      process.env.WATERFALL_API_TOKEN = prevWaterfallToken;
    }
    if (prevApiAuthToken === undefined) {
      delete process.env.API_AUTH_TOKEN;
    } else {
      process.env.API_AUTH_TOKEN = prevApiAuthToken;
    }
  }
}

const seedFields = [
  {
    id: 'row_keyword_1',
    field_id: 'L1-001',
    field_name: 'keyword',
    waterfall_level: 1,
    depends_on: [],
    outputs_to: [],
    validation_rule_ids: [],
    hard_fail_rule_ids: [],
    model_id: null,
    field_mode: 'input',
    execution_policy: 'manual_override_allowed',
    temperature: 0,
    max_tokens: 100,
    is_active: true,
    valid_from: '2026-03-20T00:00:00.000Z',
    valid_to: null,
    created_by: 'test'
  },
  {
    id: 'row_meta_title_1',
    field_id: 'L4-301',
    field_name: 'meta_title',
    waterfall_level: 4,
    depends_on: ['L1-001'],
    outputs_to: [],
    validation_rule_ids: ['rule_slug'],
    hard_fail_rule_ids: ['rule_len'],
    provider_id: 'openai',
    model_id: 'gpt-4o',
    field_mode: 'derived',
    execution_policy: 'grouped_structured_output',
    temperature: 0.2,
    max_tokens: 1200,
    is_active: true,
    valid_from: '2026-03-20T00:00:00.000Z',
    valid_to: null,
    created_by: 'test',
    si_decision_rules: {
      execution_group: {
        group_id: 'meta_pack',
        leader_field_id: 'L4-301',
        member_field_ids: ['L4-301', 'L4-302'],
        output_key: 'meta_title',
        shared_objective: 'Generate metadata.',
        shared_must_do: ['Return both fields.'],
        shared_must_not_do: ['Do not add extra keys.'],
        shared_prompt_template: 'Return metadata.'
      }
    }
  },
  {
    id: 'row_meta_description_1',
    field_id: 'L4-302',
    field_name: 'meta_description',
    waterfall_level: 4,
    depends_on: ['L4-301'],
    outputs_to: [],
    validation_rule_ids: ['rule_len'],
    hard_fail_rule_ids: [],
    provider_id: 'openai',
    model_id: 'gpt-4o',
    field_mode: 'derived',
    execution_policy: 'grouped_structured_output',
    temperature: 0.2,
    max_tokens: 1200,
    is_active: true,
    valid_from: '2026-03-20T00:00:00.000Z',
    valid_to: null,
    created_by: 'test',
    si_decision_rules: {
      execution_group: {
        group_id: 'meta_pack',
        leader_field_id: 'L4-301',
        member_field_ids: ['L4-301', 'L4-302'],
        output_key: 'meta_description',
        shared_objective: 'Generate metadata.',
        shared_must_do: ['Return both fields.'],
        shared_must_not_do: ['Do not add extra keys.'],
        shared_prompt_template: 'Return metadata.'
      }
    }
  }
];

function installQueryMock() {
  const original = pool.query.bind(pool);
  const insertCalls = [];
  const fieldRows = structuredClone(seedFields);
  let insertCounter = 10;

  function activeRows() {
    return fieldRows
      .filter((row) => row.is_active !== false && row.valid_to == null)
      .sort((a, b) => (a.waterfall_level - b.waterfall_level) || a.field_id.localeCompare(b.field_id));
  }

  function rowsForField(fieldId) {
    return fieldRows
      .filter((row) => row.field_id === fieldId)
      .sort((a, b) => new Date(b.valid_from).getTime() - new Date(a.valid_from).getTime());
  }

  pool.query = async (sql, params = []) => {
    const text = String(sql);

    if (text.includes('FROM field_library') && text.includes('DISTINCT ON (field_id)')) {
      return { rows: activeRows() };
    }
    if (text.includes('FROM field_library WHERE field_id = $1 AND is_active = true AND valid_to IS NULL')) {
      return { rows: rowsForField(params[0]).filter((row) => row.valid_to == null).slice(0, 1) };
    }
    if (text.includes('SELECT * FROM field_library WHERE field_id = $1 ORDER BY valid_from DESC')) {
      return { rows: rowsForField(params[0]) };
    }
    if (text.includes('SELECT * FROM field_library WHERE id = $1 LIMIT 1')) {
      return { rows: fieldRows.filter((row) => row.id === params[0]).slice(0, 1) };
    }
    if (text.includes('SELECT id, field_id, valid_from, valid_to, version_hash, updated_at FROM field_library WHERE field_id = $1 ORDER BY valid_from DESC')) {
      return {
        rows: rowsForField(params[0]).map((row) => ({
          id: row.id,
          field_id: row.field_id,
          valid_from: row.valid_from,
          valid_to: row.valid_to,
          version_hash: row.version_hash ?? `vh_${row.id}`,
          updated_at: row.updated_at ?? row.valid_from
        }))
      };
    }
    if (text.includes('UPDATE field_library SET valid_to = now()')) {
      const row = fieldRows.find((entry) => entry.id === params[0]);
      if (row) {
        row.valid_to = '2026-03-23T00:00:00.000Z';
        row.updated_at = row.valid_to;
      }
      return { rows: [] };
    }
    if (text.includes('INSERT INTO field_library')) {
      insertCounter += 1;
      const nextRow = {
        id: `row_insert_${insertCounter}`,
        field_id: params[0],
        field_name: params[1],
        section: params[2],
        field_mode: params[3],
        waterfall_level: params[4],
        depends_on: params[5],
        outputs_to: params[6],
        si_objective: params[7],
        si_must_do: params[8],
        si_must_not_do: params[9],
        si_decision_rules: params[10],
        si_quality_requirements: params[11],
        si_failure_conditions: params[12],
        dp_template: params[13],
        dp_required_vars: params[14],
        dp_optional_vars: params[15],
        dp_empty_value_behavior: params[16],
        provider_id: params[17],
        model_id: params[18],
        modality: params[19],
        temperature: params[20],
        max_tokens: params[21],
        top_p: params[22],
        retry_limit: params[23],
        execution_policy: params[24],
        timeout_seconds: params[25],
        validation_rule_ids: params[26],
        hard_fail_rule_ids: params[27],
        output_type: params[28],
        json_schema: params[29],
        media_profile_id: params[30],
        is_active: params[31],
        created_by: params[32],
        notes: params[33],
        valid_from: `2026-03-23T00:00:${String(insertCounter).padStart(2, '0')}.000Z`,
        valid_to: null,
        updated_at: `2026-03-23T00:00:${String(insertCounter).padStart(2, '0')}.000Z`,
        version_hash: `vh_insert_${insertCounter}`
      };
      fieldRows.push(nextRow);
      return { rows: [] };
    }
    if (text.includes('FROM content_type_templates')) {
      return {
        rows: [
          {
            id: 'tpl_local_service',
            template_key: 'local_service',
            default_field_ids: ['L4-302']
          }
        ]
      };
    }
    if (text.includes('FROM model_registry')) {
      return {
        rows: [
          { id: 'gpt-4o', display_name: 'GPT-4o', modality: 'text' }
        ]
      };
    }
    if (text.includes('FROM validation_rules_registry')) {
      return {
        rows: [
          { rule_id: 'rule_slug', rule_name: 'Slug Rule', severity: 'warn' },
          { rule_id: 'rule_len', rule_name: 'Length Rule', severity: 'error' }
        ]
      };
    }
    if (text.includes('INSERT INTO compiled_artifacts')) {
      insertCalls.push({ sql: text, params });
      return { rows: [] };
    }

    return { rows: [] };
  };

  return {
    insertCalls,
    activeRows,
    rowsForField,
    restore() {
      pool.query = original;
    }
  };
}

test('GET /api/fields/graph exposes grouped execution metadata', async () => {
  await withApiToken(TEST_API_TOKEN, async () => {
    const mock = installQueryMock();
    const app = await buildApp();

    try {
      const res = await app.inject({
        method: 'GET',
        url: '/api/fields/graph',
        headers: authHeaders()
      });
      assert.equal(res.statusCode, 200);
      const body = res.json();

      assert.equal(body.summary.field_count, 3);
      assert.equal(body.summary.execution_group_count, 1);
      assert.equal(body.summary.model_edge_count, 2);
      assert.equal(body.summary.validation_edge_count, 3);
      assert.equal(body.execution_groups[0].group_id, 'meta_pack');
      assert.ok(body.nodes.some((node) => node.id === 'group:meta_pack'));
      assert.ok(body.nodes.some((node) => node.id === 'model:gpt-4o'));
      assert.ok(body.nodes.some((node) => node.id === 'rule:rule_slug'));
      assert.ok(body.edges.some((edge) => edge.type === 'execution_group_member'));
      assert.ok(body.edges.some((edge) => edge.type === 'uses_model'));
      assert.ok(body.edges.some((edge) => edge.type === 'uses_validation'));
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

test('POST /api/fields/compile returns graph and execution groups and persists artifact', async () => {
  await withApiToken(TEST_API_TOKEN, async () => {
    const mock = installQueryMock();
    const app = await buildApp();

    try {
      const res = await app.inject({
        method: 'POST',
        url: '/api/fields/compile',
        headers: authHeaders(),
        payload: { template_key: 'local_service', created_by: 'test-suite' }
      });
      assert.equal(res.statusCode, 200);
      const body = res.json();

      assert.equal(body.order.length, 3);
      assert.equal(body.execution_groups.length, 1);
      assert.equal(body.graph.execution_groups[0].group_id, 'meta_pack');
      assert.ok(body.graph.nodes.some((node) => node.id === 'group:meta_pack'));
      assert.equal(mock.insertCalls.length, 1);
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

test('PUT /api/fields/execution-groups/:groupId versions all member fields and GET history returns revisions', async () => {
  await withApiToken(TEST_API_TOKEN, async () => {
    const mock = installQueryMock();
    const app = await buildApp();

    try {
      const updateRes = await app.inject({
        method: 'PUT',
        url: '/api/fields/execution-groups/meta_pack',
        headers: authHeaders(),
        payload: {
          shared_objective: 'Generate revised metadata.',
          shared_must_do: 'Return both fields.\nUse the latest intent.',
          shared_must_not_do: 'Do not add extra keys.\nDo not exceed limits.',
          shared_prompt_template: 'Return revised metadata.',
          leader_model_id: 'gpt-4.1',
          leader_temperature: 0.15,
          leader_max_tokens: 900,
          execution_policy: 'grouped_structured_output'
        }
      });
      assert.equal(updateRes.statusCode, 200);
      const updatedBody = updateRes.json();
      assert.equal(updatedBody.execution_group.shared_objective, 'Generate revised metadata.');
      assert.equal(updatedBody.execution_group.leader_model_id, 'gpt-4.1');

      const currentLeader = mock.rowsForField('L4-301')[0];
      const currentMember = mock.rowsForField('L4-302')[0];
      assert.equal(currentLeader.model_id, 'gpt-4.1');
      assert.equal(currentLeader.temperature, 0.15);
      assert.equal(currentLeader.max_tokens, 900);
      assert.equal(currentLeader.si_decision_rules.execution_group.shared_objective, 'Generate revised metadata.');
      assert.deepEqual(currentMember.si_decision_rules.execution_group.shared_must_do, ['Return both fields.', 'Use the latest intent.']);

      const historyRes = await app.inject({
        method: 'GET',
        url: '/api/fields/execution-groups/meta_pack/history',
        headers: authHeaders()
      });
      assert.equal(historyRes.statusCode, 200);
      const historyBody = historyRes.json();

      assert.equal(historyBody.group_id, 'meta_pack');
      assert.ok(historyBody.history.length >= 2);
      assert.equal(historyBody.history[0].shared_objective, 'Generate revised metadata.');
      assert.equal(historyBody.history[1].shared_objective, 'Generate metadata.');
      assert.equal(historyBody.member_summaries.length, 2);
      assert.ok(historyBody.member_summaries.every((summary) => summary.revision_count >= 2));
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

test('POST /api/fields/execution-groups/:groupId/restore reapplies a historical leader revision', async () => {
  await withApiToken(TEST_API_TOKEN, async () => {
    const mock = installQueryMock();
    const app = await buildApp();

    try {
      await app.inject({
        method: 'PUT',
        url: '/api/fields/execution-groups/meta_pack',
        headers: authHeaders(),
        payload: {
          shared_objective: 'Generate revised metadata.',
          shared_must_do: 'Return both fields.\nUse the latest intent.',
          shared_prompt_template: 'Return revised metadata.',
          leader_model_id: 'gpt-4.1',
          leader_temperature: 0.15,
          leader_max_tokens: 900
        }
      });

      const originalHistoryId = mock.rowsForField('L4-301')[1].id;
      const restoreRes = await app.inject({
        method: 'PUT',
        url: '/api/fields/execution-groups/meta_pack/restore',
        headers: authHeaders(),
        payload: { history_id: originalHistoryId }
      });
      assert.equal(restoreRes.statusCode, 404);

      const restorePostRes = await app.inject({
        method: 'POST',
        url: '/api/fields/execution-groups/meta_pack/restore',
        headers: authHeaders(),
        payload: { history_id: originalHistoryId }
      });
      assert.equal(restorePostRes.statusCode, 200);
      const restoreBody = restorePostRes.json();
      assert.equal(restoreBody.restored_from_history_id, originalHistoryId);
      assert.equal(restoreBody.execution_group.shared_objective, 'Generate metadata.');
      assert.equal(restoreBody.execution_group.leader_model_id, 'gpt-4o');

      const currentLeader = mock.rowsForField('L4-301')[0];
      assert.equal(currentLeader.si_decision_rules.execution_group.shared_objective, 'Generate metadata.');
      assert.equal(currentLeader.model_id, 'gpt-4o');
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

test('PUT /api/fields/:fieldId normalizes list, number, boolean, and JSON contract fields', async () => {
  await withApiToken(TEST_API_TOKEN, async () => {
    const mock = installQueryMock();
    const app = await buildApp();

    try {
      const res = await app.inject({
        method: 'PUT',
        url: '/api/fields/L4-301',
        headers: authHeaders(),
        payload: {
          waterfall_level: '4',
          depends_on: 'L1-001,\nL4-302',
          outputs_to: 'L5-001',
          si_must_do: 'Do one thing.\nDo second thing.',
          si_must_not_do: 'Never drift',
          si_quality_requirements: 'Be concise, Be compliant',
          si_failure_conditions: 'Empty output',
          dp_required_vars: 'keyword,location',
          dp_optional_vars: 'service_type',
          validation_rule_ids: 'rule_slug\nrule_len',
          hard_fail_rule_ids: 'rule_len',
          temperature: '0.3',
          max_tokens: '900',
          top_p: '0.8',
          retry_limit: '4',
          timeout_seconds: '75',
          is_active: 'false',
          si_decision_rules: '{"execution_group":{"group_id":"meta_pack","leader_field_id":"L4-301","member_field_ids":["L4-301","L4-302"],"output_key":"meta_title"}}',
          json_schema: '{"type":"object","properties":{"meta_title":{"type":"string"}}}'
        }
      });
      assert.equal(res.statusCode, 200);

      const current = mock.rowsForField('L4-301')[0];
      assert.deepEqual(current.depends_on, ['L1-001', 'L4-302']);
      assert.deepEqual(current.outputs_to, ['L5-001']);
      assert.deepEqual(current.si_must_do, ['Do one thing.', 'Do second thing.']);
      assert.deepEqual(current.validation_rule_ids, ['rule_slug', 'rule_len']);
      assert.equal(current.temperature, 0.3);
      assert.equal(current.max_tokens, 900);
      assert.equal(current.top_p, 0.8);
      assert.equal(current.retry_limit, 4);
      assert.equal(current.timeout_seconds, 75);
      assert.equal(current.is_active, false);
      assert.equal(current.si_decision_rules.execution_group.group_id, 'meta_pack');
      assert.equal(current.json_schema.type, 'object');
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

test('GET /health succeeds without auth even when WATERFALL_API_TOKEN is unset', async () => {
  await withApiToken(undefined, async () => {
    const app = await buildApp();
    try {
      const res = await app.inject({ method: 'GET', url: '/health' });
      assert.equal(res.statusCode, 200);
      assert.deepEqual(res.json(), { status: 'ok' });
    } finally {
      await app.close();
    }
  });
});

test('non-/health routes fail closed with 503 when WATERFALL_API_TOKEN is unset', async () => {
  await withApiToken(undefined, async () => {
    const mock = installQueryMock();
    const app = await buildApp();
    try {
      const getRes = await app.inject({ method: 'GET', url: '/api/fields/graph' });
      assert.equal(getRes.statusCode, 503);

      const postRes = await app.inject({
        method: 'POST',
        url: '/api/fields/compile',
        payload: { template_key: 'local_service', created_by: 'test-suite' }
      });
      assert.equal(postRes.statusCode, 503);
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

test('non-/health routes return 401 when bearer header is missing or invalid', async () => {
  await withApiToken(TEST_API_TOKEN, async () => {
    const mock = installQueryMock();
    const app = await buildApp();
    try {
      const missingGetRes = await app.inject({ method: 'GET', url: '/api/fields/graph' });
      assert.equal(missingGetRes.statusCode, 401);

      const wrongGetRes = await app.inject({
        method: 'GET',
        url: '/api/fields/graph',
        headers: authHeaders('wrong-token')
      });
      assert.equal(wrongGetRes.statusCode, 401);

      const missingPostRes = await app.inject({
        method: 'POST',
        url: '/api/fields/compile',
        payload: { template_key: 'local_service', created_by: 'test-suite' }
      });
      assert.equal(missingPostRes.statusCode, 401);

      const wrongPostRes = await app.inject({
        method: 'POST',
        url: '/api/fields/compile',
        headers: authHeaders('wrong-token'),
        payload: { template_key: 'local_service', created_by: 'test-suite' }
      });
      assert.equal(wrongPostRes.statusCode, 401);
    } finally {
      await app.close();
      mock.restore();
    }
  });
});

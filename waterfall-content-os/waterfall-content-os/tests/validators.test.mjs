import test from 'node:test';
import assert from 'node:assert/strict';

import { tryParseJsonLenient, validateOutput, wordCount } from '../packages/validators/dist/validators/src/index.js';

test('validator helpers parse JSON and count words correctly', () => {
  assert.equal(wordCount('one two  three'), 3);
  assert.deepEqual(tryParseJsonLenient('```json\n{"intent":"local_service"}\n```'), { intent: 'local_service' });
});

test('validateOutput accepts enum checks against JSON object intent field', () => {
  assert.doesNotThrow(() =>
    validateOutput({ intent: 'local_service', why: 'Local-first commercial query' }, [
      {
        rule_id: 'val_intent_enum',
        rule_name: 'Intent enum',
        rule_type: 'regex_match',
        rule_config_json: { pattern: '^(informational|transactional|commercial|local_service)$' },
        severity: 'error',
        error_message: 'Invalid intent enum value',
        is_active: true
      }
    ])
  );
});

test('validateOutput enforces slug and list rules', () => {
  assert.throws(
    () =>
      validateOutput('Bad Slug Here', [
        {
          rule_id: 'val_slug_pattern',
          rule_name: 'Slug pattern',
          rule_type: 'regex_match',
          rule_config_json: { pattern: '^[a-z0-9]+(?:-[a-z0-9]+)*$' },
          severity: 'error',
          error_message: 'Slug must contain lowercase letters, numbers, and hyphens only',
          is_active: true
        }
      ]),
    /Slug must contain lowercase letters, numbers, and hyphens only/
  );

  assert.throws(
    () =>
      validateOutput('["only one"]', [
        {
          rule_id: 'val_list_min_3',
          rule_name: 'Minimum 3 items',
          rule_type: 'list_min_len',
          rule_config_json: { min: 3 },
          severity: 'error',
          error_message: 'List must contain at least 3 items',
          is_active: true
        }
      ]),
    /List must contain at least 3 items/
  );
});

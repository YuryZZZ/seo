import type { ValidationRuleRow } from '@waterfall/shared-types';

function parseJsonMarkdown(text: string): any {
  const trimmed = text.trim();
  const match = /```(?:json)?\s*([\s\S]*?)```/i.exec(trimmed);
  const candidate = match ? match[1].trim() : trimmed;
  return JSON.parse(candidate);
}

export function normaliseToString(raw: unknown): string {
  if (typeof raw === 'string') return raw;
  try { return JSON.stringify(raw); } catch { return String(raw); }
}

export function tryParseJsonLenient(raw: unknown): any {
  if (raw == null) return raw;
  if (typeof raw === 'object') return raw;
  const s = String(raw).trim();
  if (!s) return s;
  try { return parseJsonMarkdown(s); } catch {}
  try { return JSON.parse(s); } catch {}
  const mObj = s.match(/\{[\s\S]*\}/);
  if (mObj) { try { return JSON.parse(mObj[0]); } catch {} }
  const mArr = s.match(/\[[\s\S]*\]/);
  if (mArr) { try { return JSON.parse(mArr[0]); } catch {} }
  return raw;
}

export function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

export function validateOutput(raw: unknown, rules: ValidationRuleRow[]): void {
  for (const r of rules) {
    if (!r?.is_active) continue;
    const t = String(r.rule_type ?? '').trim().toLowerCase();
    const cfg = r.rule_config_json ?? {};

    const ruleType = (() => {
      if (t === 'word_count') return 'word_count_min';
      if (t === 'json_parse' || t === 'json') return 'json_valid';
      return t;
    })();

    if (ruleType === 'word_count_min') {
      const min = Number(cfg.min ?? 0);
      if (wordCount(normaliseToString(raw)) < min) throw new Error(r.error_message || `Word count < ${min}`);
      continue;
    }
    if (ruleType === 'word_count_range') {
      const min = Number(cfg.min ?? 0);
      const max = Number(cfg.max ?? 999999);
      const wc = wordCount(normaliseToString(raw));
      if (wc < min || wc > max) throw new Error(r.error_message || `Word count not in [${min},${max}]`);
      continue;
    }
    if (ruleType === 'max_length') {
      const max = Number(cfg.max ?? 999999);
      if (normaliseToString(raw).length > max) throw new Error(r.error_message || `Length > ${max}`);
      continue;
    }
    if (ruleType === 'forbidden_terms_absent') {
      const terms: string[] = Array.isArray(cfg.terms) ? cfg.terms : [];
      const s = normaliseToString(raw);
      const found = terms.filter((x) => x && s.includes(x));
      if (found.length) throw new Error(r.error_message || `Forbidden terms: ${found.join(', ')}`);
      continue;
    }
    if (ruleType === 'json_valid') {
      const parsed = tryParseJsonLenient(raw);
      if (typeof raw === 'string' && parsed === raw && (raw.includes('{') || raw.includes('[') || raw.includes('```json'))) {
        throw new Error(r.error_message || 'Output is not valid JSON');
      }
      continue;
    }
    if (ruleType === 'list_min_len') {
      const min = Number(cfg.min ?? 0);
      const parsed = tryParseJsonLenient(raw);
      if (!Array.isArray(parsed) || parsed.length < min) throw new Error(r.error_message || `List length < ${min}`);
      continue;
    }
    if (ruleType === 'regex_match') {
      const pattern = String(cfg.pattern ?? '');
      const flags = String(cfg.flags ?? '');
      const re = new RegExp(pattern, flags);
      const candidate = (() => {
        if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
          const record = raw as Record<string, unknown>;
          if (typeof record.intent === 'string') return record.intent;
          if (typeof record.value === 'string') return record.value;
        }
        return normaliseToString(raw);
      })();
      if (pattern && !re.test(candidate)) throw new Error(r.error_message || `Regex mismatch: ${pattern}`);
      continue;
    }
    if (ruleType === 'required_contains') {
      const contains = String(cfg.contains ?? '');
      const s = normaliseToString(raw);
      if (contains && !s.includes(contains)) throw new Error(r.error_message || `Missing required content: ${contains}`);
      continue;
    }
    if (ruleType === 'custom') continue;
    throw new Error(`Unknown rule_type '${t}' for rule_id=${r.rule_id}`);
  }
}

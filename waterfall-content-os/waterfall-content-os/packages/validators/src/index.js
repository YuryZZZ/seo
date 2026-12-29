import { parseJsonMarkdown } from '@langchain/core/output_parsers';
export function normaliseToString(raw) {
    if (typeof raw === 'string')
        return raw;
    try {
        return JSON.stringify(raw);
    }
    catch {
        return String(raw);
    }
}
export function tryParseJsonLenient(raw) {
    if (raw == null)
        return raw;
    if (typeof raw === 'object')
        return raw;
    const s = String(raw).trim();
    if (!s)
        return s;
    try {
        return parseJsonMarkdown(s);
    }
    catch { }
    try {
        return JSON.parse(s);
    }
    catch { }
    const mObj = s.match(/\{[\s\S]*\}/);
    if (mObj) {
        try {
            return JSON.parse(mObj[0]);
        }
        catch { }
    }
    const mArr = s.match(/\[[\s\S]*\]/);
    if (mArr) {
        try {
            return JSON.parse(mArr[0]);
        }
        catch { }
    }
    return raw;
}
export function wordCount(text) {
    return text.trim().split(/\s+/).filter(Boolean).length;
}
export function validateOutput(raw, rules) {
    for (const r of rules) {
        if (!r?.is_active)
            continue;
        const t = String(r.rule_type ?? '').trim().toLowerCase();
        const cfg = r.rule_config_json ?? {};
        const ruleType = (() => {
            if (t === 'word_count')
                return 'word_count_min';
            if (t === 'json_parse' || t === 'json')
                return 'json_valid';
            return t;
        })();
        if (ruleType === 'word_count_min') {
            const min = Number(cfg.min ?? 0);
            if (wordCount(normaliseToString(raw)) < min)
                throw new Error(r.error_message || `Word count < ${min}`);
            continue;
        }
        if (ruleType === 'word_count_range') {
            const min = Number(cfg.min ?? 0);
            const max = Number(cfg.max ?? 999999);
            const wc = wordCount(normaliseToString(raw));
            if (wc < min || wc > max)
                throw new Error(r.error_message || `Word count not in [${min},${max}]`);
            continue;
        }
        if (ruleType === 'max_length') {
            const max = Number(cfg.max ?? 999999);
            if (normaliseToString(raw).length > max)
                throw new Error(r.error_message || `Length > ${max}`);
            continue;
        }
        if (ruleType === 'forbidden_terms_absent') {
            const terms = Array.isArray(cfg.terms) ? cfg.terms : [];
            const s = normaliseToString(raw);
            const found = terms.filter((x) => x && s.includes(x));
            if (found.length)
                throw new Error(r.error_message || `Forbidden terms: ${found.join(', ')}`);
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
            if (!Array.isArray(parsed) || parsed.length < min)
                throw new Error(r.error_message || `List length < ${min}`);
            continue;
        }
        if (ruleType === 'regex_match') {
            const pattern = String(cfg.pattern ?? '');
            const flags = String(cfg.flags ?? '');
            const re = new RegExp(pattern, flags);
            if (pattern && !re.test(normaliseToString(raw)))
                throw new Error(r.error_message || `Regex mismatch: ${pattern}`);
            continue;
        }
        if (ruleType === 'required_contains') {
            const contains = String(cfg.contains ?? '');
            const s = normaliseToString(raw);
            if (contains && !s.includes(contains))
                throw new Error(r.error_message || `Missing required content: ${contains}`);
            continue;
        }
        if (ruleType === 'custom')
            continue;
        throw new Error(`Unknown rule_type '${t}' for rule_id=${r.rule_id}`);
    }
}

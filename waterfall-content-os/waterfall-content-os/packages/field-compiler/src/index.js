export class FieldCompiler {
    static parseJsonList(input) {
        if (!input)
            return [];
        if (Array.isArray(input))
            return input.map(String);
        if (typeof input === 'string') {
            try {
                const parsed = JSON.parse(input);
                return Array.isArray(parsed) ? parsed.map(String) : [];
            }
            catch {
                return input.split(/[;,]/).map((s) => s.trim()).filter(Boolean);
            }
        }
        return [];
    }
    static compileFields(rawRows) {
        return rawRows.map((row) => ({
            ...row,
            depends_on: this.parseJsonList(row.depends_on),
            outputs_to: this.parseJsonList(row.outputs_to),
            validation_rule_ids: this.parseJsonList(row.validation_rule_ids),
            hard_fail_rule_ids: this.parseJsonList(row.hard_fail_rule_ids),
            dp_required_vars: this.parseJsonList(row.dp_required_vars),
            dp_optional_vars: this.parseJsonList(row.dp_optional_vars),
            si_must_do: this.parseJsonList(row.si_must_do),
            si_must_not_do: this.parseJsonList(row.si_must_not_do),
            is_active: row.is_active === false ? false : true,
            temperature: row.temperature == null ? 0.7 : Number(row.temperature),
            max_tokens: row.max_tokens == null ? 2000 : Number(row.max_tokens)
        }));
    }
    static getExecutionOrder(fields) {
        const inDegree = new Map();
        const graph = new Map();
        fields.forEach((f) => {
            inDegree.set(f.field_id, 0);
            graph.set(f.field_id, []);
        });
        fields.forEach((f) => {
            (f.depends_on || []).forEach((depId) => {
                if (!graph.has(depId)) {
                    console.warn(`Missing dependency: ${depId} required by ${f.field_id}`);
                    return;
                }
                graph.get(depId).push(f.field_id);
                inDegree.set(f.field_id, (inDegree.get(f.field_id) || 0) + 1);
            });
        });
        const queue = fields.filter((f) => inDegree.get(f.field_id) === 0).map((f) => f.field_id);
        const order = [];
        while (queue.length > 0) {
            const u = queue.shift();
            order.push(u);
            (graph.get(u) || []).forEach((v) => {
                const newDegree = (inDegree.get(v) || 0) - 1;
                inDegree.set(v, newDegree);
                if (newDegree === 0)
                    queue.push(v);
            });
        }
        if (order.length !== fields.length) {
            const missing = fields.map((f) => f.field_id).filter((id) => !order.includes(id));
            throw new Error(`Dependency cycle detected: ${missing.join(', ')}`);
        }
        return order;
    }
}

import type { FieldDefinition } from '@waterfall/shared-types';

export type ExecutionGroupSummary = {
  group_id: string;
  leader_field_id: string;
  member_field_ids: string[];
  output_keys: string[];
  field_count: number;
};

export type ExecutionGraphNode = {
  id: string;
  label: string;
  type: 'field' | 'execution_group';
  leader_field_id?: string;
  waterfall_level?: number;
  model_id?: string | null;
  execution_group_id?: string;
  execution_policy?: string;
  sequence_index?: number;
};

export type ExecutionGraphEdge = {
  id: string;
  source: string;
  target: string;
  type: 'depends_on' | 'execution_group_member';
};

export class FieldCompiler {
  static getExecutionGroup(field: FieldDefinition) {
    const raw = field?.si_decision_rules?.execution_group;
    if (!raw || typeof raw !== 'object') return null;
    if (!raw.group_id || !Array.isArray(raw.member_field_ids) || !raw.output_key) return null;
    return raw as {
      group_id: string;
      leader_field_id: string;
      member_field_ids: string[];
      output_key: string;
    };
  }

  static parseJsonList(input: any): string[] {
    if (!input) return [];
    if (Array.isArray(input)) return input.map(String);
    if (typeof input === 'string') {
      try {
        const parsed = JSON.parse(input);
        return Array.isArray(parsed) ? parsed.map(String) : [];
      } catch {
        return input.split(/[;,]/).map((s) => s.trim()).filter(Boolean);
      }
    }
    return [];
  }

  static compileFields(rawRows: any[]): FieldDefinition[] {
    return rawRows.map((row) => {
      const systemInstruction = row.system_instruction || {};
      const executionConfig = row.execution_config || {};
      return {
        ...row,
        depends_on: this.parseJsonList(row.depends_on),
        outputs_to: this.parseJsonList(row.outputs_to),
        validation_rule_ids: this.parseJsonList(row.validation_rule_ids),
        hard_fail_rule_ids: this.parseJsonList(row.hard_fail_rule_ids),
        dp_template: row.dp_template ?? row.dynamic_prompt ?? '',
        dp_required_vars: this.parseJsonList(row.dp_required_vars),
        dp_optional_vars: this.parseJsonList(row.dp_optional_vars),
        si_objective: row.si_objective ?? systemInstruction.objective ?? '',
        si_must_do: this.parseJsonList(row.si_must_do ?? systemInstruction.must_do),
        si_must_not_do: this.parseJsonList(row.si_must_not_do ?? systemInstruction.must_not_do),
        si_decision_rules: row.si_decision_rules ?? systemInstruction.decision_rules ?? {},
        si_quality_requirements: this.parseJsonList(row.si_quality_requirements ?? systemInstruction.quality_requirements),
        si_failure_conditions: this.parseJsonList(row.si_failure_conditions ?? systemInstruction.failure_conditions),
        provider_id: row.provider_id ?? executionConfig.provider_id ?? null,
        model_id: row.model_id ?? executionConfig.model_id ?? null,
        modality: row.modality ?? executionConfig.modality ?? 'text',
        temperature: row.temperature == null ? Number(executionConfig.temperature ?? 0.7) : Number(row.temperature),
        max_tokens: row.max_tokens == null ? Number(executionConfig.max_tokens ?? 2000) : Number(row.max_tokens),
        is_active: row.is_active === false ? false : true
      };
    });
  }

  static selectFields(fields: FieldDefinition[], requestedFieldIds: string[]): FieldDefinition[] {
    if (!requestedFieldIds.length) return fields;

    const byId = new Map(fields.map((field) => [field.field_id, field]));
    const included = new Set<string>();
    const visit = (fieldId: string) => {
      if (included.has(fieldId)) return;
      const field = byId.get(fieldId);
      if (!field) {
        console.warn(`Requested field missing from library: ${fieldId}`);
        return;
      }
      included.add(fieldId);
      (field.depends_on || []).forEach((depId) => visit(depId));
    };

    requestedFieldIds.forEach((fieldId) => visit(fieldId));
    return fields.filter((field) => included.has(field.field_id));
  }

  static getExecutionOrder(fields: FieldDefinition[]): string[] {
    const inDegree = new Map<string, number>();
    const graph = new Map<string, string[]>();
    fields.forEach((f) => {
      inDegree.set(f.field_id, 0);
      graph.set(f.field_id, []);
    });
    fields.forEach((f) => {
      (f.depends_on || []).forEach((depId: string) => {
        if (!graph.has(depId)) {
          console.warn(`Missing dependency: ${depId} required by ${f.field_id}`);
          return;
        }
        graph.get(depId)!.push(f.field_id);
        inDegree.set(f.field_id, (inDegree.get(f.field_id) || 0) + 1);
      });
    });
    const queue = fields.filter((f) => inDegree.get(f.field_id) === 0).map((f) => f.field_id);
    const order: string[] = [];
    while (queue.length > 0) {
      const u = queue.shift()!;
      order.push(u);
      (graph.get(u) || []).forEach((v) => {
        const newDegree = (inDegree.get(v) || 0) - 1;
        inDegree.set(v, newDegree);
        if (newDegree === 0) queue.push(v);
      });
    }
    if (order.length !== fields.length) {
      const missing = fields.map((f) => f.field_id).filter((id) => !order.includes(id));
      throw new Error(`Dependency cycle detected: ${missing.join(', ')}`);
    }
    return order;
  }

  static getExecutionGroups(fields: FieldDefinition[]): ExecutionGroupSummary[] {
    const groups = new Map<string, ExecutionGroupSummary>();
    for (const field of fields) {
      const group = this.getExecutionGroup(field);
      if (!group) continue;
      const existing = groups.get(group.group_id);
      if (!existing) {
        groups.set(group.group_id, {
          group_id: group.group_id,
          leader_field_id: group.leader_field_id,
          member_field_ids: [...new Set(group.member_field_ids)],
          output_keys: [group.output_key],
          field_count: new Set(group.member_field_ids).size
        });
        continue;
      }
      existing.member_field_ids = [...new Set([...existing.member_field_ids, ...group.member_field_ids])];
      existing.output_keys = [...new Set([...existing.output_keys, group.output_key])];
      existing.field_count = existing.member_field_ids.length;
    }
    return Array.from(groups.values()).sort((a, b) => a.group_id.localeCompare(b.group_id));
  }

  static buildExecutionGraph(fields: FieldDefinition[]) {
    const order = this.getExecutionOrder(fields);
    const orderIndex = new Map(order.map((fieldId, index) => [fieldId, index]));
    const executionGroups = this.getExecutionGroups(fields);

    const nodes: ExecutionGraphNode[] = fields.map((field) => {
      const executionGroup = this.getExecutionGroup(field);
      return {
        id: field.field_id,
        label: field.field_name || field.field_id,
        type: 'field',
        waterfall_level: field.waterfall_level,
        model_id: field.model_id || null,
        execution_group_id: executionGroup?.group_id,
        execution_policy: field.execution_policy,
        sequence_index: orderIndex.get(field.field_id) ?? -1
      };
    });

    const edges: ExecutionGraphEdge[] = fields.flatMap((field) =>
      (field.depends_on || []).map((dep) => ({
        id: `${dep}->${field.field_id}`,
        source: dep,
        target: field.field_id,
        type: 'depends_on' as const
      }))
    );

    const groupNodes: ExecutionGraphNode[] = executionGroups.map((group) => ({
      id: `group:${group.group_id}`,
      label: group.group_id,
      type: 'execution_group',
      leader_field_id: group.leader_field_id
    }));

    const groupEdges: ExecutionGraphEdge[] = executionGroups.flatMap((group) =>
      group.member_field_ids.map((memberId) => ({
        id: `group:${group.group_id}->${memberId}`,
        source: `group:${group.group_id}`,
        target: memberId,
        type: 'execution_group_member' as const
      }))
    );

    return {
      nodes: [...nodes, ...groupNodes],
      edges: [...edges, ...groupEdges],
      order,
      execution_groups: executionGroups
    };
  }
}

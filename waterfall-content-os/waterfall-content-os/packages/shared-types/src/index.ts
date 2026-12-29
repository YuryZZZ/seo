export type Modality = 'text' | 'image' | 'video' | 'audio' | 'data';
export type OutputType = 'string' | 'json' | 'list' | 'html' | 'markdown' | 'url' | 'binary' | 'text';

export interface ValidationRuleRow {
  rule_id: string;
  rule_name: string;
  rule_type: string;
  rule_config_json: any;
  severity: 'hard_fail' | 'error' | 'warning' | 'info';
  error_message: string;
  is_active: boolean;
}

export interface FieldDefinition {
  field_id: string;
  version_hash?: string | null;
  field_name: string;
  section: string;
  field_mode: string;
  waterfall_level: number;
  depends_on: string[];
  outputs_to?: string[];
  execution_policy?: string;
  provider_id?: string | null;
  model_id?: string | null;
  modality?: Modality;
  temperature?: number | null;
  max_tokens?: number | null;
  retry_limit?: number | null;
  si_objective?: string | null;
  si_must_do?: string[] | any;
  si_must_not_do?: string[] | any;
  si_decision_rules?: any;
  si_quality_requirements?: string[] | any;
  si_failure_conditions?: string[] | any;
  dp_template?: string | null;
  dp_required_vars?: string[] | any;
  dp_optional_vars?: string[] | any;
  validation_rule_ids?: string[] | any;
  hard_fail_rule_ids?: string[] | any;
  output_type?: OutputType;
  json_schema?: any;
  is_active?: boolean;
}

export interface JobInputPayload {
  content_type?: string;
  keyword?: string;
  location?: string;
  service_data_json?: unknown;
  persona_bio?: string;
  audience_profile?: string;
  brand_voice?: string;
  [key: string]: unknown;
}

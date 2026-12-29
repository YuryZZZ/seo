import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';

type RegistryConfig = {
  table: string;
  orderBy: string;
  allowedColumns: string[];
};

const REGISTRIES: Record<string, RegistryConfig> = {
  providers: {
    table: 'provider_registry',
    orderBy: 'id',
    allowedColumns: ['id', 'display_name', 'api_base_url', 'auth_type', 'is_active', 'rate_limit_rpm']
  },
  models: {
    table: 'model_registry',
    orderBy: 'modality, id',
    allowedColumns: ['id', 'provider_id', 'display_name', 'modality', 'context_window', 'max_output_tokens', 'is_deprecated', 'eol_date', 'is_allowed', 'cost_per_1k_input', 'cost_per_1k_output', 'capabilities']
  },
  validationRules: {
    table: 'validation_rules_registry',
    orderBy: 'rule_name',
    allowedColumns: ['rule_id', 'rule_name', 'rule_type', 'rule_config_json', 'severity', 'error_message', 'is_active']
  },
  contentTypes: {
    table: 'content_type_templates',
    orderBy: 'template_key',
    allowedColumns: ['template_key', 'template_name', 'description', 'entity_type', 'default_runtime_context', 'default_field_ids', 'compile_config_json', 'is_active']
  },
  mediaImageProfiles: {
    table: 'media_image_profiles',
    orderBy: 'profile_name',
    allowedColumns: ['profile_name', 'model_id', 'size', 'quality', 'output_format', 'output_compression', 'background', 'subject_template', 'scenario', 'composition_rules', 'camera_specs', 'style_preset', 'negative_prompt', 'constraints', 'is_active']
  },
  mediaVideoProfiles: {
    table: 'media_video_profiles',
    orderBy: 'profile_name',
    allowedColumns: ['profile_name', 'model_id', 'duration_seconds', 'aspect_ratio', 'resolution', 'prompt_template', 'input_reference_image_url', 'cinematic_rules', 'webhook_url', 'poll_interval_seconds', 'is_active']
  }
};

async function listRows(config: RegistryConfig) {
  const { rows } = await pool.query(`SELECT * FROM ${config.table} ORDER BY ${config.orderBy}`);
  return rows;
}

async function createRow(config: RegistryConfig, body: Record<string, any>) {
  const keys = Object.keys(body).filter((key) => config.allowedColumns.includes(key));
  if (!keys.length) {
    throw new Error(`No valid columns supplied for ${config.table}`);
  }
  const placeholders = keys.map((_, index) => `$${index + 1}`).join(', ');
  const values = keys.map((key) => body[key]);
  const { rows } = await pool.query(
    `INSERT INTO ${config.table} (${keys.join(', ')}) VALUES (${placeholders}) RETURNING *`,
    values
  );
  return rows[0];
}

async function updateRow(config: RegistryConfig, idField: string, idValue: string, body: Record<string, any>) {
  const keys = Object.keys(body).filter((key) => config.allowedColumns.includes(key) && key !== idField);
  if (!keys.length) {
    return null;
  }
  const assignments = keys.map((key, index) => `${key} = $${index + 1}`).join(', ');
  const values = keys.map((key) => body[key]);
  values.push(idValue);
  const { rows } = await pool.query(
    `UPDATE ${config.table} SET ${assignments}${config.table === 'content_type_templates' ? ', updated_at = now()' : ''} WHERE ${idField} = $${values.length} RETURNING *`,
    values
  );
  return rows[0] ?? null;
}

export async function registryRoutes(app: FastifyInstance) {
  app.get('/providers', async () => listRows(REGISTRIES.providers));
  app.post('/providers', async (req) => createRow(REGISTRIES.providers, req.body as Record<string, any>));
  app.put('/providers/:providerId', async (req) => updateRow(REGISTRIES.providers, 'id', (req.params as { providerId: string }).providerId, req.body as Record<string, any>));

  app.get('/models', async () => listRows(REGISTRIES.models));
  app.post('/models', async (req) => createRow(REGISTRIES.models, req.body as Record<string, any>));
  app.put('/models/:modelId', async (req) => updateRow(REGISTRIES.models, 'id', (req.params as { modelId: string }).modelId, req.body as Record<string, any>));

  app.get('/validation-rules', async () => listRows(REGISTRIES.validationRules));
  app.post('/validation-rules', async (req) => createRow(REGISTRIES.validationRules, req.body as Record<string, any>));
  app.put('/validation-rules/:ruleId', async (req) => updateRow(REGISTRIES.validationRules, 'rule_id', (req.params as { ruleId: string }).ruleId, req.body as Record<string, any>));

  app.get('/content-types', async () => listRows(REGISTRIES.contentTypes));
  app.post('/content-types', async (req) => createRow(REGISTRIES.contentTypes, req.body as Record<string, any>));
  app.put('/content-types/:templateKey', async (req) => updateRow(REGISTRIES.contentTypes, 'template_key', (req.params as { templateKey: string }).templateKey, req.body as Record<string, any>));

  app.get('/media-image-profiles', async () => listRows(REGISTRIES.mediaImageProfiles));
  app.post('/media-image-profiles', async (req) => createRow(REGISTRIES.mediaImageProfiles, req.body as Record<string, any>));
  app.put('/media-image-profiles/:profileName', async (req) => updateRow(REGISTRIES.mediaImageProfiles, 'profile_name', (req.params as { profileName: string }).profileName, req.body as Record<string, any>));

  app.get('/media-video-profiles', async () => listRows(REGISTRIES.mediaVideoProfiles));
  app.post('/media-video-profiles', async (req) => createRow(REGISTRIES.mediaVideoProfiles, req.body as Record<string, any>));
  app.put('/media-video-profiles/:profileName', async (req) => updateRow(REGISTRIES.mediaVideoProfiles, 'profile_name', (req.params as { profileName: string }).profileName, req.body as Record<string, any>));
}

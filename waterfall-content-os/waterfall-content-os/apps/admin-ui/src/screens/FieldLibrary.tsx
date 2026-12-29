import { useEffect, useMemo, useState } from 'react';
import { AgGridReact } from 'ag-grid-react';
import 'ag-grid-community/styles/ag-grid.css';
import 'ag-grid-community/styles/ag-theme-alpine.css';
import { getJson, postJson, putJson } from '../services/api';

function parseListInput(value: unknown) {
  if (Array.isArray(value)) return value.map(String).map((entry) => entry.trim()).filter(Boolean);
  if (!value) return [];
  return String(value)
    .split(/\r?\n|,/)
    .map((entry) => entry.trim())
    .filter(Boolean);
}

function parseJsonInput(value: unknown) {
  if (value === null || value === undefined || value === '') return null;
  if (typeof value === 'object') return value;
  try {
    return JSON.parse(String(value));
  } catch {
    return value;
  }
}

function formatValue(value: unknown) {
  if (Array.isArray(value)) return value.join(', ');
  if (value && typeof value === 'object') return JSON.stringify(value, null, 2);
  return value;
}

function normalizeRowForSave(row: Record<string, any>) {
  return {
    ...row,
    depends_on: parseListInput(row.depends_on),
    outputs_to: parseListInput(row.outputs_to),
    si_must_do: parseListInput(row.si_must_do),
    si_must_not_do: parseListInput(row.si_must_not_do),
    si_quality_requirements: parseListInput(row.si_quality_requirements),
    si_failure_conditions: parseListInput(row.si_failure_conditions),
    dp_required_vars: parseListInput(row.dp_required_vars),
    dp_optional_vars: parseListInput(row.dp_optional_vars),
    validation_rule_ids: parseListInput(row.validation_rule_ids),
    hard_fail_rule_ids: parseListInput(row.hard_fail_rule_ids),
    si_decision_rules: parseJsonInput(row.si_decision_rules) ?? {},
    json_schema: parseJsonInput(row.json_schema),
    waterfall_level: row.waterfall_level === '' ? null : Number(row.waterfall_level),
    temperature: row.temperature === '' ? null : Number(row.temperature),
    max_tokens: row.max_tokens === '' ? null : Number(row.max_tokens),
    top_p: row.top_p === '' ? null : Number(row.top_p),
    retry_limit: row.retry_limit === '' ? null : Number(row.retry_limit),
    timeout_seconds: row.timeout_seconds === '' ? null : Number(row.timeout_seconds),
    is_active: typeof row.is_active === 'boolean' ? row.is_active : String(row.is_active).toLowerCase() === 'true'
  };
}

export default function FieldLibraryScreen() {
  const [rows, setRows] = useState<any[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [providers, setProviders] = useState<string[]>([]);
  const [mediaProfiles, setMediaProfiles] = useState<string[]>([]);
  const [validationRules, setValidationRules] = useState<string[]>([]);
  const [selectedFieldId, setSelectedFieldId] = useState<string>('');
  const [history, setHistory] = useState<any[]>([]);

  async function refreshRows() {
    const nextRows = await getJson('/api/fields');
    setRows(nextRows);
    if (!selectedFieldId && nextRows[0]?.field_id) {
      setSelectedFieldId(nextRows[0].field_id);
    }
  }

  useEffect(() => {
    refreshRows().catch(console.error);
    getJson('/api/registries/models').then((data) => setModels(data.map((m: any) => m.id || m.model_id))).catch(console.error);
    getJson('/api/registries/providers').then((data) => setProviders(data.map((p: any) => p.id || p.provider_id))).catch(console.error);
    getJson('/api/registries/media-profiles').then((data) => setMediaProfiles(data.map((p: any) => p.id || p.profile_id))).catch(console.error);
    getJson('/api/registries/validation-rules').then((data) => setValidationRules(data.map((r: any) => r.rule_id))).catch(console.error);
  }, []);

  useEffect(() => {
    if (!selectedFieldId) {
      setHistory([]);
      return;
    }
    getJson(`/api/fields/${selectedFieldId}/history`).then(setHistory).catch(console.error);
  }, [selectedFieldId]);

  const largeTextEditor = { component: 'agLargeTextCellEditor', params: { rows: 8, cols: 40 } };

  const columnDefs = useMemo(() => [
    { field: 'field_id', headerName: 'ID', editable: false, pinned: 'left', width: 120 },
    { field: 'field_name', headerName: 'Name', editable: true, width: 180 },
    { field: 'section', headerName: 'Section', editable: true, width: 130 },
    { field: 'waterfall_level', headerName: 'Level', editable: true, width: 90 },
    { field: 'field_mode', headerName: 'Mode', editable: true, width: 120 },
    { field: 'execution_policy', headerName: 'Execution Policy', editable: true, width: 190 },
    { field: 'provider_id', headerName: 'Provider', editable: true, width: 150, cellEditor: 'agSelectCellEditor', cellEditorParams: { values: providers } },
    { field: 'model_id', headerName: 'Model', editable: true, width: 180, cellEditor: 'agSelectCellEditor', cellEditorParams: { values: models } },
    { field: 'modality', headerName: 'Modality', editable: true, width: 120 },
    { field: 'output_type', headerName: 'Output Type', editable: true, width: 130 },
    { field: 'temperature', headerName: 'Temp', editable: true, width: 90 },
    { field: 'max_tokens', headerName: 'Max Tokens', editable: true, width: 120 },
    { field: 'top_p', headerName: 'Top P', editable: true, width: 90 },
    { field: 'retry_limit', headerName: 'Retry', editable: true, width: 90 },
    { field: 'timeout_seconds', headerName: 'Timeout', editable: true, width: 100 },
    { field: 'media_profile_id', headerName: 'Media Profile', editable: true, width: 150, cellEditor: 'agSelectCellEditor', cellEditorParams: { values: mediaProfiles } },
    { field: 'depends_on', headerName: 'Depends On', editable: true, width: 220, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'outputs_to', headerName: 'Outputs To', editable: true, width: 220, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'validation_rule_ids', headerName: 'Validation Rules', editable: true, width: 220, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value), headerTooltip: validationRules.join(', ') },
    { field: 'hard_fail_rule_ids', headerName: 'Hard Fail Rules', editable: true, width: 220, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value), headerTooltip: validationRules.join(', ') },
    { field: 'si_objective', headerName: 'System Objective', editable: true, width: 260, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params },
    { field: 'si_must_do', headerName: 'System Must Do', editable: true, width: 240, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'si_must_not_do', headerName: 'System Must Not Do', editable: true, width: 240, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'si_quality_requirements', headerName: 'Quality Requirements', editable: true, width: 240, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'si_failure_conditions', headerName: 'Failure Conditions', editable: true, width: 240, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'si_decision_rules', headerName: 'Decision Rules', editable: true, width: 280, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'dp_template', headerName: 'Dynamic Prompt', editable: true, width: 340, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params },
    { field: 'dp_required_vars', headerName: 'Required Vars', editable: true, width: 220, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'dp_optional_vars', headerName: 'Optional Vars', editable: true, width: 220, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'dp_empty_value_behavior', headerName: 'Empty Value Behavior', editable: true, width: 180 },
    { field: 'json_schema', headerName: 'JSON Schema', editable: true, width: 280, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params, valueFormatter: (p: any) => formatValue(p.value) },
    { field: 'notes', headerName: 'Notes', editable: true, width: 240, cellEditor: 'agLargeTextCellEditor', cellEditorParams: largeTextEditor.params },
    { field: 'is_active', headerName: 'Active', editable: true, width: 90, cellEditor: 'agSelectCellEditor', cellEditorParams: { values: [true, false] } }
  ], [mediaProfiles, models, providers, validationRules]);

  const selectedField = useMemo(
    () => rows.find((row) => row.field_id === selectedFieldId) ?? null,
    [rows, selectedFieldId]
  );
  const levelCounts = useMemo(() => {
    const counts = new Map<number, number>();
    rows.forEach((row) => counts.set(Number(row.waterfall_level || 0), (counts.get(Number(row.waterfall_level || 0)) || 0) + 1));
    return Array.from(counts.entries()).sort((a, b) => a[0] - b[0]);
  }, [rows]);

  async function onCellValueChanged(event: any) {
    const payload = normalizeRowForSave(event.data);
    const response = await putJson(`/api/fields/${payload.field_id}`, payload);
    if (response?.field) {
      setRows((current) => current.map((row) => (row.field_id === payload.field_id ? response.field : row)));
    }
  }

  async function cloneSelectedField() {
    if (!selectedField) return;
    const newFieldId = `${selectedField.field_id}-variant-${Date.now()}`;
    await postJson(`/api/fields/${selectedField.field_id}/clone`, { new_field_id: newFieldId });
    await refreshRows();
    setSelectedFieldId(newFieldId);
  }

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1fr 320px', height: 'calc(100vh - 60px)' }}>
      <div className="ag-theme-alpine" style={{ height: '100%', width: '100%' }}>
        <AgGridReact
          rowData={rows}
          columnDefs={columnDefs}
          onCellValueChanged={onCellValueChanged}
          onRowClicked={(event) => setSelectedFieldId(event.data.field_id)}
          defaultColDef={{ resizable: true, sortable: true, filter: true }}
        />
      </div>
      <aside style={{ borderLeft: '1px solid #d6dde6', padding: 16, overflow: 'auto', background: '#fbfcfe' }}>
        <h3 style={{ marginTop: 0 }}>Field Control</h3>
        <div style={{ display: 'grid', gap: 8, marginBottom: 16 }}>
          <div><strong>Total Fields:</strong> {rows.length}</div>
          {levelCounts.map(([level, count]) => (
            <div key={level}><strong>L{level}:</strong> {count}</div>
          ))}
        </div>
        {selectedField && (
          <section style={{ display: 'grid', gap: 10 }}>
            <div><strong>Selected:</strong> {selectedField.field_id}</div>
            <div><strong>Name:</strong> {selectedField.field_name}</div>
            <div><strong>Execution:</strong> {selectedField.execution_policy}</div>
            <div><strong>Model:</strong> {selectedField.model_id || '-'}</div>
            <div><strong>Validation:</strong> {formatValue(selectedField.validation_rule_ids) || '-'}</div>
            <button onClick={cloneSelectedField}>Create Variant Clone</button>
            <h4 style={{ marginBottom: 0 }}>Revision History</h4>
            {history.slice(0, 8).map((entry) => (
              <div key={entry.id} style={{ border: '1px solid #dde3ea', borderRadius: 8, padding: 10, background: '#ffffff' }}>
                <div><strong>{entry.id}</strong></div>
                <div>Valid From: {String(entry.valid_from)}</div>
                <div>Model: {entry.model_id || '-'}</div>
                <div>Active: {String(entry.valid_to == null)}</div>
              </div>
            ))}
          </section>
        )}
      </aside>
    </div>
  );
}

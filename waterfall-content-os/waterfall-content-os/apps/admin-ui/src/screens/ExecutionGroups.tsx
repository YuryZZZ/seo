import { useEffect, useMemo, useState } from 'react';
import { getJson, putJson } from '../services/api';

function textAreaValue(value: string[] | null | undefined) {
  return Array.isArray(value) ? value.join('\n') : '';
}

export default function ExecutionGroupsScreen() {
  const [groups, setGroups] = useState<any[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<string>('');
  const [form, setForm] = useState<Record<string, any>>({});
  const [history, setHistory] = useState<any[]>([]);
  const [historyCompareIndex, setHistoryCompareIndex] = useState<number>(0);
  const [saving, setSaving] = useState(false);

  async function refresh(preferredGroupId?: string) {
    const data = await getJson('/api/fields/execution-groups');
    setGroups(data);
    const nextId = preferredGroupId || selectedGroupId || data[0]?.group_id || '';
    setSelectedGroupId(nextId);
    const selected = data.find((group: any) => group.group_id === nextId) || data[0] || null;
    setForm(selected ? {
      shared_objective: selected.shared_objective || '',
      shared_must_do: textAreaValue(selected.shared_must_do),
      shared_must_not_do: textAreaValue(selected.shared_must_not_do),
      shared_prompt_template: selected.shared_prompt_template || '',
      leader_model_id: selected.leader_model_id || '',
      leader_temperature: selected.leader_temperature ?? '',
      leader_max_tokens: selected.leader_max_tokens ?? '',
      execution_policy: 'grouped_structured_output'
    } : {});
    if (selected) {
      const historyData = await getJson(`/api/fields/execution-groups/${selected.group_id}/history`);
      setHistory(historyData.history || []);
      setHistoryCompareIndex(0);
    } else {
      setHistory([]);
    }
  }

  useEffect(() => {
    refresh().catch(console.error);
  }, []);

  const selected = useMemo(
    () => groups.find((group) => group.group_id === selectedGroupId) || null,
    [groups, selectedGroupId]
  );

  useEffect(() => {
    if (!selected) return;
    setForm({
      shared_objective: selected.shared_objective || '',
      shared_must_do: textAreaValue(selected.shared_must_do),
      shared_must_not_do: textAreaValue(selected.shared_must_not_do),
      shared_prompt_template: selected.shared_prompt_template || '',
      leader_model_id: selected.leader_model_id || '',
      leader_temperature: selected.leader_temperature ?? '',
      leader_max_tokens: selected.leader_max_tokens ?? '',
      execution_policy: 'grouped_structured_output'
    });
    getJson(`/api/fields/execution-groups/${selected.group_id}/history`)
      .then((data) => {
        setHistory(data.history || []);
        setHistoryCompareIndex(0);
      })
      .catch(console.error);
  }, [selected]);

  const compareCurrent = history[historyCompareIndex] || null;
  const comparePrevious = history[historyCompareIndex + 1] || null;
  const diffRows = useMemo(() => {
    if (!compareCurrent) return [];
    const keys = ['shared_objective', 'shared_must_do', 'shared_must_not_do', 'shared_prompt_template', 'model_id', 'temperature', 'max_tokens', 'execution_policy'];
    return keys
      .map((key) => {
        const currentValue = JSON.stringify(compareCurrent[key] ?? null);
        const previousValue = JSON.stringify(comparePrevious?.[key] ?? null);
        return { key, currentValue, previousValue, changed: currentValue !== previousValue };
      })
      .filter((row) => row.changed || !comparePrevious);
  }, [compareCurrent, comparePrevious]);

  async function save() {
    if (!selected) return;
    setSaving(true);
    try {
      await putJson(`/api/fields/execution-groups/${selected.group_id}`, {
        shared_objective: form.shared_objective,
        shared_must_do: form.shared_must_do,
        shared_must_not_do: form.shared_must_not_do,
        shared_prompt_template: form.shared_prompt_template,
        leader_model_id: form.leader_model_id,
        leader_temperature: form.leader_temperature,
        leader_max_tokens: form.leader_max_tokens,
        execution_policy: form.execution_policy
      });
      await refresh(selected.group_id);
    } finally {
      setSaving(false);
    }
  }

  async function restoreFromHistory() {
    if (!selected || !compareCurrent?.id) return;
    setSaving(true);
    try {
      await putJson(`/api/fields/execution-groups/${selected.group_id}/restore`, {
        history_id: compareCurrent.id
      });
      await refresh(selected.group_id);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '360px 1fr', gap: 16, padding: 16, height: 'calc(100vh - 60px)', boxSizing: 'border-box' }}>
      <aside style={{ overflow: 'auto', borderRight: '1px solid #ddd', paddingRight: 16 }}>
        <h2>Execution Packs</h2>
        <div style={{ display: 'grid', gap: 8 }}>
          {groups.map((group) => (
            <button
              key={group.group_id}
              onClick={() => setSelectedGroupId(group.group_id)}
              style={{
                textAlign: 'left',
                border: group.group_id === selectedGroupId ? '2px solid #1d4d7a' : '1px solid #ccc',
                borderRadius: 8,
                padding: 12,
                background: group.group_id === selectedGroupId ? '#eef6ff' : '#fff'
              }}
            >
              <div><strong>{group.group_id}</strong></div>
              <div>Leader: {group.leader_field_name}</div>
              <div>Fields: {group.field_count}</div>
            </button>
          ))}
        </div>
      </aside>
      <main style={{ overflow: 'auto', display: 'grid', gap: 16 }}>
        {selected ? (
          <>
            <section style={{ display: 'grid', gap: 8 }}>
              <h2>{selected.group_id}</h2>
              <div><strong>Leader Field:</strong> {selected.leader_field_id}</div>
              <div><strong>Members:</strong> {selected.member_field_ids.join(', ')}</div>
              <div><strong>Output Keys:</strong> {selected.output_keys.join(', ')}</div>
            </section>
            <section style={{ display: 'grid', gap: 12, maxWidth: 960 }}>
              <label>
                <div>Shared Objective</div>
                <textarea value={form.shared_objective || ''} onChange={(e) => setForm({ ...form, shared_objective: e.target.value })} style={{ width: '100%', minHeight: 90 }} />
              </label>
              <label>
                <div>Shared Must Do</div>
                <textarea value={form.shared_must_do || ''} onChange={(e) => setForm({ ...form, shared_must_do: e.target.value })} style={{ width: '100%', minHeight: 120 }} />
              </label>
              <label>
                <div>Shared Must Not Do</div>
                <textarea value={form.shared_must_not_do || ''} onChange={(e) => setForm({ ...form, shared_must_not_do: e.target.value })} style={{ width: '100%', minHeight: 120 }} />
              </label>
              <label>
                <div>Shared Prompt Template</div>
                <textarea value={form.shared_prompt_template || ''} onChange={(e) => setForm({ ...form, shared_prompt_template: e.target.value })} style={{ width: '100%', minHeight: 240, fontFamily: 'monospace' }} />
              </label>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 12 }}>
                <label>
                  <div>Leader Model</div>
                  <input value={form.leader_model_id || ''} onChange={(e) => setForm({ ...form, leader_model_id: e.target.value })} style={{ width: '100%' }} />
                </label>
                <label>
                  <div>Leader Temperature</div>
                  <input value={form.leader_temperature ?? ''} onChange={(e) => setForm({ ...form, leader_temperature: e.target.value })} style={{ width: '100%' }} />
                </label>
                <label>
                  <div>Leader Max Tokens</div>
                  <input value={form.leader_max_tokens ?? ''} onChange={(e) => setForm({ ...form, leader_max_tokens: e.target.value })} style={{ width: '100%' }} />
                </label>
              </div>
              <div>
                <button onClick={save} disabled={saving}>{saving ? 'Saving...' : 'Save Execution Pack'}</button>
              </div>
            </section>
            <section style={{ display: 'grid', gap: 12, maxWidth: 960 }}>
              <h3>Pack History</h3>
              {history.length ? (
                <>
                  <label>
                    <div>Compare Revision</div>
                    <select value={historyCompareIndex} onChange={(e) => setHistoryCompareIndex(Number(e.target.value))}>
                      {history.slice(0, Math.max(history.length - 1, 1)).map((entry, index) => (
                        <option key={entry.id} value={index}>
                          {new Date(entry.valid_from).toLocaleString()} {entry.valid_to ? '(superseded)' : '(current)'}
                        </option>
                      ))}
                    </select>
                  </label>
                  <div>
                    <button onClick={restoreFromHistory} disabled={saving || !compareCurrent?.id}>
                      {saving ? 'Working...' : 'Restore Selected Revision'}
                    </button>
                  </div>
                  <div style={{ display: 'grid', gap: 8 }}>
                    {diffRows.map((row) => (
                      <div key={row.key} style={{ border: '1px solid #ddd', borderRadius: 8, padding: 12, background: '#fbfcfe' }}>
                        <div><strong>{row.key}</strong></div>
                        <div><strong>Current:</strong> {row.currentValue}</div>
                        <div><strong>Previous:</strong> {row.previousValue}</div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <div>No history yet.</div>
              )}
            </section>
          </>
        ) : (
          <div>No execution packs found.</div>
        )}
      </main>
    </div>
  );
}

import { useEffect, useMemo, useState } from 'react';
import { getJson, postJson } from '../services/api';

function parseBaseFields(value: string) {
  return value
    .split(/\r?\n|,/)
    .map((entry) => entry.trim())
    .filter(Boolean);
}

export default function ExperimentsScreen() {
  const [experiments, setExperiments] = useState<any[]>([]);
  const [selected, setSelected] = useState<any | null>(null);
  const [name, setName] = useState('SEO Control Experiment');
  const [targetType, setTargetType] = useState<'field' | 'execution_group'>('field');
  const [baseFields, setBaseFields] = useState('L2-101\nL4-301');
  const [variantName, setVariantName] = useState('challenger-1');
  const [variantObjective, setVariantObjective] = useState('Improve contract fidelity and output usefulness without losing clarity.');
  const [variantPrompt, setVariantPrompt] = useState('Return a stronger variant for the base field while preserving the declared output contract.');
  const [variantModel, setVariantModel] = useState('gpt-4o');
  const [variantTemperature, setVariantTemperature] = useState('0.15');
  const [variantMaxTokens, setVariantMaxTokens] = useState('1200');
  const [variantValidationRules, setVariantValidationRules] = useState('');
  const [variantHardFailRules, setVariantHardFailRules] = useState('');
  const [datasetText, setDatasetText] = useState('[\n  {"keyword":"boiler repair","location":"Kensington, London"},\n  {"keyword":"emergency plumber","location":"Chelsea, London"}\n]');

  async function refresh() {
    setExperiments(await getJson('/api/experiments'));
  }

  useEffect(() => {
    refresh().catch(console.error);
  }, []);

  async function openExperiment(experimentId: string) {
    setSelected(await getJson(`/api/experiments/${experimentId}`));
  }

  async function refreshSelected() {
    if (selected?.experiment?.id) {
      await openExperiment(selected.experiment.id);
    }
  }

  async function createExperiment() {
    const fields = parseBaseFields(baseFields);
    for (const baseTargetId of fields) {
      await postJson('/api/experiments', {
        experiment_name: fields.length > 1 ? `${name} (${baseTargetId})` : name,
        base_target_type: targetType,
        base_target_id: baseTargetId
      });
    }
    await refresh();
  }

  async function createVariant() {
    if (!selected?.experiment?.id) return;
    await postJson(`/api/experiments/${selected.experiment.id}/variants`, {
      variant_name: variantName,
      si_objective: variantObjective,
      dp_template: variantPrompt,
      model_id: variantModel,
      temperature: Number(variantTemperature),
      max_tokens: Number(variantMaxTokens),
      validation_rule_ids: parseBaseFields(variantValidationRules),
      hard_fail_rule_ids: parseBaseFields(variantHardFailRules)
    });
    await refreshSelected();
    await refresh();
  }

  async function launchExperiment(experimentId: string) {
    await postJson(`/api/experiments/${experimentId}/launch`, {
      dataset: JSON.parse(datasetText)
    });
    await openExperiment(experimentId);
    await refresh();
  }

  async function promoteWinner(experimentId: string, variantId: string) {
    await postJson(`/api/experiments/${experimentId}/promote-winner`, { variant_id: variantId });
    await openExperiment(experimentId);
    await refresh();
  }

  const variantScores = useMemo(() => {
    if (!selected) return [];
    const runsByVariant = new Map<string, any[]>();
    for (const run of selected.runs || []) {
      const current = runsByVariant.get(run.variant_id) || [];
      current.push(run);
      runsByVariant.set(run.variant_id, current);
    }
    return (selected.variants || []).map((variant: any) => {
      const runs = runsByVariant.get(variant.id) || [];
      const passCount = runs.filter((run: any) => run.validation_summary_json?.pass).length;
      return {
        ...variant,
        run_count: runs.length,
        pass_count: passCount,
        pass_rate: runs.length ? Math.round((passCount / runs.length) * 100) : 0,
        avg_score: variant.avg_score ?? 0,
        total_cost: variant.total_cost ?? 0
      };
    }).sort((a: any, b: any) => Number(b.avg_score || 0) - Number(a.avg_score || 0));
  }, [selected]);

  return (
    <div style={{ padding: 16, display: 'grid', gridTemplateColumns: '360px 1fr', gap: 16 }}>
      <aside style={{ display: 'grid', gap: 16 }}>
        <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#fbfcfe' }}>
          <h2 style={{ marginTop: 0 }}>Experiment Lab</h2>
          <div style={{ display: 'grid', gap: 8 }}>
            <input value={name} placeholder="Experiment name" onChange={(e) => setName(e.target.value)} />
            <select value={targetType} onChange={(e) => setTargetType(e.target.value as 'field' | 'execution_group')}>
              <option value="field">Field</option>
              <option value="execution_group">Execution Group</option>
            </select>
            <textarea value={baseFields} placeholder={targetType === 'field' ? 'Base field ids' : 'Execution group ids'} onChange={(e) => setBaseFields(e.target.value)} style={{ minHeight: 80 }} />
            <button onClick={createExperiment}>Create Experiments</button>
          </div>
        </section>

        <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#fbfcfe' }}>
          <h3 style={{ marginTop: 0 }}>Experiments</h3>
          <div style={{ display: 'grid', gap: 12 }}>
            {experiments.map((experiment) => (
              <div key={experiment.id} style={{ border: '1px solid #dde3ea', borderRadius: 8, padding: 12, background: '#ffffff' }}>
                <strong>{experiment.experiment_name}</strong>
                <div>Target: {experiment.base_target_type || 'field'} / {experiment.base_target_id || experiment.base_field_id}</div>
                <div>Status: {experiment.status}</div>
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <button onClick={() => openExperiment(experiment.id)}>Open</button>
                  <button onClick={() => launchExperiment(experiment.id)}>Launch</button>
                </div>
              </div>
            ))}
          </div>
        </section>
      </aside>

      <main style={{ display: 'grid', gap: 16 }}>
        {selected ? (
          <>
            <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#ffffff' }}>
              <h3 style={{ marginTop: 0 }}>{selected.experiment.experiment_name}</h3>
              <div>Target Type: {selected.experiment.base_target_type || 'field'}</div>
              <div>Target Id: {selected.experiment.base_target_id || selected.experiment.base_field_id}</div>
              <div>Leader Field: {selected.experiment.base_field_id}</div>
              <div>Status: {selected.experiment.status}</div>
            </section>

            <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#ffffff' }}>
              <h3 style={{ marginTop: 0 }}>Create Variant</h3>
              <div style={{ display: 'grid', gap: 8 }}>
                <input value={variantName} onChange={(e) => setVariantName(e.target.value)} placeholder="Variant name" />
                <textarea value={variantObjective} onChange={(e) => setVariantObjective(e.target.value)} placeholder="System objective variant" style={{ minHeight: 80 }} />
                <textarea value={variantPrompt} onChange={(e) => setVariantPrompt(e.target.value)} placeholder="Prompt template variant" style={{ minHeight: 100 }} />
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 120px', gap: 8 }}>
                  <input value={variantModel} onChange={(e) => setVariantModel(e.target.value)} placeholder="Model" />
                  <input value={variantTemperature} onChange={(e) => setVariantTemperature(e.target.value)} placeholder="Temp" />
                </div>
                <input value={variantMaxTokens} onChange={(e) => setVariantMaxTokens(e.target.value)} placeholder="Max tokens" />
                <textarea value={variantValidationRules} onChange={(e) => setVariantValidationRules(e.target.value)} placeholder="Validation rule ids" style={{ minHeight: 60 }} />
                <textarea value={variantHardFailRules} onChange={(e) => setVariantHardFailRules(e.target.value)} placeholder="Hard fail rule ids" style={{ minHeight: 60 }} />
                <button onClick={createVariant}>Add Variant</button>
              </div>
            </section>

            <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#ffffff' }}>
              <h3 style={{ marginTop: 0 }}>Launch Dataset</h3>
              <textarea value={datasetText} onChange={(e) => setDatasetText(e.target.value)} style={{ minHeight: 140, width: '100%' }} />
              <div style={{ marginTop: 8 }}>
                <button onClick={() => launchExperiment(selected.experiment.id)}>Launch Runs</button>
              </div>
            </section>

            <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#ffffff' }}>
              <h3 style={{ marginTop: 0 }}>Variant Comparison</h3>
              <div style={{ display: 'grid', gap: 10 }}>
                {variantScores.map((variant: any) => (
                  <div key={variant.id} style={{ border: '1px solid #dde3ea', borderRadius: 8, padding: 12, background: variant.is_winner ? '#eef7ee' : '#fbfcfe' }}>
                    <div><strong>{variant.variant_name}</strong>{variant.is_winner ? ' [winner]' : ''}</div>
                    <div>Model: {variant.model_id || '-'}</div>
                    <div>Temperature: {variant.temperature ?? '-'}</div>
                    <div>Max Tokens: {variant.max_tokens ?? '-'}</div>
                    <div>Avg Score: {variant.avg_score || 0}</div>
                    <div>Pass Rate: {variant.pass_rate}%</div>
                    <div>Runs: {variant.run_count}</div>
                    <div>Total Cost: {variant.total_cost || 0}</div>
                    <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                      <button onClick={() => promoteWinner(selected.experiment.id, variant.id)}>Promote Winner</button>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#ffffff' }}>
              <h3 style={{ marginTop: 0 }}>Run Detail</h3>
              <pre style={{ margin: 0, overflow: 'auto' }}>{JSON.stringify(selected.runs, null, 2)}</pre>
            </section>
          </>
        ) : (
          <section style={{ border: '1px solid #d9e1ea', borderRadius: 10, padding: 16, background: '#ffffff' }}>
            Select an experiment to inspect variants, runs, and promotion state.
          </section>
        )}
      </main>
    </div>
  );
}

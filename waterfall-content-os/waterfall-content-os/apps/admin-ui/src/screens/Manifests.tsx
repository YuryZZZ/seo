import { useEffect, useState } from 'react';
import { getJson, postJson } from '../services/api';

export default function ManifestsScreen() {
  const [artifacts, setArtifacts] = useState<any[]>([]);
  const [lastCompile, setLastCompile] = useState<any | null>(null);

  async function refresh() {
    setArtifacts(await getJson('/api/fields/compiled-artifacts'));
  }

  useEffect(() => {
    refresh().catch(console.error);
  }, []);

  async function compile() {
    const result = await postJson('/api/fields/compile', { created_by: 'admin-ui', template_key: 'local_service' });
    setLastCompile(result);
    await refresh();
  }

  return (
    <div style={{ padding: 16, display: 'grid', gap: 16 }}>
      <div>
        <h2>Compile And Manifests</h2>
        <button onClick={compile}>Compile Current Manifest</button>
      </div>
      {lastCompile && (
        <section>
          <h3>Latest Compile Result</h3>
          <div style={{ display: 'grid', gap: 6, marginBottom: 12 }}>
            <div><strong>Ordered Fields:</strong> {lastCompile.order?.length ?? 0}</div>
            <div><strong>Execution Groups:</strong> {lastCompile.execution_groups?.length ?? 0}</div>
            <div><strong>Graph Nodes:</strong> {lastCompile.graph?.nodes?.length ?? 0}</div>
            <div><strong>Graph Edges:</strong> {lastCompile.graph?.edges?.length ?? 0}</div>
          </div>
          <pre>{JSON.stringify(lastCompile, null, 2)}</pre>
        </section>
      )}
      <section>
        <h3>Compiled Artifacts</h3>
        <pre>{JSON.stringify(artifacts, null, 2)}</pre>
      </section>
    </div>
  );
}

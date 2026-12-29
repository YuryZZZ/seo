import { useEffect, useMemo, useState } from 'react';
import { getJson } from '../services/api';
import ReactFlow, { Background, Controls, useNodesState, useEdgesState } from 'reactflow';
import 'reactflow/dist/style.css';

function getNodePresentation(node: any, idx: number) {
  if (node.type === 'execution_group') {
    return {
      label: `${node.label} (${node.leader_field_id ? `leader ${node.leader_field_id}` : 'group'})`,
      position: { x: -320, y: idx * 96 },
      style: { background: '#132238', color: '#fff6d5', border: '1px solid #284b78', width: 260 }
    };
  }
  if (node.type === 'model') {
    return {
      label: `${node.label}${node.modality ? ` [${node.modality}]` : ''}`,
      position: { x: 1180, y: idx * 96 },
      style: { background: '#edf7ed', color: '#12321b', border: '1px solid #6da37b', width: 240 }
    };
  }
  if (node.type === 'validation') {
    return {
      label: `${node.label}${node.severity ? ` [${node.severity}]` : ''}`,
      position: { x: 1480, y: idx * 96 },
      style: { background: '#fff6e8', color: '#5a3510', border: '1px solid #cf8d2e', width: 240 }
    };
  }
  return {
    label: `${node.id}: ${node.label}`,
    position: { x: ((Math.max(1, Number(node.waterfall_level || 1)) - 1) * 320), y: idx * 88 },
    style: { background: '#f7fbff', color: '#102033', border: '1px solid #b7cadc', width: 240 }
  };
}

function getEdgePresentation(edge: any) {
  if (edge.type === 'execution_group_member') {
    return { animated: true, style: { stroke: '#c16a1b', strokeWidth: 1.5 } };
  }
  if (edge.type === 'uses_model') {
    return { animated: false, style: { stroke: '#4d8f5b', strokeDasharray: '6 4', strokeWidth: 1.5 } };
  }
  if (edge.type === 'uses_validation') {
    return { animated: false, style: { stroke: '#cf8d2e', strokeDasharray: '3 5', strokeWidth: 1.5 } };
  }
  return { animated: false, style: { stroke: '#58718d' } };
}

export default function DependencyGraphScreen() {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [summary, setSummary] = useState<any | null>(null);
  const [executionGroups, setExecutionGroups] = useState<any[]>([]);
  const [levelCounts, setLevelCounts] = useState<Array<[number, number]>>([]);

  useEffect(() => {
    getJson('/api/fields/graph').then((data) => {
      const typeIndexes = { execution_group: 0, field: 0, model: 0, validation: 0 } as Record<string, number>;
      const ns = data.nodes.map((n: any) => {
        const nodeType = n.type || 'field';
        const idx = typeIndexes[nodeType] ?? 0;
        typeIndexes[nodeType] = idx + 1;
        const presentation = getNodePresentation(n, idx);
        return {
          id: n.id,
          data: { label: presentation.label },
          position: presentation.position,
          style: presentation.style
        };
      });
      const es = data.edges.map((e: any) => {
        const presentation = getEdgePresentation(e);
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          animated: presentation.animated,
          style: presentation.style
        };
      });
      setNodes(ns);
      setEdges(es);
      setSummary(data.summary || null);
      setExecutionGroups(data.execution_groups || []);
      const fieldLevels = data.nodes
        .filter((node: any) => node.type === 'field')
        .reduce((acc: Map<number, number>, node: any) => {
          const level = Number(node.waterfall_level || 0);
          acc.set(level, (acc.get(level) || 0) + 1);
          return acc;
        }, new Map<number, number>());
      setLevelCounts(Array.from(fieldLevels.entries()).sort((a, b) => a[0] - b[0]));
    }).catch(console.error);
  }, [setNodes, setEdges]);

  const topGroups = useMemo(
    () => [...executionGroups].sort((a, b) => b.field_count - a.field_count).slice(0, 12),
    [executionGroups]
  );

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '340px 1fr', gap: 16, height: 'calc(100vh - 60px)', padding: 16, boxSizing: 'border-box' }}>
      <aside style={{ overflow: 'auto', borderRight: '1px solid #ddd', paddingRight: 16 }}>
        <h2>Execution Graph</h2>
        {summary && (
          <section style={{ display: 'grid', gap: 8, marginBottom: 16 }}>
            <div><strong>Fields:</strong> {summary.field_count}</div>
            <div><strong>Execution Groups:</strong> {summary.execution_group_count}</div>
            <div><strong>Dependency Edges:</strong> {summary.dependency_edge_count}</div>
            <div><strong>Group Membership Edges:</strong> {summary.execution_group_edge_count}</div>
            <div><strong>Model Edges:</strong> {summary.model_edge_count ?? 0}</div>
            <div><strong>Validation Edges:</strong> {summary.validation_edge_count ?? 0}</div>
          </section>
        )}
        <section style={{ display: 'grid', gap: 12 }}>
          <h3>Largest Execution Packs</h3>
          {topGroups.map((group) => (
            <div key={group.group_id} style={{ border: '1px solid #ddd', borderRadius: 8, padding: 12, background: '#fbfcfe' }}>
              <div><strong>{group.group_id}</strong></div>
              <div>Leader: {group.leader_field_id}</div>
              <div>Fields: {group.field_count}</div>
              <div>Outputs: {group.output_keys.join(', ')}</div>
            </div>
          ))}
        </section>
        <section style={{ display: 'grid', gap: 8, marginTop: 16 }}>
          <h3>Waterfall Levels</h3>
          {levelCounts.map(([level, count]) => (
            <div key={level}><strong>L{level}:</strong> {count} fields</div>
          ))}
        </section>
        <section style={{ display: 'grid', gap: 8, marginTop: 16 }}>
          <h3>Legend</h3>
          <div>Blue: field nodes</div>
          <div>Dark navy: execution packs</div>
          <div>Green: model registry nodes</div>
          <div>Amber: validation rule nodes</div>
          <div>Fields are laid out by waterfall level from left to right.</div>
        </section>
      </aside>
      <div style={{ height: '100%' }}>
        <ReactFlow nodes={nodes} edges={edges} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} fitView>
          <Background />
          <Controls />
        </ReactFlow>
      </div>
    </div>
  );
}

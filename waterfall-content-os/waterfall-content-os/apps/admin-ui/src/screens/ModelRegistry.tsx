import { useEffect, useState } from 'react';
import { getJson } from '../services/api';

export default function ModelRegistryScreen() {
  const [models, setModels] = useState<any[]>([]);

  useEffect(() => {
    getJson('/api/registries/models').then(setModels).catch(console.error);
  }, []);

  return (
    <div style={{ padding: 16 }}>
      <h2>Model Registry</h2>
      <pre>{JSON.stringify(models, null, 2)}</pre>
    </div>
  );
}

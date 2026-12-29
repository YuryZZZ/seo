import { useEffect, useState } from 'react';
import { getJson } from '../services/api';

export default function ValidationRulesScreen() {
  const [rules, setRules] = useState<any[]>([]);

  useEffect(() => {
    getJson('/api/registries/validation-rules').then(setRules).catch(console.error);
  }, []);

  return (
    <div style={{ padding: 16 }}>
      <h2>Validation Rules</h2>
      <pre>{JSON.stringify(rules, null, 2)}</pre>
    </div>
  );
}

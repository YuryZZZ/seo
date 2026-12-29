import { useState } from 'react';
import FieldLibraryScreen from './screens/FieldLibrary';
import DependencyGraphScreen from './screens/DependencyGraph';
import ExecutionGroupsScreen from './screens/ExecutionGroups';
import JobsScreen from './screens/Jobs';
import ExperimentsScreen from './screens/Experiments';
import ModelRegistryScreen from './screens/ModelRegistry';
import ValidationRulesScreen from './screens/ValidationRules';
import MediaProfilesScreen from './screens/MediaProfiles';
import ManifestsScreen from './screens/Manifests';

export default function App() {
  const [tab, setTab] = useState<'fields'|'groups'|'graph'|'models'|'validation'|'jobs'|'experiments'|'media'|'manifests'>('fields');
  return (
    <div style={{ fontFamily: 'sans-serif' }}>
      <header style={{ display: 'flex', gap: 12, padding: 12, borderBottom: '1px solid #ddd' }}>
        <strong>Waterfall Content OS</strong>
        <button onClick={() => setTab('fields')}>Fields</button>
        <button onClick={() => setTab('groups')}>Execution Packs</button>
        <button onClick={() => setTab('graph')}>Graph</button>
        <button onClick={() => setTab('models')}>Models</button>
        <button onClick={() => setTab('validation')}>Validation</button>
        <button onClick={() => setTab('jobs')}>Jobs</button>
        <button onClick={() => setTab('experiments')}>Experiments</button>
        <button onClick={() => setTab('media')}>Media</button>
        <button onClick={() => setTab('manifests')}>Manifests</button>
      </header>
      {tab === 'fields' && <FieldLibraryScreen />}
      {tab === 'groups' && <ExecutionGroupsScreen />}
      {tab === 'graph' && <DependencyGraphScreen />}
      {tab === 'models' && <ModelRegistryScreen />}
      {tab === 'validation' && <ValidationRulesScreen />}
      {tab === 'jobs' && <JobsScreen />}
      {tab === 'experiments' && <ExperimentsScreen />}
      {tab === 'media' && <MediaProfilesScreen />}
      {tab === 'manifests' && <ManifestsScreen />}
    </div>
  );
}

import { useEffect, useState } from 'react';
import { getJson, postJson } from '../services/api';

export default function JobsScreen() {
  const [jobs, setJobs] = useState<any[]>([]);
  const [selected, setSelected] = useState<any | null>(null);
  const [form, setForm] = useState({ content_type: 'local_service', keyword: '', location: '', service_data_json: { service_name: 'Example Service' }, persona_bio: '', audience_profile: '' });

  async function refresh() { setJobs(await getJson('/api/jobs')); }
  useEffect(() => { refresh().catch(console.error); }, []);

  async function createJob() {
    await postJson('/api/jobs', form);
    await refresh();
  }

  async function loadJob(jobId: string) {
    const details = await getJson(`/api/jobs/${jobId}`);
    const events = await getJson(`/api/jobs/${jobId}/events`);
    setSelected({ ...details, events });
  }

  async function mutate(jobId: string, action: 'pause' | 'resume' | 'retry') {
    await postJson(`/api/jobs/${jobId}/${action}`, {});
    await refresh();
    await loadJob(jobId);
  }

  return (
    <div style={{ padding: 16 }}>
      <h2>Create Job</h2>
      <div style={{ display: 'grid', gap: 8, maxWidth: 700 }}>
        <input placeholder="keyword" value={form.keyword} onChange={(e) => setForm({ ...form, keyword: e.target.value })} />
        <input placeholder="location" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} />
        <textarea placeholder="persona_bio" value={form.persona_bio} onChange={(e) => setForm({ ...form, persona_bio: e.target.value })} />
        <input placeholder="audience_profile" value={form.audience_profile} onChange={(e) => setForm({ ...form, audience_profile: e.target.value })} />
        <button onClick={createJob}>Create Job</button>
      </div>
      <h2>Recent Jobs</h2>
      <div style={{ display: 'grid', gap: 12 }}>
        {jobs.map((job) => (
          <div key={job.id} style={{ border: '1px solid #ddd', padding: 12 }}>
            <strong>{job.thread_id}</strong>
            <div>Status: {job.status}</div>
            <div>Type: {job.content_type}</div>
            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
              <button onClick={() => loadJob(job.id)}>Open</button>
              <button onClick={() => mutate(job.id, 'pause')}>Pause</button>
              <button onClick={() => mutate(job.id, 'resume')}>Resume</button>
              <button onClick={() => mutate(job.id, 'retry')}>Retry</button>
            </div>
          </div>
        ))}
      </div>
      {selected && <pre style={{ marginTop: 16 }}>{JSON.stringify(selected, null, 2)}</pre>}
    </div>
  );
}

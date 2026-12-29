import { spawn } from 'node:child_process';
import { promises as fs } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const root = path.resolve(__dirname, '..', '..');
const planningDir = path.resolve(root, '..', 'planning');
const logsDir = path.join(planningDir, 'smoke_logs_ci');
const resultPath = path.join(planningDir, 'WATERFALL_OS_SMOKE_CI_RESULT.json');
const sampleJobPath = path.join(root, 'examples', 'sample_job.json');
const postgresName = 'waterfall-smoke-postgres-ci';
const databaseUrl = process.env.DATABASE_URL || 'postgresql://postgres:postgres@localhost:5432/waterfall_os';
const apiPort = '4400';

const processes = [];

async function ensureDir(dir) {
  await fs.mkdir(dir, { recursive: true });
}

async function clearDir(dir) {
  await ensureDir(dir);
  const entries = await fs.readdir(dir);
  await Promise.all(entries.map((entry) => fs.rm(path.join(dir, entry), { recursive: true, force: true })));
}

function spawnLogged(command, args, options = {}) {
  const child = spawn(command, args, {
    cwd: root,
    shell: process.platform === 'win32',
    stdio: 'pipe',
    ...options
  });
  processes.push(child);
  return child;
}

async function runCommand(command, args, options = {}) {
  const { quiet = false, retries = 0, retryDelayMs = 3000, timeoutMs = 0, ...spawnOptions } = options;
  let attempt = 0;
  while (true) {
    try {
      return await new Promise((resolve, reject) => {
        const child = spawn(command, args, {
          cwd: root,
          shell: process.platform === 'win32',
          stdio: ['ignore', 'pipe', 'pipe'],
          ...spawnOptions
        });
        let stdout = '';
        let stderr = '';
        let settled = false;
        let timer = null;
        if (timeoutMs > 0) {
          timer = setTimeout(() => {
            if (settled) return;
            settled = true;
            try {
              child.kill('SIGTERM');
            } catch {}
            reject(new Error(`${command} ${args.join(' ')} timed out after ${timeoutMs}ms`));
          }, timeoutMs);
        }
        child.stdout.on('data', (chunk) => {
          stdout += chunk.toString();
          if (!quiet) process.stdout.write(chunk);
        });
        child.stderr.on('data', (chunk) => {
          stderr += chunk.toString();
          if (!quiet) process.stderr.write(chunk);
        });
        child.on('exit', (code) => {
          if (settled) return;
          settled = true;
          if (timer) clearTimeout(timer);
          if (code === 0) {
            resolve({ stdout, stderr });
            return;
          }
          reject(new Error(`${command} ${args.join(' ')} failed with code ${code}\n${stderr}`));
        });
      });
    } catch (error) {
      attempt += 1;
      const message = String(error?.message || error);
      const isTransientDbError = /ECONNRESET|ECONNREFUSED|57P01|connection terminated unexpectedly/i.test(message);
      if (!isTransientDbError || attempt > retries) {
        throw error;
      }
      console.warn(`Retrying ${command} ${args.join(' ')} after transient DB error (${attempt}/${retries})`);
      await wait(retryDelayMs);
    }
  }
}

async function runDbBootstrap(command, env) {
  return runCommand('pnpm', [command], {
    env,
    retries: 2,
    retryDelayMs: 4000
  });
}

async function wait(ms) {
  await new Promise((resolve) => setTimeout(resolve, ms));
}

async function ensureDockerAvailable() {
  try {
    await runCommand('docker', ['info'], { quiet: true, timeoutMs: 10000 });
  } catch {
    throw new Error('Docker daemon is not available. Start Docker Desktop or provide a reachable PostgreSQL instance for smoke_ci.');
  }
}

async function waitForApi(url) {
  for (let i = 0; i < 90; i += 1) {
    try {
      const res = await fetch(url);
      const json = await res.json();
      if (json.status === 'ok') return json;
    } catch {}
    await wait(2000);
  }
  throw new Error('API did not become healthy in time.');
}

async function waitForJob(jobId) {
  for (let i = 0; i < 300; i += 1) {
    const res = await fetch(`http://localhost:${apiPort}/api/jobs/${jobId}`);
    const json = await res.json();
    if (['completed', 'failed'].includes(json.job?.status)) return json;
    await wait(2000);
  }
  throw new Error(`Job ${jobId} did not finish in time.`);
}

async function waitForExperiment(experimentId) {
  for (let i = 0; i < 120; i += 1) {
    const res = await fetch(`http://localhost:${apiPort}/api/experiments/${experimentId}`);
    const json = await res.json();
    if (['completed', 'failed'].includes(json.experiment?.status)) return json;
    await wait(2000);
  }
  throw new Error(`Experiment ${experimentId} did not finish in time.`);
}

async function startService(label, command, args, env) {
  const stdoutPath = path.join(logsDir, `${label}.out.log`);
  const stderrPath = path.join(logsDir, `${label}.err.log`);
  const stdoutHandle = await fs.open(stdoutPath, 'w');
  const stderrHandle = await fs.open(stderrPath, 'w');
  const child = spawn(command, args, {
    cwd: root,
    shell: process.platform === 'win32',
    env,
    stdio: ['ignore', stdoutHandle.fd, stderrHandle.fd]
  });
  processes.push(child);
  return { child, stdoutHandle, stderrHandle };
}

async function stopAll() {
  await Promise.all(
    processes.map(async (child) => {
      if (!child.killed) {
        try {
          child.kill('SIGTERM');
        } catch {}
      }
    })
  );
}

async function main() {
  await clearDir(logsDir);
  console.log('Bypassing Docker PostgreSQL setup; using local PostgreSQL connection: ' + databaseUrl);

  const env = {
    ...process.env,
    DATABASE_URL: databaseUrl,
    WATERFALL_STUB_MODE: '1',
    API_PORT: apiPort
  };

  await runDbBootstrap('db:init', env);
  await runDbBootstrap('db:seed', env);
  await runDbBootstrap('db:import-full-field-library', env);

  const apiProc = await startService('api', 'pnpm', ['exec', 'tsx', 'apps/api/src/index.ts'], env);
  const engineProc = await startService('engine', 'pnpm', ['exec', 'tsx', 'apps/engine/src/index.ts'], env);
  const runnerProc = await startService('runner', 'pnpm', ['exec', 'tsx', 'apps/experiment-runner/src/index.ts'], env);

  try {
    const health = await waitForApi(`http://localhost:${apiPort}/health`);
    const integrity = await fetch(`http://localhost:${apiPort}/api/fields/library-integrity`).then((res) => res.json());
    const templateChecks = ['local_service', 'local_service_city_page', 'local_service_faq_hub', 'local_service_comparison_page', 'local_service_review_page'];
    const templateIntegrity = Object.fromEntries(
      templateChecks.map((templateKey) => {
        const template = integrity.templates.find((entry) => entry.template_key === templateKey);
        if (!template?.ok) {
          throw new Error(`Field library integrity failed for ${templateKey}.`);
        }
        return [templateKey, template.ok];
      })
    );

    const compileTemplates = ['local_service', 'local_service_city_page', 'local_service_faq_hub', 'local_service_comparison_page', 'local_service_review_page'];
    const compileResults = [];
    for (const templateKey of compileTemplates) {
      const res = await fetch(`http://localhost:${apiPort}/api/fields/compile`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ created_by: 'smoke-ci', template_key: templateKey })
      });
      compileResults.push({ template_key: templateKey, ...(await res.json()) });
    }

    const sampleJob = JSON.parse(await fs.readFile(sampleJobPath, 'utf8'));
    const jobTemplates = ['local_service', 'local_service_city_page'];
    const jobResults = [];
    for (const templateKey of jobTemplates) {
      const res = await fetch(`http://localhost:${apiPort}/api/jobs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...sampleJob, content_type: templateKey })
      });
      const created = await res.json();
      const details = await waitForJob(created.job_id);
      if (details.job?.status !== 'completed') {
        throw new Error(`Smoke job failed for ${templateKey} with status ${details.job?.status}`);
      }
      jobResults.push({
        template_key: templateKey,
        job_id: created.job_id,
        status: details.job.status,
        field_value_count: details.field_values.length,
        runtime_context_count: details.runtime_context.length
      });
    }

    const experimentSpecs = [
      {
        experiment_name: 'Smoke CI Intent Experiment',
        base_field_id: 'L2-101',
        variant_name: 'smoke-ci-intent-variant',
        si_objective: 'Smoke CI intent variant',
        dp_template: 'Return JSON with intent and why.',
        dataset: [{ keyword: 'boiler repair', location: 'Kensington, London' }]
      },
      {
        experiment_name: 'Smoke CI Metadata Experiment',
        base_field_id: 'L4-301',
        variant_name: 'smoke-ci-meta-variant',
        si_objective: 'Smoke CI metadata variant',
        dp_template: 'Return a concise metadata variant.',
        dataset: [
          { keyword: 'emergency plumber', location: 'Chelsea, London' },
          { keyword: 'boiler repair', location: 'Westminster, London' }
        ]
      }
    ];
    const experimentResults = [];
    for (const spec of experimentSpecs) {
      const experiment = await fetch(`http://localhost:${apiPort}/api/experiments`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ experiment_name: spec.experiment_name, base_field_id: spec.base_field_id })
      }).then((res) => res.json());
      const variant = await fetch(`http://localhost:${apiPort}/api/experiments/${experiment.experiment_id}/variants`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ variant_name: spec.variant_name, si_objective: spec.si_objective, dp_template: spec.dp_template, model_id: 'gpt-4o', temperature: 0.1 })
      }).then((res) => res.json());
      const launch = await fetch(`http://localhost:${apiPort}/api/experiments/${experiment.experiment_id}/launch`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ dataset: spec.dataset })
      }).then((res) => res.json());
      const experimentDetails = await waitForExperiment(experiment.experiment_id);
      if (experimentDetails.experiment?.status !== 'completed') {
        throw new Error(`Smoke experiment failed for ${spec.base_field_id} with status ${experimentDetails.experiment?.status}`);
      }
      experimentResults.push({
        experiment_id: experiment.experiment_id,
        variant_id: variant.variant_id,
        base_field_id: spec.base_field_id,
        queued_runs: launch.queued_runs,
        run_count: experimentDetails.runs.length,
        status: experimentDetails.experiment.status
      });
    }

    const artifacts = await fetch(`http://localhost:${apiPort}/api/fields/compiled-artifacts`).then((res) => res.json());

    const summary = {
      generated_at: new Date().toISOString(),
      health,
      integrity: {
        overall_ok: integrity.ok,
        template_checks: templateIntegrity,
        global_missing_dependency_count: integrity.summary.global_missing_dependency_count
      },
      compile_templates: compileResults.map((result) => ({
        template_key: result.template_key,
        artifact_hash: result.artifact_hash,
        field_count: result.fields.length,
        order_count: result.order.length,
        execution_group_count: result.execution_groups.length
      })),
      jobs: jobResults,
      experiments: experimentResults,
      compiled_artifact_count: artifacts.length,
      logs_dir: logsDir
    };

    await fs.writeFile(resultPath, `${JSON.stringify(summary, null, 2)}\n`, 'utf8');
    process.stdout.write(`${JSON.stringify(summary, null, 2)}\n`);
  } finally {
    await Promise.all([apiProc.stdoutHandle.close(), apiProc.stderrHandle.close(), engineProc.stdoutHandle.close(), engineProc.stderrHandle.close(), runnerProc.stdoutHandle.close(), runnerProc.stderrHandle.close()]);
  }
}

main()
  .catch(async (error) => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(async () => {
    await stopAll();
  });

import 'dotenv/config';
import { Annotation, END, START, StateGraph } from '@langchain/langgraph';
import { PostgresSaver } from '@langchain/langgraph-checkpoint-postgres';
import { pool } from '@waterfall/db';
import { FieldCompiler } from '@waterfall/field-compiler';
import { dependenciesReady, getExecutionGroup, isResolved, runExecutionGroup, runSingleField } from './executor.js';

const JobState = Annotation.Root({
  jobId: Annotation<string>,
  context: Annotation<Record<string, any>>,
  lastFieldId: Annotation<string | null>,
  done: Annotation<boolean>,
  error: Annotation<string | null>
});

let checkpointerPromise: Promise<PostgresSaver> | null = null;
let workflowPromise: Promise<any> | null = null;

async function loadContext(jobId: string): Promise<Record<string, any>> {
  const { rows } = await pool.query(`SELECT context_key, context_value FROM runtime_context WHERE job_id = $1`, [jobId]);
  return Object.fromEntries(rows.map((r) => [r.context_key, r.context_value]));
}

function parseTemplateFieldIds(input: unknown): string[] {
  if (!input) return [];
  if (Array.isArray(input)) return input.map(String);
  if (typeof input === 'string') {
    try {
      const parsed = JSON.parse(input);
      return Array.isArray(parsed) ? parsed.map(String) : [];
    } catch {
      return input.split(/[;,]/).map((value) => value.trim()).filter(Boolean);
    }
  }
  return [];
}

async function getWorkflow() {
  if (!checkpointerPromise) {
    checkpointerPromise = (async () => {
      const saver = new PostgresSaver(pool as any);
      await saver.setup();
      return saver;
    })();
  }

  if (!workflowPromise) {
    workflowPromise = (async () => {
      const checkpointer = await checkpointerPromise!;
      return new StateGraph(JobState)
        .addNode('execute_next_field', async (state: typeof JobState.State) => {
          const [fieldRows, jobRows] = await Promise.all([
            pool.query(
            `SELECT * FROM (
               SELECT DISTINCT ON (field_id) *
               FROM field_library
               WHERE is_active = true AND valid_to IS NULL
               ORDER BY field_id, valid_from DESC
             ) current_fields
             ORDER BY waterfall_level, field_id`
            ),
            pool.query(`SELECT content_type FROM jobs WHERE id = $1`, [state.jobId])
          ]);
          const fields = FieldCompiler.compileFields(fieldRows.rows);
          const contentType = jobRows.rows[0]?.content_type ?? null;
          let executableFields = fields;
          if (contentType) {
            const templateRows = await pool.query(
              `SELECT default_field_ids FROM content_type_templates WHERE template_key = $1 AND is_active = true LIMIT 1`,
              [contentType]
            );
            const templateFieldIds = parseTemplateFieldIds(templateRows.rows[0]?.default_field_ids);
            if (templateFieldIds.length) {
              executableFields = FieldCompiler.selectFields(fields, templateFieldIds);
            }
          }
          const order = FieldCompiler.getExecutionOrder(executableFields);
          const context = state.context || await loadContext(state.jobId);
          const byId = new Map(executableFields.map((field) => [field.field_id, field]));
          const nextUnit = (() => {
            for (const fieldId of order) {
              const field = byId.get(fieldId);
              if (!field || isResolved(field, context)) continue;
              const executionGroup = getExecutionGroup(field);
              if (!executionGroup) {
                if (dependenciesReady(field, context)) {
                  return { kind: 'single' as const, field };
                }
                continue;
              }
              if (executionGroup.leader_field_id !== field.field_id) continue;
              const members = executionGroup.member_field_ids
                .map((memberId) => byId.get(memberId))
                .filter((member): member is NonNullable<typeof member> => Boolean(member));
              const pendingMembers = members.filter((member) => !isResolved(member, context));
              if (!pendingMembers.length) continue;
              const pendingMemberIds = new Set(pendingMembers.map((member) => member.field_id));
              if (pendingMembers.every((member) => dependenciesReady(member, context, pendingMemberIds))) {
                return { kind: 'group' as const, leader: field, members: pendingMembers, groupId: executionGroup.group_id };
              }
            }
            return null;
          })();

          if (!nextUnit) {
            const unresolved = executableFields.filter((field) => !isResolved(field, context));
            if (unresolved.length) {
              throw new Error(`No executable unit found for unresolved fields: ${unresolved.map((field) => field.field_id).join(', ')}`);
            }
            await pool.query(`UPDATE jobs SET status = 'completed', updated_at = now() WHERE id = $1`, [state.jobId]);
            return { done: true, error: null, context, lastFieldId: state.lastFieldId ?? null };
          }

          try {
            await pool.query(`UPDATE jobs SET status = 'running', updated_at = now() WHERE id = $1`, [state.jobId]);
            if (nextUnit.kind === 'group') {
              const outputs = await runExecutionGroup(nextUnit.leader, nextUnit.members, state.jobId, context);
              const nextContext = { ...context, ...outputs };
              await pool.query(
                `INSERT INTO job_events (job_id, event_type, field_id, message, metadata)
                 VALUES ($1,'field_completed',$2,$3,$4)`,
                [state.jobId, nextUnit.leader.field_id, `Completed execution group ${nextUnit.groupId}`, JSON.stringify({ checkpoint: true, execution_group: nextUnit.groupId, field_ids: nextUnit.members.map((member) => member.field_id) })]
              );
              return { context: nextContext, lastFieldId: nextUnit.leader.field_id, done: false, error: null };
            }

            const output = await runSingleField(nextUnit.field, state.jobId, context);
            const nextContext = { ...context, [nextUnit.field.field_id]: output, [nextUnit.field.field_name || nextUnit.field.field_id]: output };
            await pool.query(
              `INSERT INTO job_events (job_id, event_type, field_id, message, metadata)
               VALUES ($1,'field_completed',$2,$3,$4)`,
              [state.jobId, nextUnit.field.field_id, `Completed ${nextUnit.field.field_id}`, JSON.stringify({ checkpoint: true })]
            );
            return { context: nextContext, lastFieldId: nextUnit.field.field_id, done: false, error: null };
          } catch (err: any) {
            await pool.query(`UPDATE jobs SET status = 'failed', updated_at = now() WHERE id = $1`, [state.jobId]);
            await pool.query(
              `INSERT INTO job_events (job_id, event_type, field_id, message, metadata)
               VALUES ($1,'field_failed',$2,$3,$4)`,
              [
                state.jobId,
                nextUnit.kind === 'group' ? nextUnit.leader.field_id : nextUnit.field.field_id,
                err.message,
                JSON.stringify({ error: err.message, checkpoint: true, execution_group: nextUnit.kind === 'group' ? nextUnit.groupId : null })
              ]
            );
            return {
              context,
              lastFieldId: nextUnit.kind === 'group' ? nextUnit.leader.field_id : nextUnit.field.field_id,
              done: true,
              error: err.message || 'field execution failed'
            };
          }
        })
        .addEdge(START, 'execute_next_field')
        .addConditionalEdges('execute_next_field', (state: typeof JobState.State) => (state.done || state.error ? END : 'execute_next_field'))
        .compile({ checkpointer: checkpointer as any, name: 'waterfall-engine' });
    })();
  }

  return workflowPromise;
}

async function runJob(jobId: string) {
  const workflow = await getWorkflow();
  const context = await loadContext(jobId);
  const result = await workflow.invoke(
    {
      jobId,
      context,
      lastFieldId: null,
      done: false,
      error: null
    },
    {
      configurable: {
        thread_id: jobId,
        checkpoint_ns: 'waterfall-engine'
      }
    } as any
  );

  if (result?.error) {
    throw new Error(result.error);
  }
}

async function poll() {
  while (true) {
    const { rows } = await pool.query(
      `SELECT id FROM jobs WHERE status IN ('pending','running') ORDER BY CASE WHEN status = 'running' THEN 0 ELSE 1 END, created_at ASC LIMIT 1`
    );
    if (rows.length) {
      const jobId = rows[0].id;
      console.log(`Running job ${jobId}`);
      try {
        await runJob(jobId);
      } catch (err) {
        console.error(err);
      }
      continue;
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
}

poll().catch((err) => {
  console.error(err);
  process.exit(1);
});

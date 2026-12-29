import 'dotenv/config';
import { pool } from '@waterfall/db';
import OpenAI from 'openai';

const openai = new OpenAI({ apiKey: process.env.OPENAI_API_KEY });

async function pollPendingJobs() {
  const { rows } = await pool.query(`SELECT * FROM media_generation_jobs WHERE status IN ('queued','processing') AND next_poll_at < now() LIMIT 10`);
  for (const job of rows) {
    try {
      if (job.provider === 'openai' && job.external_job_id) {
        // Placeholder because the exact SDK surface may vary. Keep polling via REST in production.
        const status = await (openai as any).videos.retrieve(job.external_job_id as string) as any;
        if (status.status === 'completed') {
          const assetUrl = status.download_url || null;
          await pool.query(`UPDATE media_generation_jobs SET status='completed', asset_url=$1, completed_at=now() WHERE id = $2`, [assetUrl, job.id]);
        } else if (status.status === 'failed') {
          await pool.query(`UPDATE media_generation_jobs SET status='failed', metadata=$1 WHERE id = $2`, [JSON.stringify({ error: status.error || 'failed' }), job.id]);
        } else {
          await pool.query(`UPDATE media_generation_jobs SET status='processing', next_poll_at = now() + interval '30 seconds', retry_count = retry_count + 1 WHERE id = $1`, [job.id]);
        }
      }
    } catch (err: any) {
      console.error(`Failed to poll media job ${job.id}`, err);
    }
  }
}

setInterval(() => {
  pollPendingJobs().catch(console.error);
}, 30000);

console.log('Media worker started');

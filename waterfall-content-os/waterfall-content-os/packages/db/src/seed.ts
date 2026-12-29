import 'dotenv/config';
import { readFileSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { pool } from './index.js';

const __dirname = dirname(fileURLToPath(import.meta.url));

async function main() {
  const seeds = readFileSync(join(__dirname, '..', 'seeds.sql'), 'utf-8');
  await pool.query(seeds);
  console.log('Seeds applied');
  await pool.end();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

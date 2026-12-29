import 'dotenv/config';
import { Pool } from 'pg';
export { buildLibraryIntegrityReport } from './libraryIntegrity.js';

export const pool = new Pool({
  connectionString: process.env.DATABASE_URL
});

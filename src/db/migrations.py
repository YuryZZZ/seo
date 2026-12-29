from .connection import get_connection_pool

CREATE_TABLES = '''
CREATE TABLE IF NOT EXISTS articles (
    id SERIAL PRIMARY KEY,
    post_id VARCHAR(255) UNIQUE NOT NULL,
    title TEXT,
    content TEXT,
    seo_data JSONB DEFAULT '{}',
    status VARCHAR(50) DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id SERIAL PRIMARY KEY,
    article_id INTEGER REFERENCES articles(id),
    phase INTEGER,
    status VARCHAR(50) DEFAULT 'pending',
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS analytics (
    id SERIAL PRIMARY KEY,
    article_id INTEGER REFERENCES articles(id),
    metric_name VARCHAR(255),
    value FLOAT,
    timestamp TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_articles_status ON articles(status);
CREATE INDEX idx_jobs_article ON processing_jobs(article_id);
'''

async def run_migrations():
    pool = await get_connection_pool()
    async with pool.acquire() as conn:
        await conn.execute(CREATE_TABLES)

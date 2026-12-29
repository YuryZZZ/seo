# SEO/GEO Framework Deployment Guide

## Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | 3.9+ | Tested on 3.11, 3.12 |
| PostgreSQL | 13+ | Optional, for persistence |
| Redis | 6+ | Optional, for caching |
| Docker | 20+ | Optional, for containerized deployment |

## Installation

### Local Development

```powershell
# Clone repository
git clone https://github.com/your-org/seo-framework.git
cd seo-framework

# Create virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Copy environment template
Copy-Item .env.example .env
```

### Environment Configuration

Create `.env` file with required variables:

```env
# Required API Keys
OPENAI_API_KEY=sk-your-key-here
ANTHROPIC_API_KEY=sk-ant-your-key-here

# Optional API Keys
GOOGLE_API_KEY=your-google-api-key
GOOGLE_CX=your-google-cse-id
BRAVE_SEARCH_API_KEY=your-brave-key
TAVILY_API_KEY=your-tavily-key
PERPLEXITY_API_KEY=your-perplexity-key
GLM_API_KEY=your-glm-key
GOOGLE_APPLICATION_CREDENTIALS=path/to/service-account.json

# Database (optional)
DATABASE_URL=postgresql://user:password@localhost:5432/seo_framework

# Redis (optional)
REDIS_URL=redis://localhost:6379/0

# Application Settings
LOG_LEVEL=INFO
ENVIRONMENT=development
```

## Docker Deployment

### Using docker-compose

```yaml
# docker-compose.yml
version: '3.8'

services:
  app:
    build: .
    ports:
      - "8000:8000"
    environment:
      - OPENAI_API_KEY=${OPENAI_API_KEY}
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - DATABASE_URL=postgresql://postgres:postgres@db:5432/seo
    depends_on:
      - db
      - redis

  db:
    image: postgres:15
    environment:
      - POSTGRES_USER=postgres
      - POSTGRES_PASSWORD=postgres
      - POSTGRES_DB=seo
    volumes:
      - postgres_data:/var/lib/postgresql/data

  redis:
    image: redis:7-alpine
    volumes:
      - redis_data:/data

volumes:
  postgres_data:
  redis_data:
```

```powershell
# Start services
docker-compose up -d

# View logs
docker-compose logs -f app

# Stop services
docker-compose down
```

### Building Custom Image

```dockerfile
# Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY src/ ./src/
COPY config/ ./config/

# Expose port
EXPOSE 8000

# Run application
CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
```

## Running the Application

### API Server

```powershell
# Development mode
uvicorn src.api.app:app --reload --host 0.0.0.0 --port 8000

# Production mode
uvicorn src.api.app:app --host 0.0.0.0 --port 8000 --workers 4
```

### Health Check

```powershell
# Check API health
Invoke-WebRequest -Uri http://localhost:8000/health | Select-Object -ExpandProperty Content

# Expected response
# {"status": "healthy", "version": "1.0.0"}
```

### Using Automators

```python
# Python script
from src.automation.master_registry import master_registry

# Get automation statistics
stats = master_registry.get_automation_stats()
print(f"Coverage: {stats['coverage_percentage']}%")
print(f"Registered: {stats['registered_automators']} automators")

# Automate a specific field
result = master_registry.automate_field("A7", {
    "post_title": "My Blog Post Title"
})
print(f"Generated slug: {result.value}")

# Automate multiple fields
results = master_registry.automate_all({
    "post_id": 1,
    "post_title": "Complete SEO Guide",
    "post_content": "Content here..."
}, field_ids=["A7", "A9", "B1"])

for field_id, result in results.items():
    print(f"{field_id}: {result.value}")
```

## Database Setup

### PostgreSQL Schema

```sql
-- Create tables
CREATE TABLE posts (
    post_id SERIAL PRIMARY KEY,
    post_title TEXT NOT NULL,
    post_content TEXT,
    post_excerpt TEXT,
    seo_title TEXT,
    meta_description TEXT,
    url_slug TEXT UNIQUE,
    focus_keyword TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Create indexes
CREATE INDEX idx_posts_slug ON posts(url_slug);
CREATE INDEX idx_posts_keyword ON posts(focus_keyword);
```

### Running Migrations

```powershell
# Apply migrations
alembic upgrade head

# Create new migration
alembic revision --autogenerate -m "Add new fields"
```

## Monitoring

### Logging Configuration

```python
# config/logging.py
import logging

LOGGING_CONFIG = {
    "version": 1,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "level": "INFO",
            "formatter": "json"
        }
    },
    "loggers": {
        "src": {
            "level": "INFO",
            "handlers": ["console"]
        }
    }
}
```

### Metrics Collection

```powershell
# Check automation metrics
python -c "
from src.automation.master_registry import master_registry
stats = master_registry.get_automation_stats()
for k, v in stats.items():
    print(f'{k}: {v}')
"
```

## Scaling Considerations

### Horizontal Scaling
- Use Redis for shared caching
- Use PostgreSQL for shared state
- Deploy multiple API workers behind load balancer

### Performance Tuning
- Increase `--workers` for uvicorn
- Enable Redis caching for repeated automations
- Use connection pooling for database

## Troubleshooting

### Common Issues

| Issue | Solution |
|-------|----------|
| Import errors | Check PYTHONPATH includes project root |
| API key errors | Verify .env file exists and keys are valid |
| Database connection | Check DATABASE_URL and PostgreSQL running |
| Memory issues | Reduce batch size, enable streaming |

### Debug Mode

```powershell
# Enable debug logging
$env:LOG_LEVEL = "DEBUG"
python -m uvicorn src.api.app:app --reload
```

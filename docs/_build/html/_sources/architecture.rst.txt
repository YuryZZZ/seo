Architecture
============

This document describes the architecture of the SEO/GEO Framework.

Overview
--------

The framework follows a modular architecture with clear separation of concerns:

.. code-block:: text

    +-------------------+
    |   CLI Interface   |
    +-------------------+
            |
    +-------------------+
    |   Orchestrator    |
    +-------------------+
            |
    +-------+-------+
    |               |
    v               v
    +-------+   +-------+
    | Agent |   | Agent |
    |  ...  |   |  ...  |
    +-------+   +-------+

Agent System
------------

The framework includes 10 specialized agents:

1. **Orchestrator** - Central coordination and workflow management
2. **Master Copywriter** - Content generation and optimization
3. **Schema Engineer** - JSON-LD structured data generation
4. **GEO Researcher** - SERP analysis and competitor research
5. **Entity Extractor** - Named entity recognition and knowledge graph
6. **Content Generator** - Automated content creation
7. **IA Architect** - Information architecture design
8. **Media Studio** - Image prompts and media optimization
9. **Voice Search Optimizer** - Natural language query optimization
10. **Schema Graph** - Schema.org @graph construction

Data Model
----------

The framework uses an 80-column schema for comprehensive SEO data:

Core Columns
~~~~~~~~~~~~

- post_id, post_title, post_content, post_excerpt
- seo_title, meta_description, focus_keyword
- canonical_url, url_slug, schema_type, schema_markup

Extended Columns
~~~~~~~~~~~~~~~~

Organized into 10 groups:

- Research: serp_snapshot_raw, paa_extraction, competitor_missing_gaps
- Entities: primary_entity_mid, about_schema_urls, mentions_schema_urls
- Passage Optimization: bluf_paragraph, snippet_bait_block
- And more...

Processing Pipeline
-------------------

Content flows through the following phases:

1. **Phase 0**: Initialization and validation
2. **Phase 1**: Research and analysis
3. **Phase 2**: Entity extraction
4. **Phase 3**: Content generation
5. **Phase 4**: Schema creation
6. **Phase 5**: Media optimization
7. **Phase 6**: Voice search optimization
8. **Phase 7**: Quality checks
9. **Phase 8**: Final assembly
10. **Phase 9**: Output generation

Connection Management
---------------------

The framework includes connection pooling for efficient resource usage:

.. code-block:: python

    from src.connection_pool import ConnectionPool
    
    pool = ConnectionPool(max_connections=10)
    async with pool.get_connection() as conn:
        result = await conn.execute(query)

Error Handling
--------------

All agents implement retry policies with exponential backoff:

- Maximum retries: 3
- Initial delay: 1 second
- Maximum delay: 30 seconds
- Exponential multiplier: 2

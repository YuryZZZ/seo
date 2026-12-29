User Guide
==========

This guide walks you through using the SEO/GEO Framework for content optimization.

Installation
------------

Clone the repository and install in development mode::

    git clone <repository-url>
    cd seo
    pip install -e .

Configuration
-------------

The framework uses environment variables for configuration. Create a ``.env`` file::

    OPENAI_API_KEY=your_api_key
    DATABASE_URL=postgresql://user:pass@localhost/seo_db

Basic Usage
-----------

Processing Content
~~~~~~~~~~~~~~~~~~

.. code-block:: python

    from src.orchestrator import SEOGEOOrchestrator
    
    # Initialize the orchestrator
    orchestrator = SEOGEOOrchestrator()
    
    # Process content
    result = orchestrator.process_content({
        'post_title': 'My Article',
        'post_content': 'Article content here...',
        'focus_keyword': 'target keyword'
    })

Generating Schema Markup
~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

    from src.schema_engineer import SchemaEngineer
    
    engineer = SchemaEngineer()
    schema = engineer.generate_schema({
        'type': 'Article',
        'headline': 'Article Title',
        'author': 'Author Name'
    })

Voice Search Optimization
~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

    from src.voice_search_optimizer import VoiceSearchOptimizer
    
    optimizer = VoiceSearchOptimizer()
    optimized = optimizer.optimize_for_voice(
        content='Your content here',
        target_questions=['What is...?', 'How to...?']
    )

CLI Usage
---------

The framework provides a command-line interface::

    python -m src.cli process --input content.json --output result.json
    python -m src.cli schema --type Article --data article_data.json
    python -m src.cli optimize --mode voice --input content.txt

Best Practices
--------------

1. **Batch Processing**: Process multiple content items in batches for efficiency
2. **Caching**: Enable caching for repeated API calls
3. **Error Handling**: Always handle potential API errors gracefully
4. **Rate Limiting**: Respect API rate limits when processing large volumes

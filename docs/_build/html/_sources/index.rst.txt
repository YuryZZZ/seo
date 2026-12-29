SEO/GEO Framework Documentation
================================

Welcome to the SEO/GEO Framework documentation. This framework provides a comprehensive
10-agent orchestration system for SEO and Generative Engine Optimization (GEO) content
processing.

.. toctree::
   :maxdepth: 2
   :caption: Contents:

   api
   user_guide
   architecture

Overview
--------

The SEO/GEO Framework is designed to optimize content for both traditional search engines
and generative AI systems. It includes:

* **10-Agent Orchestration System** - Coordinated agents for different SEO/GEO tasks
* **80 Core Columns Schema** - Comprehensive data model for SEO content
* **Schema Markup Generation** - JSON-LD structured data generation
* **Content Quality Pipeline** - Automated content analysis and optimization
* **Voice Search Optimization** - Natural language query processing
* **Entity Extraction** - Knowledge graph integration

Quick Start
-----------

Install the framework::

    pip install -e .

Basic usage::

    from src.orchestrator import SEOGEOOrchestrator
    
    orchestrator = SEOGEOOrchestrator()
    result = orchestrator.process_content(content_data)

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`

# research_brief fields (from search-silo export_brief.py). Use ONLY these names.

- research_brief.keyword                      string
- research_brief.country                      string or null
- research_brief.generated_at                 string (UTC timestamp)
- research_brief.data_completeness            object {serp: bool, competitor_pages: bool, owned_metrics: bool, ai_citations: bool}
- research_brief.serp.engines                 object: engine name -> list of {position, url, domain, title}
- research_brief.serp.people_also_ask         list of strings (real questions shown in results)
- research_brief.serp.related_searches        list of strings
- research_brief.own.positions                object: engine name -> position or null
- research_brief.own.ranking_url              string or null
- research_brief.own.search_console           object {clicks, impressions, avg_position} or null
- research_brief.own.ai_feature_clicks        object or null
- research_brief.competitors                  list of {domain, best_position, url, word_count, h2_count, schema_types, has_author, date_modified}
- research_brief.benchmark                    object (medians of competitor page measurements)
- research_brief.gaps                         object (keywords competitors rank for and the own site does not)
- research_brief.ai_citations                 object: engine name -> {own_cited: bool, cited_domains: list}
- research_brief.missing_data                 list of strings naming inputs the brief could not collect

If a field a column needs is named in research_brief.missing_data, or is null/empty,
the column returns status INSUFFICIENT_INPUT. It never estimates.

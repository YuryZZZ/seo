# Feeding the content pipeline from search-silo

Purpose: replace research that a language model writes from nothing with measured data.
The silo is the single source of truth for search data; the content pipeline only reads it.

## Contract

1. Run the silo for a site (`python -m search_silo.jobs --config sites.json`).
2. It writes one JSON brief per keyword to `<briefs_dir>/<domain>/<keyword-slug>.json`
   and an `index.json` listing every brief with its `data_completeness` flags.
3. The pipeline loads the brief for the row's keyword before any research column runs.
4. A column may use only what the brief contains. Where the brief lists an input under
   `missing_data`, the column outputs `INSUFFICIENT_DATA: <that string>` and stops.
   It must not estimate, infer or fill in.

## Field mapping (enterprise waterfall v3.8 column IDs)

| Brief field | Feeds column | Use |
|---|---|---|
| `serp.engines.*` (ranking URLs, titles) | `L2-102` entity_and_competitor_gap_map | Who ranks; replaces model-guessed competitors |
| `competitors[]`, `benchmark` | `L2-102`, `L3-901` master_outline_multipart | Measured length, headings, schema types of ranking pages |
| `serp.people_also_ask`, `serp.related_searches` | `L2-902` query_fan_out_lattice | Real sub-questions for fan-out coverage |
| `own.search_console`, `own.ai_feature_clicks` | `L2-901` gsc_genai_surface_metrics | Real clicks, impressions, AI-feature clicks |
| `own.positions`, `own.ranking_url` | `L2-101` search_intent, `L7-608` freshness schedule | Whether to create a page or improve the existing one |
| `gaps[]` | `L3-901`, `L3-902` part_by_part_draft_plan | What the page must add to match ranking pages |
| `benchmark.common_schema_types` | `L4-910` entity_schema_graph_2026 | Schema types ranking pages actually use |
| `ai_citations` | `L2-902`, `L7-612` experiment plan | Which engines cite the site today, and who they cite instead |
| `data_completeness`, `missing_data` | `L6-501` editorial_and_factual_quality_report | Audit must fail a row whose research inputs were missing |

## Rules for the pipeline side

- Add `research_brief_path` and `research_brief_sha256` to each row so every output can be
  traced to the data it was built from.
- `L2-901` must stop describing Search Console data it was never given. With no
  `own.search_console`, it returns `INSUFFICIENT_DATA`.
- `L4-904` (proof, cases, numbers) is NOT fed by the silo. The silo holds search data, not the
  business's own evidence. That column still needs a first-party evidence input.
- Benchmarks describe pages that rank. Treat them as a floor to check against, not a recipe.

## Not covered

- Search volumes appear in the HTML report and the `keyword_volumes` table, not yet in the brief.
- The brief is per keyword and per site database; the job runner keeps one database per site.

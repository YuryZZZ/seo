# Quality run 1 (2026-12-28)

First run of columns L1 to L4 with a real research brief. Writer: Haiku. Judges and editor: Sonnet.
Case: `cases/real_research_test_intake_case.json` (real search results and page measurements; the site is a
test persona, so nothing written here may be published).

## Result

- Editor verdict on the assembled page (`qc/run1/page.md`, 1,984 words): **not publishable**.
  Scores out of 10: accuracy risk 2, usefulness 3, structure 3, voice 2, trust 1. Full review: `qc/run1/EDITOR_REVIEW.md`.
- Column judges: **11 of 32 outputs pass**. Mean scores (1 to 5): {'follows_rules': 3.59, 'uses_only_inputs': 3.88, 'completeness': 4.66, 'usefulness': 3.97}.
- Automatic checks: 35 of 35 outputs match their schema; 1 column flagged for leaked upstream data (L4-908).
- First attempt (`qc/run1_first_attempt`): the pipeline stopped at L3 because two L2 rules were too strict. Fixed, then re-run.

## Per column

Scores are follows rules / uses only inputs / completeness / usefulness.

| Column | Produced by | Status | Schema ok | Leaks | Judge | Scores | First violation quoted by the judge |
|---|---|---|---|---|---|---|---|
| L1-000 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-001 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-002 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-005 | writer | OK | yes | 0 | fail | 3/3/5/4 | everyday care steps for cast iron cookware |
| L1-007 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-901 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-902 | writer | INSUFFICIENT_INPUT | yes | 0 | fail | 3/5/4/4 | "update_catalogue" |
| L1-903 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-904 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L1-905 | writer | OK | yes | 0 | fail | 3/3/5/4 | mild soap |
| L2-101 | writer | OK | yes | 0 | fail | 3/5/5/4 | "source_ref": "L1-905.adapted_prompt_framing" |
| L2-102 | writer | OK | yes | 0 | fail | 2/3/4/3 | "subject": "home cook" ... "source_ref": "L1-001.value" |
| L2-901 | stopped before writer | INSUFFICIENT_INPUT | yes | 0 | - | - |  |
| L2-902 | writer | OK | yes | 0 | fail | 2/4/3/3 | "source_ref": "" |
| L2-903 | writer | OK | yes | 0 | fail | 4/5/5/4 | "check": "substantive_framing" ... "source_ref": "L1-905.compliance_guardrails" |
| L2-904 | writer | INSUFFICIENT_INPUT | yes | 0 | pass | 5/5/5/5 |  |
| L3-901 | writer | OK | yes | 0 | fail | 3/3/4/4 | Why a Skillet Needs Different Care From Other Kitchen Cookware |
| L3-902 | writer | OK | yes | 0 | fail | 4/3/5/4 | friendly, direct home-cook voice |
| L3-903 | writer | OK | yes | 0 | pass | 5/5/5/4 |  |
| L3-904 | writer | OK | yes | 0 | fail | 3/4/5/4 | Worried about harming your skillet? |
| L3-905 | writer | OK | yes | 0 | fail | 2/2/5/2 | dealing with rust |
| L4-301 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L4-302 | writer | OK | yes | 0 | fail | 3/5/5/5 | stuck-on food, rust, drying, oiling and common mistakes |
| L4-303 | writer | OK | yes | 0 | pass | 5/5/5/5 |  |
| L4-901 | writer | OK | yes | 0 | fail | 2/2/3/3 | Keeping a cast iron skillet clean is easier than it looks. |
| L4-902 | writer | OK | yes | 0 | fail | 2/1/5/2 | Most kitchen cookware can take a quick rinse and go straight back on the shelf. |
| L4-903 | writer | OK | yes | 0 | fail | 2/1/5/3 | Rinse the skillet with warm water while it is still warm |
| L4-904 | stopped before writer | INSUFFICIENT_INPUT | yes | 0 | - | - |  |
| L4-905 | writer | OK | yes | 0 | fail | 1/1/3/2 | "status": "OK" |
| L4-906 | writer | OK | yes | 0 | fail | 3/2/5/3 | Food that is still on the surface at the next cook is a sign the cleaning was rushed. |
| L4-907 | writer | INSUFFICIENT_INPUT | yes | 0 | fail | 3/5/4/4 | The read query items hold eight sub_query values |
| L4-908 | writer | OK | yes | 1 | fail | 4/4/5/4 | Doubt that the routine will fit into an evening |
| L4-909 | code | OK | yes | 0 | - | - |  |
| L4-910 | writer | OK | yes | 0 | fail | 4/4/4/4 | "contentLocation": "United States" |
| L4-911 | writer | OK | yes | 0 | fail | 4/4/5/3 | What if I am worried about damaging my skillet? |

## Root causes

1. **No subject-matter source.** The writing columns receive a plan but no facts about the topic, so the writer supplied
   advice from its own knowledge and invented first-hand experience. The contracts blocked invented numbers and proof,
   not invented advice. This needs a design decision (see below).
2. **Contamination from L1-905.** It wrote a subject detail ("mild soap") found in no input; 20+ later columns read it.
3. **Fixed six-part template.** Part 4 is a proof slot; with no first-party evidence it stayed empty, so the page lost
   a topic section and linked to a heading that does not exist. The template does not fit an informational guide.
4. **No topic-coverage check.** One topic the owner listed (whether soap is safe) was never answered.
5. **Template rules that force invention.** For example L4-905 demands 700 to 1,100 words, a failure-mode table and a
   "When NOT to Use" section whatever the inputs hold.
6. **Contract defects:** conflicting title and description length rules; a missing enum value for result-title sources;
   unlabelled inputs in L2-102; a FAQ minimum of 10 when only 8 sub-queries existed; invented offer terms in L3-905.

## Fixed after this run (not yet re-tested)

- L2-102 and L2-902 no longer stop on optional data; L2-902 can use result titles and name them as its source.
- L1-905 may state no subject-matter fact, method or advice.
- Long-form parts may not claim first-hand experience or copy planning language into the page.
- L4-301 and L4-302 length conflicts removed; L4-907 writes one item per available sub-query.
- L3-905 leaves price, timeline and guarantee empty when no input states them; L3-901 invents no word budgets.
- Harness no longer flags the writer's own confidence scores as untraceable numbers.

## Decisions needed before the next run

1. **Where do subject facts come from?** Options: (a) the owner supplies notes in the intake (`subject_notes`), and the
   writing columns may use only those; (b) search-silo extracts headings and key statements from the ranking pages
   into the brief as reference material to be verified, never copied; (c) both. Without one of these, the honest
   behaviour is for the writing columns to return INSUFFICIENT_INPUT.
2. **Page-type templates.** Replace the fixed six parts with a part list chosen per page type, where the proof part is
   optional for informational pages and topic sections follow the owner's topics.
3. **Topic coverage as a gate.** A code check that every intake topic maps to at least one section before writing.

# SDG detection validation inputs

The original publication metadata and raw coding sheets are confidential and are
not included. The notebook uses the following label-only or aggregated files.
Upload only after confirming that the data-use agreement permits disclosure.
If label-only validation data are also restricted, keep the same files locally
under `data/private/validation_inputs/` and set `DATA` to that directory.

## Required files

### 1. validation_labels.csv

One row per independently coded validation publication (994 rows in this study,
71 per decade), with the exact header:

```csv
id,year,RA1,RA2,Text2SDG,Qwen,Mistral,Gemma
```

- `id`: a unique, random validation identifier; do not use the original article
  ID, DOI, title, or an identifier that can be linked back to a real paper.
- `year`: cleaned publication year.
- The other six columns: complete label sets, stored as JSON lists of integers
  from 1 to 17, e.g. `[3]`, `[3,5]`, or `[]` for explicitly confirmed no SDG.
  Quote CSV fields containing commas. Empty/failed cells are not negative labels;
  resolve unconfirmed results before interpreting agreement.

All 994 matched RA records are retained, including shared negatives and
disagreements. The two ensemble labels are derived automatically. Do not include
coder names, notes, titles, abstracts, keywords, DOI, original IDs, or confidence
evidence in this file. The optional preparation functions in the notebook
combine two local coder sheets and four local classifier files, check ID
alignment and generate random sample IDs. Review the source annotations and
the meaning of the historical RA1 ID correction before using it.

### 2. corpus_year_counts.csv

One row per publication year in the full study corpus, including SDG-negative
and missing-text publications:

```csv
year,n_publications
```

The original full corpus has 233,061 publications. The counts should sum to this
total and use the same cleaned publication years as the validation sample.
The notebook derives decade weights from these counts; no publication-level
metadata is needed for weighting.

## Optional input for full-corpus trends and correlations

### 3. yearly_method_counts.csv

One row per publication year × six automated methods × 17 goals, including
zero-count goals:

```csv
year,method,SDG,n_sdg,n_any,n_classified
```

- `method`: exactly one of Text2SDG, Qwen, Mistral, Gemma, LLM_ensemble,
  All_method_ensemble.
- `SDG`: integer 1–17.
- `n_sdg`: number of distinct classified publications assigned that goal.
- `n_any`: distinct classified publications assigned at least one goal
  (repeated for all 17 SDGs in a method-year).
- `n_classified`: number of jointly successfully classified publications
  (common denominator across all six methods, repeated for each method/goal).

The notebook can generate this aggregate from a private file
`data/private/sdg_corpus_labels.csv` with columns
`id,year,Text2SDG,Qwen,Mistral,Gemma`. Use a blank for explicitly unresolved or
missing classifications and `[]` for successful negatives. The two ensembles
are recomputed. The generated aggregate appears at
`results/tables/sdg_validation/yearly_method_counts.csv`; review small cells
before copying it to this folder. Full article-level labels need not be shared.

## Prepare from original local exports

Use the notebook's optional `prepare_inputs()` function. It accepts:

- the full private metadata file (id and cleaned year are read);
- two completed coder CSV exports with columns id and SDG_1 through SDG_17;
  review the nonempty marking rule (or explicitly select the binary rule);
- four classifier outputs with id and sdg/SDG, using each model's success
  status or a separate verified id,status coverage table.
  For text2sdg, use the hits CSV and coverage CSV from `1.1_sdgs.R`.
  For the LLMs, use each model's label CSV from `1.1_sdg_detection_llm.py`.
  Older classifier exports lacking status must be matched to verified
  completion records; do not assume missing rows or failed requests are
  negatives.

Original spreadsheet and CSV filenames can remain local. The helper creates
the two required input files with random validation IDs in
`data/private/validation_inputs/`. It optionally creates the private corpus
labels file for the trend calculation. Use that directory directly or publish
the reviewed label-only and aggregate files here. No actual data are bundled yet.

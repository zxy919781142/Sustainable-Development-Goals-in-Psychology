# Country-level aggregate input (pending)

Upload only reviewed aggregate tables here, never article IDs, author names,
affiliation strings, titles, abstracts, or DOI-level records. The analysis
uses author-affiliation countries, **not study locations**. The principal
country analysis is restricted to 1988–2022, as in the original notebook;
the coverage input retains 1894–2022 for checking missingness.

Required two files:

`country_year_sdg_counts.csv`

```csv
year,country,SDG,n_publications,n_classified,n_any,n_sdg,w_publications,w_classified,w_any,w_sdg
```

One row per observed year and ISO3 country, for each goal 1–17 (including
zero goal counts). Whole counts are unique papers associated with the country.
The same paper may be counted in multiple countries. All four fractional
counts use the same country weight per paper: number of recorded author-country
occurrences for that country divided by all known author-country occurrences
for that paper. This reproduces the intended occurrence-based weighting of the
original notebook. If the source already deduplicates countries, the weight is
equal across distinct countries; do not describe it as an author share in that
case. Unknown/blank entries are excluded from the weight denominator. Totals,
classified and any-SDG counts repeat across the 17 goals; they count papers
once, not goal assignments. Classified means a complete three-LLM ensemble
result. A classified paper with no assigned goal is a negative.

`country_coverage.csv`

```csv
year,n_publications,n_classified,n_any,n_country,n_classified_country,n_any_country
```

One row per year 1894–2022. The first three counts match the annual SDG data.
The last three count unique papers with at least one known affiliation country
among all, classified, and SDG-related publications, respectively. They are
not sums of whole country counts.

## Two-file workflow: article pickle and study country

If you have the original article DataFrame and study-location table, you do
not need to prepare aggregate input CSVs manually. Store the two local files
under the Git-ignored private directory:

- `data/private/article_SDG.pkl`: one record per publication with
  `id,year,SDG,SDG_paper` (year_clean is also accepted; DOI is ignored).
  SDG may contain a list, a single goal, or a blank value.
- `data/private/Study_ctr.csv` (or a trusted .pkl): `id,study_country`.
  Multiple study locations are semicolon-separated; repeated locations and
  repeated publication-location pairs are deduplicated.

Only load pickles you created or otherwise trust. Run:

```sh
python code/processing/1.5_country.py --articles-pkl data/private/article_SDG.pkl --study-countries data/private/Study_ctr.csv
```

This automatically extracts local article-study-country metadata, and creates
`annual_sdg_counts.csv`, `country_year_sdg_counts.csv`, `country_coverage.csv`
and aggregate result tables in `data/private/study_country_aggregates/`.
The study-country counts use equal weights across distinct recorded study
locations. They describe study locations, not author affiliations, and absence
of a recorded study location is a coverage limitation, not evidence that a
paper studies no country.

If the same article pickle also includes `author_countries`, the processing
script automatically generates separate affiliation-country aggregates and
results under `data/private/trend_aggregates/`. No third data file is required.
Without that column, author-affiliation country counts and coverage are not
recoverable from Study_ctr. Do not mix the two kinds of country counts.

A binary SDG_paper field does not necessarily distinguish successful negative
classifications from failed/missing classifications. If classification status is
available, include `status` or `classified` in the same pickle; alternatively
SDG_paper may use missing values to explicitly mark unclassified publications.
If the flag contains only zeros and ones and there is no explicit status, the
two-file workflow still computes total and positive counts, but leaves
classified counts and rates blank. The optional --confirm-zero-is-classified
flag should be used only if every zero is a confirmed successful negative.
Never use it to force agreement with the manuscript.

All outputs stay local until disclosure review. In this two-file mode, all
result tables are generated directly without uploading input CSVs or using the
aggregate-mode analysis notebook. Reviewed study-location results may be
published separately under study_country, not in the affiliation-country folder.
The annual aggregate with complete classification coverage can be placed in
data/trends/ if it matches the intended corpus and sharing is permitted.

## Generate from your local confidential data

From the repository root, install `pandas numpy pycountry`. Keep your
original publication metadata at `data/articles_meta.csv` (or use
`--metadata`). Only the following fields are read: `id,year,author_countries`.
`year_clean` is accepted instead of `year`. The metadata may contain other
columns; they are ignored. IDs must identify the same publications as the SDG
table. All publications, including those without countries or classifications,
must be included in the metadata.

### Existing LLM ensemble output

```sh
python code/processing/1.5_country.py --metadata data/articles_meta.csv --labels results/sdg_llm/ensemble_labels.csv
```

The ensemble output contains `id,status,SDG,votes` (votes are not used).
A blank SDG with status ok indicates a successful negative classification.
Failed/incomplete/missing-text classifications are unclassified; they are
included in all-publication totals, not in classified totals.

### Existing exploded SDG table

If you already have the publication–SDG table from the earlier trend analysis,
save it locally as `data/private/article_SDG_explode.csv`. The script reads
`id,year_clean,SDG` (or `year`); extra fields such as year_pub, category and
year_category_pub are ignored. Multiple goals occupy multiple rows.
Duplicate publication–goal pairs are counted once. Blank SDG values alone do
not reveal classification success, so supply `status` (or a Boolean
`classified`) in the table or separately in `data/private/classification_status.csv`.

```sh
python code/processing/1.5_country.py --metadata data/articles_meta.csv --sdg-table data/private/article_SDG_explode.csv --classification-status data/private/classification_status.csv
```

The status file requires `id,status` with values ok, missing_text, incomplete,
or failed, or `id,classified` with True/False or 1/0. Include an explicit status
for every ID in the exploded table; a confirmed classified ID must have a
positive goal row or one blank-SDG row. Do not mark missing inference
results as classified. Integer-formatted IDs such as 1.0000 and 1 are harmonized.
Year values in the two sources are checked for consistency.

### Outputs

All four CSVs are generated under the Git-ignored directory
`data/private/trend_aggregates/`:

- `article_countries.csv` — one row per publication: id, year, author_countries.
  This is private and can be reused as --metadata for later analyses.
- `annual_sdg_counts.csv` — aggregate annual trend input.
- `country_year_sdg_counts.csv` — aggregate country/year/goal input.
- `country_coverage.csv` — aggregate affiliation coverage input.

To extract only the private metadata without any classification data:

```sh
python code/processing/1.5_country.py --metadata data/articles_meta.csv --metadata-only
```

Resolve unexpected country names locally before rerunning. Former states cannot
automatically be assigned to a single successor country. The normalizer
distinguishes COG/COD, VIR/USA and PRK/KOR; Kosovo uses XKX.

Check the newly generated annual counts against
`data/trends/annual_sdg_counts.csv` or the published manuscript. If they differ,
investigate source data and classification coverage. Review sparse aggregates
for disclosure risk before uploading. Only the two reviewed country aggregate
CSVs belong in `data/country/`; the reviewed annual aggregate belongs in
`data/trends/`. Never upload article_countries.csv or other ID-level data to
the public repository. If disclosure restrictions prevent sharing an exact sparse
aggregate, keep it local and document the limitation.

Then run `python code/analysis/1.2_sdg_trends_country.py` for public aggregate
analysis. No separate text2sdg, individual LLM results, citations, gender fields,
or study-country data are needed.

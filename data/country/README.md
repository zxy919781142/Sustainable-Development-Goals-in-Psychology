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

## Generate from your local confidential data

From the repository root, install `pandas numpy pycountry`. Keep your
original publication metadata at `data/articles_meta.csv` (or use
`--metadata`); the script reads only `id,year,author_countries`. Supply the
output of the existing LLM-processing script, `results/sdg_llm/ensemble_labels.csv`
(or use `--labels`). It has `id,status,SDG,votes` (votes are not used here).
A blank SDG with status ok is a classified negative; failed/incomplete/missing
text is unclassified. Missing label IDs are also unclassified.

```sh
python code/analysis/1.2_sdg_trends_country.py --prepare-private --metadata data/articles_meta.csv --labels results/sdg_llm/ensemble_labels.csv
```

This writes three aggregate inputs and aggregate result tables in the Git-ignored
directory `data/private/trend_aggregates/`. Resolve any reported unrecognized
country names locally, using a documented mapping. Former states cannot
automatically be assigned to a single successor country. The normalizer
distinguishes COG/COD, VIR/USA and PRK/KOR; Kosovo uses XKX.

Check that the newly generated annual counts equal the existing
`data/trends/annual_sdg_counts.csv` before uploading the two country files.
If they differ, investigate differences in classification coverage, metadata,
or the ensemble version. Review aggregate cells for disclosure risk (especially
small cells) before publishing; do not upload private files. If disclosure
restrictions prevent sharing an exact sparse aggregate, keep it local and
document the limitation rather than replacing suppressed counts with zero.

If using the historical combined-methods DataFrame, recover publication IDs,
successful classification status, and the final LLM_ensemble labels. Export
one row per positive SDG, or one blank-SDG row for a confirmed classified
negative or an unclassified paper. Do not infer success solely from an empty
list if inference failures were also converted to empty lists. Export
`year_clean` as `year` if needed. No separate text2sdg or individual LLM
results, citations, gender fields, or study-country data are needed here.

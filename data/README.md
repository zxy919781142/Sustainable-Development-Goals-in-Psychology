# Replication data

## Data availability

Due to confidentiality and data-use restrictions, the original publication-level
dataset cannot be shared publicly. The scripts and input schema are provided so
researchers with authorised access to comparable data can reuse the workflow.
No original records, author names, abstracts, or private credentials are included.

The publication metadata are organised as a table indexed by a unique publication
identifier, `id`. When exporting a CSV, include the index as a named column:

```csv
id,DOI,year,author_countries,title,type,abstract,keywords,journal
```

This is a description of the structure only, not a dataset.

| Field | Description |
| --- | --- |
| `id` | Unique publication identifier (index; export as a column) |
| `DOI` | Digital Object Identifier, when available |
| `year` | Publication year |
| `author_countries` | Author-affiliation countries as recorded in the source metadata |
| `title` | Publication title |
| `type` | Publication or document type |
| `abstract` | Publication abstract |
| `keywords` | Publication keywords, when available |
| `journal` | Journal title |

Both the text2sdg and LLM SDG detection workflows use only `id`, `title` and `abstract` from this table;
the other fields support downstream processing and analysis. Missing titles or
abstracts are marked as missing input rather than negative SDG classifications.

## Additional local inputs

- **Gender inference:** The separate, non-public `author_names.csv` must include
  `id` and the semicolon-separated `author_first_names` in authorship order.
  A local Genderize lookup must contain `first_name` and `gender` (or `Gender`).
  These fields are not part of the metadata schema above.
- **Journal mapping:** An optional saved APA subject lookup contains `journal`
  and `category`. If available, `journal_other_title` in the article input
  provides semicolon-separated alternative titles.
- **Citation retrieval:** The original `DOI` column is required.

Keep private auxiliary inputs under `data/private/` and raw article-level
metadata at `data/articles_meta.csv` (both ignored by Git). The default R
outputs are under `results/processing/`, also ignored by Git. Use only data and
endpoints that you are authorised to access. Never publish author names or
article-level output unless its disclosure is explicitly permitted.

For SDG validation and classifier comparison, see [validation input schemas](validation/README.md).

## Two input files for trend and study-country analysis

Place the following files directly in this data directory:

| File | Required columns |
| --- | --- |
| article_SDG.pkl | id, year (or year_clean), SDG, SDG_paper |
| Study_ctr.csv (or Study_ctr.csv.gz / Study_ctr.pkl) | id, study_country |

The article pickle must contain one record per publication, including papers
without an SDG or a study location. DOI and other metadata are ignored.
Study_country can contain multiple semicolon-separated locations; repeated
publication-location pairs and normalized aliases are deduplicated.
Study countries have equal fractional weights within each publication.
They do not represent author affiliations; author_countries is not required.
Only load pickle files you created or otherwise trust.

Install pandas, numpy and pycountry, then run from the repository root:

```sh
python code/processing/1.5_country.py
```

The two named inputs are ignored by Git because they contain non-public
publication-level IDs. No additional directory or intermediate data file is
created by this workflow. Aggregate output tables appear directly in
results/tables/sdg_trends/ and results/tables/study_country/. Review the
aggregates before public sharing, especially sparse cells.

If SDG_paper contains only binary zeros and ones, and the original workflow
converted unclassified publications to zero, classification coverage cannot
be recovered. Include status or classified within the same article pickle,
or use an explicitly missing SDG_paper flag for unclassified publications.
Otherwise the analysis leaves classified counts and rates blank, while
reporting total and SDG-positive counts. Use --confirm-zero-is-classified
only when every zero is a confirmed successful negative. No third file is
required.

## Gender analysis input

Reuse data/article_SDG.pkl from the trend analysis. No additional annual SDG data, country data, citation data or publication text are needed.

Place one combined local CSV at data/article_gender.csv or data/article_gender.csv.gz, containing:

```csv
id,variant,female_first,female_last,female_percent,n_authors,category
```

One row per publication and variant. Use variant=no_threshold for the baseline and variant=threshold_070 for the >=0.70 sensitivity analysis. female_first and female_last are Boolean or 0/1; female_percent is a fraction between zero and one; n_authors is the author count. Preserve missing values. category is optional for trends, but required for subfield decomposition (SI Table 6) unless it is in article_SDG.pkl. year or year_clean is accepted for crosschecking but is not required. No names are needed. Both variants should use the same underlying gender-inference source.

If the baseline processing output results/processing/gender.csv exists, the analysis reads it automatically when the combined file is absent. A separate data/article_gender_threshold.csv or results/processing/gender_threshold.csv is accepted for the threshold version; the baseline/threshold CSVs need not contain a variant column when separate. The original R script produces baseline indicators only, so a threshold version is needed for Table 5 and SI Figure 8 unless already available. If absent, these results are skipped rather than fabricated. When both variants are in the combined file, no separate threshold input is required.

Run python code/analysis/1.3_gender_analysis.py. It writes aggregate tables directly in results/tables/gender/. The article-level gender inputs are ignored by Git. Review aggregate outputs before disclosure. If SDG classification status is unavailable, the no_recorded_sdg group is not a confirmed negative group. Table 5 uses overlap-aware paper-level uncertainty rather than independent-sample tests, so its p-values may differ from the original SI.

Gzip is detected from the file signature, so a gzip-compressed file named article_gender.csv also works. The trend analysis automatically checks the existing validation yearly_method_counts.csv and uses LLM_ensemble year-level classified counts only if the positive counts and year/goal keys match the article pickle. These counts do not identify which publications were classified, so country-specific denominators and confirmed non-SDG gender comparisons still require publication-level status. Historical and regional study locations are retained under documented LOC_ codes rather than arbitrarily assigned to contemporary states. Unknown locations are excluded from country coverage.

## Journal and citation analysis

Reuse `data/article_SDG.pkl` and `data/article_gender.csv` (or its gzip
equivalent) from the trend and gender workflows. Use the existing
`no_threshold` gender variant and its final journal subject category.
No separate SDG trend, author name, title, abstract, country or SDG-method file
is required for this notebook.

One additional input is needed for full journal/citation analysis:
`data/article_journal_citation.csv.gz` (or `data/article_journal_citation.csv`).

```csv
id,journal,has_doi,n_citations,IF,IF_5y
```

- Exactly one row per corpus publication, with the same IDs as the SDG pickle.
- `journal`: consistently standardized journal title or stable journal identifier.
  Missing journal is allowed. Use one stable identifier across historical aliases
  where the original study treats them as the same journal.
- `has_doi`: true/false (or 1/0), not the DOI itself.
- `n_citations`: nonnegative integer for verified citation counts, including
  explicit zero-citation records; blank if retrieval failed, is unavailable or
  cannot be verified. Do not equate absence from the API with zero.
- `IF`, `IF_5y`: optional archived impact factors; include them if these are
  needed as covariates in subsequent regressions. Use the original snapshots,
  not current journal metrics.

If the final article-level citation table already has corrected counts and
standardized journal names, export the minimal input locally (example using the
original notebook variable; verify the counts first):

```python
source = article_citation_1_new.copy()
source["has_doi"] = (
    source["DOI"].astype("string").str.strip().str.lower()
    .fillna("").map(lambda x: x not in {"", "nan", "none", "null", "na"})
)
cols = ["id", "journal", "has_doi", "n_citations"]
cols += [c for c in ["IF", "IF_5y"] if c in source.columns]
assert source["id"].notna().all() and source["id"].is_unique
source[cols].to_csv("data/article_journal_citation.csv.gz",
                    compression="gzip", index=False)
```

When preparing citation counts from the raw archived records, count distinct
citing publication identifiers per cited DOI; an explicitly verified
zero-citation record is zero. Positive-status rows without usable citing
identifiers need verification, not a fallback to raw row counts. Normalize DOI
case and prefixes before matching. Check conflicting statuses and missing
records. The coverage counts must be recalculated from unique corpus IDs after
joining; unique DOI counts and publication counts are not interchangeable.

Run `python code/analysis/1.4_journal_citation_analysis.py --category-only`
for the category publication counts from existing inputs, or
`python code/analysis/1.4_journal_citation_analysis.py` for the complete
workflow. Alternatively open the associated notebook. Requires pandas, numpy,
and matplotlib. Results are saved under
`results/tables/journal_citation/` and `results/figures/journal_citation/`.
The full workflow generates coverage overall/by year/by decade, journal and
category counts, journal-year SDG 3 counts, raw and normalized citation
summaries by year/period and SDG status/individual goal, and the DOI availability
figure. Journal-year SDG 3 counts support a fixed-journal sensitivity analysis
once the original journal set is specified; they do not choose that set.
The script also returns two in-memory frames (one row per publication and
one row per assigned publication–goal) for subsequent models, without writing
article-level outputs. It does not fit regressions or reproduce legacy
text2sdg feature/keyword tables. Normalization uses all publications with
available counts within the same year/category, including known zeros, before
any gender filtering. All-zero reference groups and missing categories have
undefined normalized scores. Unclassified papers in the existing SDG pickle
cannot be identified individually; zero SDG status means no recorded SDG.

The new minimal input is still publication-level data. Keep it local unless
its release is authorized. Review aggregate outputs before disclosure.

### Standardized journal and normalization check

Prefer `journal_processed` (rename to `journal` when exporting, or retain it and the analysis will prefer it). Missing standardized journal mappings remain missing; journal counts refer to mapped journal names represented in the corpus. Export all corpus IDs, including zero and unavailable citation counts. An optional `norm_cit_score` column is independently recalculated and compared in `citation_normalization_audit.csv`; this column is never used as the reference or final score. The workflow also writes SDG-status citation coverage and overall goal/status citation summaries. Comparison of uploaded counts with original API statuses requires the archived retrieval records.

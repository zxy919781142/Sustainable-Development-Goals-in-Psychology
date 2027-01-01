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
| Study_ctr.csv (or Study_ctr.pkl) | id, study_country |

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

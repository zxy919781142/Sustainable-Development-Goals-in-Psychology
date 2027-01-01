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

The annual trend aggregate should be placed in `data/trends/` after disclosure review. Other aggregated replication datasets can also be added after disclosure review.

For SDG validation and classifier comparison, see [validation input schemas](validation/README.md). De-identified validation labels may be shared only if permitted; otherwise use the local private input directory.

For annual SDG trends, see [trend inputs](trends/README.md); for affiliation-country analysis, see [country inputs](country/README.md).

For local country metadata extraction and aggregate preparation, use `code/processing/1.5_country.py`. The resulting article-level `article_countries.csv` is restricted to the ignored private directory; only reviewed aggregate tables may be shared.

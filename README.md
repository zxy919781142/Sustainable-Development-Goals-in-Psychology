# Sustainable Development Goals in Psychology: A Century of Progress in Publications

This repository contains processing and analysis code for a study of 233,061 APA-indexed publications spanning 1894–2022.

## Repository structure

| Path | Purpose |
| --- | --- |
| `code/processing/1.1_sdgs.R` | Independent SDG detection with the text2sdg package (comparison and validation) |
| `code/processing/1.1_sdg_detection_llm.ipynb` | Notebook for configuring and running the three-model LLM workflow |
| `code/processing/1.1_sdg_detection_llm.py` | Reusable Python implementation (classification, checkpoints, and ensemble) |
| `code/processing/sdg_prompt_v4.txt` | Original SDG classification prompt |
| `code/processing/1.2_gender.R` | Author gender inference and article-level indicators |
| `code/processing/1.3_journals.R` | APA journal subject-category mapping |
| `code/processing/1.4_citations.R` | Citation retrieval from OpenCitations |
| `code/processing/1.5_country.py` | Study-country and SDG trend aggregation from the two local source files |
| `code/analysis/1.1_sdg_detection_quality_check.ipynb` | Human/automated SDG validation, weighted agreement, reliability, and classifier trend comparison |
| `code/analysis/1.2_sdg_trends_country.ipynb` | Annual SDG trends and study-country analysis |
| `code/analysis/1.2_sdg_trends_country.py` | Command-line entry point for the two-file analysis |
| `code/analysis/1.3_gender_analysis.ipynb` | Gender trends and supplementary gender comparisons |
| `code/analysis/1.3_gender_analysis.py` | Reusable article-level gender aggregation |
| `code/analysis/1.4_journal_citation_analysis.py` | Journal counts, citation coverage and normalized citation summaries |
| `code/analysis/1.4_journal_citation_analysis.ipynb` | Notebook entry point for journal and citation analyses |
| `data/` | Aggregated replication datasets and documented [validation input schemas](data/validation/README.md) (data pending upload) |
| `results/figures/` | Study figures (pending upload) |
| `results/tables/` | Study tables (pending upload) |

## Data availability and input structure

Due to confidentiality and data-use restrictions, the original publication-level
dataset cannot be shared publicly. The code and expected input structure are
provided for researchers with authorised access to comparable data.

The metadata table is indexed by `id`; export the index as a named column in a
CSV. The complete input schema is:

```csv
id,DOI,year,author_countries,title,type,abstract,keywords,journal
```

This is a header only; it contains no publication records. SDG detection uses
`id`, `title` and `abstract` only. See [data documentation](data/README.md)
for field descriptions and additional private inputs. Store the metadata as
`data/articles_meta.csv` or configure a local path. Missing title or abstract
records are not negative SDG classifications. Aggregated replication datasets
are pending upload.

## SDG detection with open-weight LLMs

The LLM ensemble is the primary SDG detection method. The text2sdg package is retained as a separate comparator for the validation analysis.

Python 3.10+ and an OpenAI-compatible inference service are required.
No third-party Python packages are needed for the command-line script.
Jupyter is optional for the notebook. The three model families used in the paper
are Gemma-4-31B, Qwen3.8-27B, and Mistral-Medium-3.5-128B. Their exact serving
IDs can be configured for the local deployment.

Set these environment variables in your shell before starting Python/Jupyter.
Example for a local inference deployment (replace ports with your own):

```sh
export GEMMA_BASE_URL=http://localhost:8000/v1
export QWEN_BASE_URL=http://localhost:8001/v1
export MISTRAL_BASE_URL=http://localhost:8002/v1
```

Optional per-model settings: `GEMMA_MODEL`, `QWEN_MODEL`, `MISTRAL_MODEL`,
and `GEMMA_API_KEY`, `QWEN_API_KEY`, `MISTRAL_API_KEY`. A shared
`LLM_BASE_URL` and `LLM_API_KEY` may be used instead.
Use the exact model IDs and revisions from the study when replicating it;
different weights or serving configurations may yield different results.
Qwen-specific non-thinking and JSON-output options are enabled by default;
`--qwen-basic` disables those options for incompatible servers.

Start with a small smoke test, then process the full corpus:

```sh
python code/processing/1.1_sdg_detection_llm.py --input data/articles_meta.csv --output results/sdg_smoke --limit 10 --workers 2
python code/processing/1.1_sdg_detection_llm.py --input data/articles_meta.csv --output results/sdg_llm --batch-size 1000 --workers 20
```

The original prompt is retained verbatim. Each model receives the title and
abstract, uses temperature 0, up to 1,500 output tokens, and up to three attempts.
The model output is validated before it is saved. The original prompt includes a
minimum-confidence instruction for empty output; there is no additional
post-processing confidence cutoff for the LLM ensemble.

The output directory contains three label CSVs, model-specific checkpoint
directories, and `ensemble_labels.csv`. The latter contains article ID, status,
SDG number and vote count. A goal is assigned when at least two of the three
models assign it. Only complete three-model classifications are used for voting;
a failed model is not silently treated as a negative. A blank SDG with status
`ok` means no assigned goal. Missing text and incomplete classifications are
explicitly marked. Running the same command again resumes successful batches and
retries failed papers; use a different output directory if input or model settings
change. Do not run multiple processes targeting the same output directory.

## SDG detection with text2sdg

The standalone R script runs the package classifier separately from the LLM
ensemble for comparison and validation. Install R (4.2+) and `text2sdg`,
`readr` and `dplyr` locally. Use the same package version and input sample
as in the original analysis when reproducing the results.

```sh
Rscript code/processing/1.1_sdgs.R data/articles_meta.csv results/processing/sdgs.csv 1000 2
```

Supply the validation sample CSV instead of the full metadata file if reproducing
the comparison on that sample. The final arguments set batch size and the number
of workers. The script uses title and abstract only, processes all eligible
records, and writes SDG hits and a separate coverage file. Missing text is
distinguished from a successful classification without an SDG. Outputs are local,
article-level data and must not be published without authorisation.

## Additional processing scripts

Install R (4.2+) and the required packages locally before running:

```r
install.packages(c("readr", "stringr", "rvest", "xml2", "httr2", "dplyr", "text2sdg"))
```

Run from the repository root with authorised inputs:

```sh
Rscript code/processing/1.2_gender.R data/private/author_names.csv data/private/genderize.csv results/processing/gender.csv
Rscript code/processing/1.3_journals.R data/articles_meta.csv data/apa_journal_categories.csv results/processing/journals.csv
Rscript code/processing/1.4_citations.R data/articles_meta.csv results/processing/citations 1000
```

- **Gender inference:** The original article-level implementation used the
  Genderize lookup, despite loading GenderAPI as well. The revised code
  preserves that calculation and its treatment of unknown authors. It reads a
  local author-name table and a local lookup; no author names are sent to any API
  or exported. It infers name-associated categories, not self-reported gender.
  The original lookup snapshot is required to reproduce exact results.
- **Journal mapping:** Use a saved APA journal/subject snapshot for exact
  replication, or obtain the current public listing when it is missing. Direct
  matches and alternative titles are checked first. Ambiguous aliases are marked
  unresolved. Optional LLM fallback requires `JOURNAL_LLM_BASE_URL` (ending
  in `/v1`), `JOURNAL_LLM_MODEL` and, if required, `JOURNAL_LLM_API_KEY`.
  Only the journal title and candidate categories are sent to the configured
  service. Record the original model and settings if reproducing the fallback.
  The live APA directory may change; a complete saved lookup is preferred.
- **Citations:** Uses the documented [OpenCitations Index v1 API](https://api.opencitations.net/index/v1/)
  with an optional `OPEN_CITATIONS_TOKEN` provided via the authorization
  header. Set `OPEN_CITATIONS_BASE_URL` to an alternative compatible
  citation endpoint if needed (no embedded credentials). The code deduplicates
  citing DOIs, resumes saved batches and writes both citation records and DOI
  retrieval status. It selects explicitly sourced COCI records and marks
  unprefixed results as source-unverified. Empty responses and request failures
  are not treated as zero citations. The current service may have different
  coverage from the original COCI retrieval; use archived results or the
  original compatible endpoint for numerical replication.

Private input files, article-level processing outputs and model checkpoints are
excluded from Git tracking. Only upload reviewed, shareable aggregated results.
The revised R scripts have been statically reviewed but have not been executed
against the original data or live APIs in this update.

## SDG detection quality check

Open [`code/analysis/1.1_sdg_detection_quality_check.ipynb`](code/analysis/1.1_sdg_detection_quality_check.ipynb) in Jupyter. Install `pandas`, `numpy`, `matplotlib`, and `seaborn` in your Python environment. The notebook requires the de-identified `data/validation/validation_labels.csv` and aggregate `data/validation/corpus_year_counts.csv`; optionally provide aggregate `yearly_method_counts.csv` for full-corpus trend analyses. The notebook includes private-input preparation helpers and writes aggregate tables and figures under `results/tables/sdg_validation/` and `results/figures/sdg_validation/`. See [the input documentation](data/validation/README.md) for exact schemas and confidentiality requirements. The workflow was exercised with synthetic data; original results still require the actual labels and year counts.

## SDG trends and study-country analysis

Install pandas, numpy and pycountry. Place the two author-authorized local
inputs directly in data/ (the repository ignores their filenames):

- data/article_SDG.pkl (a trusted pandas DataFrame pickle)
- data/Study_ctr.csv (or data/Study_ctr.pkl, a trusted pickle)

Run `python code/processing/1.5_country.py` (equivalently, open the trend
analysis notebook or run `python code/analysis/1.2_sdg_trends_country.py`).
The workflow generates only aggregated CSVs in results/tables/sdg_trends/
and results/tables/study_country/. No intermediate files or aggregate inputs
are needed under data/. Study locations are not author affiliation countries.
See [data documentation](data/README.md) for exact schema, classification
coverage, and data-sharing notes.

## Gender analysis

Run `python code/analysis/1.3_gender_analysis.py` or open the associated notebook. It uses `data/article_SDG.pkl` and `data/article_gender.csv` (or `.csv.gz`) (or the existing `results/processing/gender.csv`), and reuses the annual SDG trend results when consistent. No study-country input or separate SDG trend dataset is needed. A combined gender input may contain `no_threshold` and `threshold_070` variants; retaining `category` enables subfield decomposition. See [data documentation](data/README.md) for precise fields. Only aggregate outputs are written to `results/tables/gender/`.

The common CSV reader detects gzip compression by file signature, including compressed files named `.csv`. The annual trend workflow can reuse verified year-level LLM classification totals from the existing `data/validation/yearly_method_counts.csv`; no additional trend input is needed. Publication-level classification status cannot be restored from aggregate counts.

## Journal and citation analysis

Reuse the existing SDG and gender inputs and add `data/article_journal_citation.csv.gz` (or `.csv`) for journal names/IDs, DOI availability and verified citation counts. See [data documentation](data/README.md#journal-and-citation-analysis) for the minimal schema and export instructions. Run `python code/analysis/1.4_journal_citation_analysis.py` or open the associated notebook. `--category-only` runs without the additional file. Outputs are aggregate tables and the coverage figure. Category counts have been checked with the existing corpus; the full citation workflow has been tested with synthetic inputs only.

The journal/citation workflow also checks the optional supplied `norm_cit_score` against an independent reconstruction and reports discrepancies and missing reference groups. Standardized journal mappings are preferred; incomplete journal mappings are not treated as distinct journals. The analysis has been run successfully with a complete corpus-level journal/citation input; raw citation retrieval accuracy still requires the source archive.

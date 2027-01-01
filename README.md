# Sustainable Development Goals in Psychology: A Century of Progress in Publications

This repository contains processing and analysis code for a study of 233,061 APA-indexed publications spanning 1894–2022.

## Repository structure

| Path | Purpose |
| --- | --- |
| `code/1.1_sdgs.R` | SDG detection using the text2sdg package |
| `code/1.1b_sdg_detection_llm.ipynb` | Notebook for configuring and running the three-model LLM workflow |
| `code/1.1b_sdg_detection_llm.py` | Reusable Python implementation (classification, checkpoints, and ensemble) |
| `code/sdg_prompt_v4.txt` | Original SDG classification prompt |
| `code/1.2_gender.R` | Author gender inference and article-level indicators |
| `code/1.3_journals.R` | APA journal subject-category mapping |
| `code/1.4_citations.R` | Citation retrieval from OpenCitations |
| `tests/test_sdg_detection.py` | Offline tests for the LLM detection workflow |

## Data and results

The input publication metadata are not bundled in this repository. Supply a CSV
with unique, nonempty `id` values and `title` and `abstract` columns.
The default input location in the notebook and R script is
`data/articles_meta.csv`; a custom path can be supplied. Records without a
title or abstract are tracked as missing text, not as SDG-negative.
Do not commit restricted publication-level metadata, private credentials, or
model checkpoints containing article text or evidence excerpts. Aggregated
replication results are not included in this update.

## SDG detection with text2sdg

R 4.2+ with the packages `readr`, `dplyr` and `text2sdg` installed.
From the repository root:

```sh
Rscript code/1.1_sdgs.R data/articles_meta.csv results/sdgs.csv 1000 2
```

The last two arguments are batch size and number of workers. The code processes
all eligible articles rather than a fixed sample. It exports package hits
(including the paper ID) and a separate coverage file `sdgs_coverage.csv`.
Record the installed package version when reproducing an analysis.

## SDG detection with open-weight LLMs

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
python code/1.1b_sdg_detection_llm.py --input data/articles_meta.csv --output results/sdg_smoke --limit 10 --workers 2
python code/1.1b_sdg_detection_llm.py --input data/articles_meta.csv --output results/sdg_llm --batch-size 1000 --workers 20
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

Run offline tests:

```sh
python -m unittest discover -s tests -v
```

These tests verify parsing, mocked inference requests, failure handling,
batch coverage, resumption and voting; they do not require model weights or
the original publication data. The other R analysis scripts are retained from
the existing repository and have not been revised or validated in this update.

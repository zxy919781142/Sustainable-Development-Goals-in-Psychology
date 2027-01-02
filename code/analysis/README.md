# Analysis

- [`1.1_sdg_detection_quality_check.ipynb`](1.1_sdg_detection_quality_check.ipynb): compares text2sdg, the three LLMs and both voting ensembles against independent human annotations, calculates agreement and reliability, and optionally reproduces annual classifier trends and correlations. See [validation inputs](../../data/validation/README.md).

- [`1.2_sdg_trends_country.ipynb`](1.2_sdg_trends_country.ipynb) and [`1.2_sdg_trends_country.py`](1.2_sdg_trends_country.py): call [1.5_country.py](../processing/1.5_country.py) to generate trend and study-country tables directly from the two local input files, as documented in [data/README.md](../../data/README.md). No intermediate data files are needed.

- [`1.3_gender_analysis.ipynb`](1.3_gender_analysis.ipynb) and [`1.3_gender_analysis.py`](1.3_gender_analysis.py): gender trends, threshold sensitivity and supplementary Tables 4–6. Reuses the existing article pickle and verified trend outputs; requires only the article-level gender indicators.

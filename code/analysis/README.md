# Analysis

- [`1.1_sdg_detection_quality_check.ipynb`](1.1_sdg_detection_quality_check.ipynb): compares text2sdg, the three LLMs and both voting ensembles against independent human annotations, calculates agreement and reliability, and optionally reproduces annual classifier trends and correlations. See [validation inputs](../../data/validation/README.md).

- [`1.2_sdg_trends_country.ipynb`](1.2_sdg_trends_country.ipynb) and [`1.2_sdg_trends_country.py`](1.2_sdg_trends_country.py): annual SDG trends, country coverage, whole and fractional country counts, goal profiles, temporal trends and diversity. See [annual inputs](../../data/trends/README.md) and [country inputs](../../data/country/README.md). Other statistical-analysis scripts are pending upload.

Country preprocessing is implemented in [1.5_country.py](../processing/1.5_country.py). The analysis script reuses the same validation functions and supports --prepare-private for compatibility.

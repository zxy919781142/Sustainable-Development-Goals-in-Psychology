# Annual SDG trend input

`annual_sdg_counts.csv` should be derived from corpus-year counts and the LLM_ensemble subset of the yearly method-count table. The file is pending reviewed upload. It contains no article IDs or publication metadata. The other
classifier methods are not used in this analysis.

```csv
year,SDG,n_publications,n_classified,n_any,n_sdg
```

One row per year (1894–2022) and SDG (1–17), including zero counts.
The first three count columns repeat across goals within a year:
all publications, publications with a complete classification, and unique
publications assigned at least one SDG. n_sdg is the number assigned that
specific goal. Multiple goal assignments are allowed.

Verify the annual totals against the manuscript before use. Only the three-model LLM ensemble should be used, not the four-method ensemble.

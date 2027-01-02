# Gender analysis outputs

Run code/analysis/1.3_gender_analysis.py or its notebook. Inputs and
confidentiality requirements are in [data/README.md](../../../data/README.md).
Outputs contain only aggregate counts, proportions, and comparisons:

- gender_year_trends.csv: annual means for all papers and for distinct SDG groups
- gender_overall.csv: overall group means
- gender_sdg_year_trends.csv: goal-specific annual gender trends and any-SDG benchmark
- gender_sdg_overall.csv: overall goal-specific means and gender coverage (main Figure 2 and SI Figure 8)
- Table_S4_sdg_distribution_gender_coverage.csv: goal prevalence among SDG-related papers by gender classification coverage
- Table_S5_gender_threshold_comparison.csv: descriptive differences and overlap-aware paper-level approximate z-test (requires threshold variant)
- Table_S6_gender_subfield_decomposition.csv: observed and expected mean female authorship by subfield and subfield/decade (requires category)

The threshold comparison uses a different variance calculation from the
independent-sample tests in the original SI, because the two samples overlap.
The approximate test assumes independent publications; shared authors may
induce further dependence. Ratios are fractions except columns marked pct or pp.
If classification status is unavailable, no_recorded_sdg includes possible
unclassified articles; this group is not a confirmed non-SDG sample.
Goal-specific rows may include the same paper in multiple goals.
Only complete gender-classification records are included in means.

For Table 6, observed and expected rates are compared over the same subset with a nonmissing subfield, and the full gender-matched observed rate/count are reported separately. An underflowed p-value is displayed as <1e-300, rather than zero.

# SDG trend outputs

Run the two-file workflow described in [data/README.md](../../../data/README.md).
The analysis generates four annual/period/global aggregate tables:

- annual_publication_trends.csv (SI Figure 2(a), Table 3)
- annual_sdg_counts.csv (main Figure 1, SI Figure 3; counts and shares)
- period_sdg_trends.csv (SI Figure 2(b))
- overall_sdg_counts.csv

Classified denominators are blank where not recoverable. All rates are
proportions except year-on-year change columns (percentages).

When the article pickle lacks classification status, the script can recover verified annual classified counts from the LLM_ensemble rows of data/validation/yearly_method_counts.csv. It verifies all year/goal positives first, without assigning classification status to individual papers.

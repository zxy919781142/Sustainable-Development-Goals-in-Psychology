"""Aggregate SDG trends and author-affiliation countries.

Public mode reads only aggregate CSVs; private preparation delegates to processing.
"""
from pathlib import Path
import argparse
import runpy
import numpy as np
import pandas as pd

_processing = runpy.run_path(str(Path(__file__).resolve().parents[1] / "processing/1.5_country.py"))
GOALS, YEARS, COUNTRY_START = (_processing[k] for k in ("GOALS", "YEARS", "COUNTRY_START"))
ANNUAL, COUNTRY, COVERAGE = (_processing[k] for k in ("ANNUAL", "COUNTRY", "COVERAGE"))
require, read, write, validate_annual, validate_country = (
    _processing[k] for k in ("require", "read", "write", "validate_annual", "validate_country"))

def ratio(num, den):
    return num / den.replace(0, np.nan)



def period(year):
    if year < 1915:
        return "1894–1914"
    if year >= 2015:
        return "2015–2022"
    lo = 1915 + ((year - 1915) // 10) * 10
    return f"{lo}–{lo+9}"



def trend_tables(annual, out):
    a = validate_annual(annual.copy())
    yearly = a.drop(columns=["SDG", "n_sdg"]).drop_duplicates("year").sort_values("year")
    yearly["n_unclassified"] = yearly.n_publications - yearly.n_classified
    yearly["sdg_share_classified"] = ratio(yearly.n_any, yearly.n_classified)
    yearly["sdg_share_all_publications"] = ratio(yearly.n_any, yearly.n_publications)
    for col, name in [("n_publications", "publication_change_pct"), ("n_any", "sdg_change_pct")]:
        prev = yearly[col].shift()
        yearly[name] = 100 * ratio(yearly[col] - prev, prev)
    a["share_all_publications"] = ratio(a.n_sdg, a.n_publications)
    a["share_classified"] = ratio(a.n_sdg, a.n_classified)
    a["share_sdg_publications"] = ratio(a.n_sdg, a.n_any)
    p = a.assign(period=a.year.map(period)).groupby(["period", "SDG"], as_index=False)[ANNUAL[2:]].sum()
    p["share_sdg_publications"] = ratio(p.n_sdg, p.n_any)
    p["share_all_assignments"] = ratio(p.n_sdg, p.groupby("period").n_sdg.transform("sum"))
    overall = a.groupby("SDG", as_index=False)[ANNUAL[2:]].sum()
    overall["share_sdg_publications"] = ratio(overall.n_sdg, overall.n_any)
    overall["share_classified"] = ratio(overall.n_sdg, overall.n_classified)
    write(yearly, out, "annual_publication_trends.csv")
    write(a, out, "annual_sdg_trends.csv")
    write(p, out, "period_sdg_trends.csv")
    write(overall, out, "overall_sdg_counts.csv")
    return yearly



def country_tables(c, coverage, annual, out):
    c, coverage = validate_country(c.copy(), coverage.copy(), annual)
    coverage["country_coverage"] = ratio(coverage.n_country, coverage.n_publications)
    coverage["classified_country_coverage"] = ratio(coverage.n_classified_country, coverage.n_classified)
    coverage["sdg_country_coverage"] = ratio(coverage.n_any_country, coverage.n_any)
    write(coverage, out, "country_coverage_by_year.csv")
    # Keep pre-1988 coverage for diagnostics; substantive country analyses use 1988–2022.
    c = c[c.year >= COUNTRY_START].copy()
    base = c.drop(columns=["SDG", "n_sdg", "w_sdg"]).drop_duplicates(["year", "country"])
    def summarize(b, keys):
        r = b.groupby(keys, as_index=False)[["n_publications","n_classified","n_any",
                                              "w_publications","w_classified","w_any"]].sum()
        r["sdg_share_classified"] = ratio(r.n_any, r.n_classified)
        r["sdg_share_all_publications"] = ratio(r.n_any, r.n_publications)
        r["fractional_sdg_share_classified"] = ratio(r.w_any, r.w_classified)
        r["fractional_sdg_share_all_publications"] = ratio(r.w_any, r.w_publications)
        return r
    annual_country = summarize(base, ["year", "country"]).merge(
        coverage[["year","n_any_country","n_any"]].rename(columns={"n_any":"global_n_any"}), on="year", validate="many_to_one")
    annual_country["whole_contribution_to_all_sdg"] = ratio(annual_country.n_any, annual_country.global_n_any)
    annual_country["fractional_share_of_country_known_sdg"] = ratio(annual_country.w_any, annual_country.n_any_country)
    write(annual_country, out, "country_year_trends.csv")
    overall = summarize(base, ["country"])
    cov = coverage[coverage.year >= COUNTRY_START]
    for numerator, denominator, name in [
        ("n_publications","n_publications","whole_contribution_to_all_publications"),
        ("n_any","n_any","whole_contribution_to_all_sdg"),
        ("w_publications","n_country","fractional_share_of_country_known_publications"),
        ("w_any","n_any_country","fractional_share_of_country_known_sdg")]:
        den = cov[denominator].sum()
        overall[name] = overall[numerator] / den if den else np.nan
    write(overall, out, "country_overall.csv")
    write(summarize(base.assign(period=np.where(base.year < 2000, "1988–1999", "2000–2022")),
                    ["period", "country"]), out, "country_period_trends.csv")
    goals = c.groupby(["country", "SDG"], as_index=False)[COUNTRY[3:]].sum()
    goals["share_all_publications"] = ratio(goals.n_sdg, goals.n_publications)
    goals["share_classified"] = ratio(goals.n_sdg, goals.n_classified)
    goals["share_sdg_publications"] = ratio(goals.n_sdg, goals.n_any)
    goals["fractional_share_classified"] = ratio(goals.w_sdg, goals.w_classified)
    goals["fractional_share_sdg_publications"] = ratio(goals.w_sdg, goals.w_any)
    # Equal weight per eligible country, not per exploded publication.
    eligible = goals[goals.n_publications >= 100]
    reference = eligible.groupby("SDG").fractional_share_sdg_publications.mean()
    goals["reference_mean"] = goals.SDG.map(reference)
    goals["relative_specialization"] = ratio(goals.fractional_share_sdg_publications, goals.reference_mean)
    write(goals, out, "country_sdg_profile.csv")
    cy = c.copy()
    cy["share_classified"] = ratio(cy.n_sdg, cy.n_classified)
    cy["fractional_share_sdg_publications"] = ratio(cy.w_sdg, cy.w_any)
    write(cy, out, "country_sdg_year_trends.csv")
    z = annual_country.dropna(subset=["fractional_share_of_country_known_sdg"])
    diversity = (1-z.groupby("year").fractional_share_of_country_known_sdg.apply(lambda s: (s**2).sum())).rename("simpson_diversity")
    d = coverage.loc[coverage.year >= COUNTRY_START, ["year","n_any_country"]].merge(diversity, on="year", how="left")
    usa = z[z.country == "USA"].set_index("year").fractional_share_of_country_known_sdg
    d["usa_fractional_share"] = d.year.map(usa)
    d.loc[d.n_any_country > 0, "usa_fractional_share"] = d.loc[d.n_any_country > 0, "usa_fractional_share"].fillna(0)
    write(d, out, "country_diversity_by_year.csv")



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--prepare-private", action="store_true")
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--sdg-table", type=Path)
    parser.add_argument("--classification-status", type=Path)
    args = parser.parse_args(argv)
    root = args.root
    if args.prepare_private:
        private = root/"data/private/trend_aggregates"
        _processing["prepare"](root, args.metadata, args.labels, args.sdg_table,
                               args.classification_status)
        a = read(private/"annual_sdg_counts.csv", ANNUAL)
        c = read(private/"country_year_sdg_counts.csv", COUNTRY)
        v = read(private/"country_coverage.csv", COVERAGE)
        trend_tables(a, private/"results/sdg_trends")
        country_tables(c,v,a,private/"results/country")
        return
    annual_path = root/"data/trends/annual_sdg_counts.csv"
    if not annual_path.exists():
        print("Annual analysis pending: data/trends/annual_sdg_counts.csv. See data/trends/README.md.")
        return
    a = validate_annual(read(annual_path,ANNUAL))
    y = trend_tables(a, root/"results/tables/sdg_trends")
    print(f"Corpus: {y.n_publications.sum():,}; classified: {y.n_classified.sum():,}; SDG-related: {y.n_any.sum():,}")
    cp = root/"data/country/country_year_sdg_counts.csv"
    vp = root/"data/country/country_coverage.csv"
    if cp.exists() and vp.exists():
        country_tables(read(cp,COUNTRY), read(vp,COVERAGE), a, root/"results/tables/country")
    else:
        print("Country analysis pending:", ", ".join(str(p.relative_to(root)) for p in (cp,vp) if not p.exists()))



if __name__ == "__main__":
    main()

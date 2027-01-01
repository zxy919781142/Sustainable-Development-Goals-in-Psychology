"""Aggregate SDG trends and author-affiliation countries without exporting article IDs.

Run from repository root; public mode uses aggregate CSVs only.
Private preparation mode consumes authorised metadata and complete LLM votes.
"""
from pathlib import Path
import argparse
from collections import Counter
import re
import numpy as np
import pandas as pd

GOALS = list(range(1, 18))
YEARS = range(1894, 2023)
COUNTRY_START = 1988
MISSING = {"", "nan", "none", "null", "unknown", "not found", "na", "n/a"}
ALIASES = {
    "us": "USA", "u.s.": "USA", "usa": "USA", "uk": "GBR", "u.k.": "GBR",
    "great britain": "GBR", "england": "GBR", "scotland": "GBR",
    "wales": "GBR", "northern ireland": "GBR", "republic of korea": "KOR",
    "south korea": "KOR", "north korea": "PRK", "russia": "RUS",
    "turkey": "TUR", "macau": "MAC", "macedonia": "MKD", "ivory coast": "CIV",
    "swaziland": "SWZ", "bosnia-herzegovina": "BIH", "cape verde": "CPV",
    "palestine": "PSE", "gaza strip": "PSE", "west bank": "PSE", "kosovo": "XKX",
    "republic of congo": "COG", "republic of the congo": "COG",
    "democratic republic of congo": "COD", "democratic republic of the congo": "COD",
    "us virgin islands": "VIR", "u.s. virgin islands": "VIR",
}
ANNUAL = ["year", "SDG", "n_publications", "n_classified", "n_any", "n_sdg"]
COUNTRY = ["year", "country", "SDG", "n_publications", "n_classified", "n_any",
           "n_sdg", "w_publications", "w_classified", "w_any", "w_sdg"]
COVERAGE = ["year", "n_publications", "n_classified", "n_any",
            "n_country", "n_classified_country", "n_any_country"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ratio(num, den):
    return num / den.replace(0, np.nan)


def read(path, columns, **kwargs):
    frame = pd.read_csv(path, **kwargs)
    require(set(columns) <= set(frame.columns), f"{path}: missing {set(columns)-set(frame.columns)}")
    return frame[list(columns)].copy()


def numeric(frame, cols, integers=True):
    for c in cols:
        x = pd.to_numeric(frame[c], errors="raise")
        require(np.isfinite(x).all() and (x >= 0).all(), f"Invalid {c}")
        if integers:
            require((x % 1 == 0).all(), f"Noninteger {c}")
            x = x.astype("int64")
        frame[c] = x


def check_counts(df, keys, counts):
    require(not df.duplicated(keys + ["SDG"]).any(), "Duplicate goal rows")
    require(df.groupby(keys)["SDG"].agg(lambda s: set(s) == set(GOALS)).all(),
            "Each group must contain all 17 SDGs, including zeros")
    require(df.groupby(keys)[counts[:-1]].nunique().eq(1).all().all(),
            "Repeated denominators disagree across SDGs")
    for high, low in zip(counts, counts[1:]):
        require((df[high] + 1e-8 >= df[low]).all(), f"{low} exceeds {high}")
    require((df.groupby(keys)[counts[-1]].sum() + 1e-8 >=
             df.groupby(keys)[counts[-2]].first()).all(), "Goal assignments fewer than unique positives")


def validate_annual(df):
    numeric(df, ANNUAL)
    require(set(df.year) == set(YEARS), "Annual input must cover 1894–2022")
    check_counts(df, ["year"], ANNUAL[2:])
    return df.sort_values(["year", "SDG"])


def period(year):
    if year < 1915:
        return "1894–1914"
    if year >= 2015:
        return "2015–2022"
    lo = 1915 + ((year - 1915) // 10) * 10
    return f"{lo}–{lo+9}"


def write(df, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    df.to_csv(folder / name, index=False)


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


def validate_country(c, v, annual):
    numeric(c, ["year", "SDG", "n_publications", "n_classified", "n_any", "n_sdg"])
    numeric(c, ["w_publications", "w_classified", "w_any", "w_sdg"], integers=False)
    require(c.country.str.fullmatch(r"[A-Z]{3}").fillna(False).all(), "Use ISO3 country codes")
    require(c.year.isin(YEARS).all(), "Country year outside study period")
    check_counts(c, ["year", "country"], COUNTRY[3:7])
    check_counts(c, ["year", "country"], COUNTRY[7:])
    for n, w in zip(COUNTRY[3:7], COUNTRY[7:]):
        require((c[w] <= c[n]+1e-8).all(), "Fractional count exceeds whole count")
    numeric(v, COVERAGE)
    require(not v.year.duplicated().any() and set(v.year) == set(YEARS), "Coverage requires one row per year")
    a = annual.drop(columns=["SDG", "n_sdg"]).drop_duplicates("year").set_index("year")
    v = v.set_index("year").sort_index()
    require(v[ANNUAL[2:5]].equals(a[ANNUAL[2:5]].sort_index()), "Country coverage and annual corpus disagree")
    for k, all_k in zip(COVERAGE[4:], COVERAGE[1:4]):
        require((v[k] <= v[all_k]).all(), "Country coverage exceeds corpus")
    require((v.n_country >= v.n_classified_country).all() and
            (v.n_classified_country >= v.n_any_country).all(), "Inconsistent coverage")
    base = c.drop_duplicates(["year", "country"])
    frac = base.groupby("year")[COUNTRY[7:10]].sum().reindex(v.index, fill_value=0)
    require(np.allclose(frac.to_numpy(), v[COVERAGE[4:]].to_numpy()), "Fractional totals do not conserve publications")
    return c.sort_values(["year", "country", "SDG"]), v.reset_index()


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


def normalize_country(value, lookup):
    key = value.strip().casefold()
    if key in MISSING:
        return None
    if key in ALIASES:
        return ALIASES[key]
    return lookup.get(key)


def country_lookup():
    # ISO codes and names, not geographical guesses for former states.
    import pycountry
    lookup = {}
    for c in pycountry.countries:
        for field in ("alpha_2", "alpha_3", "name", "official_name", "common_name"):
            value = getattr(c, field, None)
            if value:
                lookup[value.casefold()] = c.alpha_3
    return lookup


def private_aggregates(metadata, labels, lookup):
    m = metadata.copy()
    require(m.id.notna().all() and m.id.is_unique, "Metadata IDs must be unique and nonmissing")
    numeric(m, ["year"])
    require(m.year.isin(YEARS).all(), "Metadata year outside 1894–2022")
    l = labels.copy()
    require(l.id.notna().all() and l.id.isin(m.id).all(), "Unknown or missing label IDs")
    require(l.status.isin(["ok","missing_text","incomplete","failed"]).all(), "Unknown label status")
    require(l.groupby("id").status.nunique().eq(1).all(), "Conflicting label statuses")
    require(l.loc[l.status != "ok", "SDG"].isna().all(), "Incomplete labels must not contain goals")
    pos = l[l.SDG.notna()].copy()
    numeric(pos, ["SDG"])
    require(pos.SDG.isin(GOALS).all(), "Goal outside 1–17")
    require(not pos.duplicated(["id","SDG"]).any(), "Duplicate publication–goal pairs")
    require(not l[l.SDG.isna()].id.isin(pos.id).any(), "Blank and positive labels mixed for a paper")
    m["classified"] = m.id.isin(l.loc[l.status == "ok", "id"])
    m["any_sdg"] = m.id.isin(pos.id)
    pos = pos[["id","SDG"]].merge(m[["id","year"]], on="id", validate="many_to_one")
    totals = m.groupby("year").agg(n_publications=("id","size"),n_classified=("classified","sum"),n_any=("any_sdg","sum")).reindex(YEARS, fill_value=0)
    idx = pd.MultiIndex.from_product([YEARS, GOALS], names=["year","SDG"])
    a = pos.groupby(["year","SDG"]).size().reindex(idx,fill_value=0).rename("n_sdg").reset_index().merge(totals, on="year")
    a = validate_annual(a[ANNUAL])
    # Each semicolon entry represents one recorded author-country occurrence.
    # Normalize before deduplication; unresolved names require manual review.
    records, unknown = [], Counter()
    for pid, raw in m[["id","author_countries"]].itertuples(index=False, name=None):
        codes = []
        if pd.notna(raw):
            for entry in str(raw).split(";"):
                code = normalize_country(entry, lookup)
                if code:
                    codes.append(code)
                elif entry.strip().casefold() not in MISSING:
                    unknown[entry.strip()] += 1
        counts = Counter(codes)
        records.extend((pid, code, n/len(codes)) for code,n in counts.items())
    # Do not silently drop nonempty unrecognized countries.
    require(not unknown, f"Unmapped country names (resolve locally before rerunning): {dict(unknown)}")
    weights = pd.DataFrame(records, columns=["id","country","w"])
    m["known"] = m.id.isin(weights.id)
    m["classified_known"] = m.classified & m.known
    m["any_known"] = m.any_sdg & m.known
    v = m.groupby("year").agg(n_country=("known","sum"),n_classified_country=("classified_known","sum"),n_any_country=("any_known","sum")).reindex(YEARS,fill_value=0).join(totals).reset_index()[COVERAGE]
    require(not weights.empty, "No usable author-country entries")
    require(np.allclose(weights.groupby("id").w.sum(),1), "Fractional weights must sum to 1 per paper")
    w = weights.merge(m[["id","year","classified","any_sdg"]], on="id", validate="many_to_one")
    w["wc"] = w.w * w.classified
    w["wa"] = w.w * w.any_sdg
    base = w.groupby(["year","country"],as_index=False).agg(n_publications=("id","size"),n_classified=("classified","sum"),n_any=("any_sdg","sum"),w_publications=("w","sum"),w_classified=("wc","sum"),w_any=("wa","sum"))
    hits = w[["id","year","country","w"]].merge(pos[["id","SDG"]],on="id",validate="many_to_many").groupby(["year","country","SDG"],as_index=False).agg(n_sdg=("id","size"),w_sdg=("w","sum"))
    c = base.merge(pd.DataFrame({"SDG": GOALS}),how="cross").merge(hits,on=["year","country","SDG"],how="left",validate="one_to_one")
    c[["n_sdg","w_sdg"]] = c[["n_sdg","w_sdg"]].fillna(0)
    c, v = validate_country(c[COUNTRY], v, a)
    return a, c, v


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--prepare-private", action="store_true")
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args(argv)
    root = args.root
    if args.prepare_private:
        meta = read(args.metadata or root/"data/articles_meta.csv", ["id","year","author_countries"], dtype={"id":"string"})
        labels = read(args.labels or root/"results/sdg_llm/ensemble_labels.csv", ["id","status","SDG"], dtype={"id":"string"})
        a,c,v = private_aggregates(meta, labels, country_lookup())
        # Keep new aggregates local until confidentiality review.
        private = root/"data/private/trend_aggregates"
        write(a, private, "annual_sdg_counts.csv")
        write(c, private, "country_year_sdg_counts.csv")
        write(v, private, "country_coverage.csv")
        print(f"Prepared aggregates in {private}; review before public upload.")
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

"""Journal and citation analysis using existing SDG and gender inputs.

Run from repository root: python code/analysis/1.4_journal_citation_analysis.py
Only aggregates are written. No API calls or original publication metadata.
"""
from pathlib import Path
import argparse
import ast
import numpy as np
import pandas as pd


def read_csv(path):
    # Also supports gzip files with a .csv filename.
    with path.open("rb") as f:
        gzip = f.read(2) == b"\x1f\x8b"
    return pd.read_csv(path, compression="gzip" if gzip else None)


def find_input(data, name):
    return next((p for p in (data / name, data / (name + ".gz")) if p.exists()), None)


def require(df, cols, name):
    missing = set(cols) - set(df.columns)
    if missing:
        raise ValueError(f"{name}: missing columns {sorted(missing)}")


def unique_ids(df, name):
    df = df.copy()
    ids = pd.to_numeric(df["id"], errors="raise")
    if ids.isna().any() or (ids % 1 != 0).any():
        raise ValueError(f"{name}: IDs must be nonmissing integers")
    df["id"] = ids.astype("int64")
    if df["id"].duplicated().any():
        raise ValueError(f"{name}: duplicate id; expected one row per publication")
    return df


def sdg_list(value):
    if isinstance(value, str):
        value = ast.literal_eval(value)
    if not isinstance(value, (list, tuple, set, np.ndarray)):
        raise ValueError("SDG must be a list of goal numbers (empty list if no assigned goal)")
    result = []
    for item in value:
        n = float(item)
        if not n.is_integer() or not 1 <= n <= 17:
            raise ValueError(f"Invalid SDG number: {item}")
        result.append(int(n))
    return sorted(set(result))


def boolean(series, name):
    out = series.astype("string").str.strip().str.lower().map(
        {"true": True, "false": False, "1": True, "0": False, "1.0": True, "0.0": False}
    )
    if (series.notna() & out.isna()).any():
        raise ValueError(f"{name}: invalid boolean")
    return out.astype("boolean")


def numeric(series, name, integer=False, upper=None):
    out = pd.to_numeric(series, errors="raise")
    valid = out.dropna()
    if (~np.isfinite(valid)).any() or (valid < 0).any():
        raise ValueError(f"{name}: expected nonnegative finite values")
    if integer and (valid % 1 != 0).any():
        raise ValueError(f"{name}: expected integer values")
    if upper is not None and (valid > upper).any():
        raise ValueError(f"{name}: values above {upper}")
    return out


def load_base(data):
    sdg = pd.read_pickle(data / "article_SDG.pkl")  # trusted local pickle only
    if "year_clean" not in sdg.columns:
        sdg = sdg.rename(columns={"year": "year_clean"})
    require(sdg, ["id", "year_clean", "SDG", "SDG_paper"], "article_SDG")
    sdg = unique_ids(sdg[["id", "year_clean", "SDG", "SDG_paper"]], "article_SDG")
    sdg["year_clean"] = numeric(sdg["year_clean"], "year", integer=True)
    if sdg["year_clean"].isna().any() or not sdg["year_clean"].between(1894, 2022).all():
        raise ValueError("Expected publication years 1894–2022")
    sdg["year_clean"] = sdg["year_clean"].astype(int)
    sdg["SDG"] = sdg["SDG"].map(sdg_list)
    sdg["SDG_paper"] = boolean(sdg["SDG_paper"], "SDG_paper")
    if sdg["SDG_paper"].isna().any() or not sdg["SDG_paper"].eq(sdg["SDG"].map(bool)).all():
        raise ValueError("SDG_paper must agree with the list of assigned goals")
    # The current input does not distinguish unclassified papers from empty labels.
    gender_path = find_input(data, "article_gender.csv")
    if gender_path is None:
        raise FileNotFoundError("Expected article_gender.csv or article_gender.csv.gz")
    gender = read_csv(gender_path)
    cols = ["id", "category", "female_first", "female_last", "female_percent", "n_authors", "variant"]
    require(gender, cols, "article_gender")
    gender = gender.loc[gender["variant"].eq("no_threshold"), cols[:-1]]
    gender = unique_ids(gender, "article_gender: no_threshold")
    if set(gender.id) != set(sdg.id):
        raise ValueError("Gender and SDG input IDs must match")
    for col in ["female_first", "female_last"]:
        gender[col] = boolean(gender[col], col)
    gender["female_percent"] = numeric(gender["female_percent"], "female_percent", upper=1)
    gender["n_authors"] = numeric(gender["n_authors"], "n_authors", integer=True)
    gender["category"] = gender["category"].astype("string").str.strip().replace("", pd.NA)
    df = sdg.merge(gender, on="id", how="left", validate="one_to_one")
    df["decade"] = df.year_clean // 10 * 10
    df["period"] = pd.cut(df.year_clean, [1893, 1959, 1999, 2014, 2022],
                          labels=["1894–1959", "1960–1999", "2000–2014", "2015–2022"])
    df["after_2015"] = df.year_clean.ge(2015)
    df["Year_2015"] = np.where(df.after_2015, "after", "before")
    return df


def explode_goals(df):
    out = df.explode("SDG").dropna(subset=["SDG"]).copy()
    out["SDG"] = out["SDG"].astype(int)
    return out.drop_duplicates(["id", "SDG"])


def write_table(df, path):
    df.to_csv(path, index=False)


def category_results(df, tables):
    stats = (df.groupby("category", dropna=False)
             .agg(n_publications=("id", "size"), n_sdg_publications=("SDG_paper", "sum"))
             .reset_index())
    stats["sdg_pct"] = 100 * stats.n_sdg_publications / stats.n_publications
    write_table(stats, tables / "category_publication_counts.csv")


def add_citations(df, path):
    extra = read_csv(path)
    # Prefer the standardized journal mapping when the original and processed
    # names are both supplied. Missing mappings must remain missing.
    if "journal_processed" in extra:
        extra["journal"] = extra["journal_processed"]
    cols = ["id", "journal", "has_doi", "n_citations", "IF", "IF_5y"]
    require(extra, cols[:4], path.name)
    if "norm_cit_score" in extra:
        extra = extra.rename(columns={"norm_cit_score": "norm_cit_score_original"})
        cols.append("norm_cit_score_original")
    # Impact factors are optional for descriptive analyses, needed if used as model covariates.
    for col in ["IF", "IF_5y"]:
        if col not in extra:
            extra[col] = np.nan
    extra = unique_ids(extra[cols], path.name)
    if set(extra.id) != set(df.id):
        raise ValueError("Journal/citation file must have exactly one row for every corpus ID")
    extra["has_doi"] = boolean(extra["has_doi"], "has_doi")
    if extra.has_doi.isna().any():
        raise ValueError("has_doi cannot be missing")
    extra["journal"] = extra.journal.astype("string").str.strip().replace("", pd.NA)
    extra["n_citations"] = numeric(extra.n_citations, "n_citations", integer=True)
    for col in ["IF", "IF_5y"]:
        extra[col] = numeric(extra[col], col)
    if "norm_cit_score_original" in extra:
        extra["norm_cit_score_original"] = numeric(
            extra["norm_cit_score_original"], "norm_cit_score_original")
    if ((~extra.has_doi) & extra.n_citations.notna()).any():
        raise ValueError("Citation count without DOI conflicts with DOI-based retrieval")
    df = df.merge(extra, on="id", how="left", validate="one_to_one")
    df["has_citation_record"] = df.n_citations.notna()
    df["has_citation"] = df.n_citations.gt(0)
    # Reference includes ALL papers with observed counts and the same year/category.
    # Known zero counts are included; unavailable counts and missing categories are not.
    df["mean_cit"] = df.groupby(["year_clean", "category"])["n_citations"].transform("mean")
    df["norm_cit_score"] = df.n_citations.div(df.mean_cit.where(df.mean_cit.gt(0)))
    return df


def coverage(df, keys):
    result = (df.groupby(keys, observed=True, dropna=False)
              .agg(total_publications=("id", "size"),
                   publications_with_doi=("has_doi", "sum"),
                   publications_with_citation_record=("has_citation_record", "sum"),
                   publications_with_citations=("has_citation", "sum")).reset_index())
    result["publications_with_zero_citations"] = (
        result.publications_with_citation_record - result.publications_with_citations)
    result["publications_without_citation_record"] = (
        result.total_publications - result.publications_with_citation_record)
    for col, numerator in {
        "doi_pct": "publications_with_doi",
        "citation_record_pct": "publications_with_citation_record",
        "citation_pct": "publications_with_citations",
    }.items():
        result[col] = 100 * result[numerator] / result.total_publications
    return result


def citation_summary(df, keys):
    return (df.groupby(keys, observed=True, dropna=False)
            .agg(n_publications=("id", "size"), n_citation_available=("n_citations", "count"),
                 n_normalized=("norm_cit_score", "count"), mean_citations=("n_citations", "mean"),
                 mean_normalized_citations=("norm_cit_score", "mean")).reset_index())


def normalization_audit(df):
    observed = df.n_citations.notna()
    norm = df.norm_cit_score
    out = {
        "n_publications": len(df),
        "n_citation_available": int(observed.sum()),
        "n_normalized": int(norm.notna().sum()),
        "n_citation_available_missing_category": int((observed & df.category.isna()).sum()),
        "n_citation_available_zero_reference_mean": int((observed & df.mean_cit.eq(0)).sum()),
        "n_citation_available_missing_normalized": int((observed & norm.isna()).sum()),
    }
    if "norm_cit_score_original" in df:
        original = df.norm_cit_score_original
        both = original.notna() & norm.notna()
        matched = np.isclose(original[both], norm[both], rtol=1e-8, atol=1e-10)
        out.update({
            "n_original_normalized": int(original.notna().sum()),
            "n_both_normalized": int(both.sum()),
            "n_matching_normalized": int(matched.sum()),
            "n_different_normalized": int((~matched).sum()),
            "n_original_only": int((original.notna() & norm.isna()).sum()),
            "n_recalculated_only": int((original.isna() & norm.notna()).sum()),
            "max_absolute_difference": (original[both] - norm[both]).abs().max(),
        })
        if out["n_different_normalized"] or out["n_original_only"] or out["n_recalculated_only"]:
            import warnings
            warnings.warn("Original and recalculated citation scores differ; inspect citation_normalization_audit.csv.")
    return pd.DataFrame([out])


def full_results(df, tables, figures):
    write_table(normalization_audit(df), tables / "citation_normalization_audit.csv")
    write_table(coverage(df, ["SDG_paper"]), tables / "citation_coverage_sdg_status.csv")
    write_table(coverage(df.assign(scope="all"), ["scope"]), tables / "citation_coverage_overall.csv")
    write_table(coverage(df, ["year_clean"]), tables / "citation_coverage_year.csv")
    decade = coverage(df, ["decade"])
    write_table(decade, tables / "citation_coverage_decade.csv")
    journal = (df.groupby("category", dropna=False)
               .agg(n_journals=("journal", "nunique"), n_publications=("id", "size")).reset_index())
    write_table(journal, tables / "category_journal_counts.csv")
    # Count distinct journals overall separately; category totals need not be additive.
    write_table(pd.DataFrame({"n_journals": [df.journal.nunique()],
                              "n_publications_with_journal": [df.journal.notna().sum()],
                              "n_publications_without_journal": [df.journal.isna().sum()]}),
                tables / "journal_coverage.csv")
    # Journal-year denominators for checking SDG 3 on any explicitly chosen fixed journal set.
    known = df[df.journal.notna()].copy()
    known["sdg3"] = known.SDG.map(lambda x: 3 in x)
    jt = (known.groupby(["journal", "year_clean"])
          .agg(n_publications=("id", "size"), n_sdg3=("sdg3", "sum")).reset_index())
    write_table(jt, tables / "journal_year_sdg3_counts.csv")
    for name, keys in [("citation_sdg_status_overall", ["SDG_paper"]),
                       ("citation_sdg_status_year", ["year_clean", "SDG_paper"]),
                       ("citation_sdg_status_period", ["period", "SDG_paper"])]:
        write_table(citation_summary(df, keys), tables / (name + ".csv"))
    goals = explode_goals(df)
    for name, keys in [("citation_sdg_overall", ["SDG"]),
                       ("citation_sdg_year", ["year_clean", "SDG"]),
                       ("citation_sdg_period", ["period", "SDG"])]:
        write_table(citation_summary(goals, keys), tables / (name + ".csv"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, 5))
    for col, marker, color, label, style in [
        ("doi_pct", "o", "#377EB8", "DOI availability", "-"),
        ("citation_record_pct", "s", "#009E73", "Citation data available (≥ 0)", "-"),
        ("citation_pct", "^", "#E69F00", "At least one recorded citation (> 0)", "--"),
    ]:
        ax.plot(decade.decade, decade[col], marker=marker, color=color,
                linewidth=2, label=label, linestyle=style)
    ax.set(xlabel="Publication decade", ylabel="Percentage of publications (%)", ylim=(0, 105))
    ax.set_xticks(decade.decade, [f"{d}s" for d in decade.decade], rotation=45, ha="right")
    ax.legend(frameon=False, loc="lower right")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    for ext in ["png", "pdf"]:
        fig.savefig(figures / f"SI_DOI_availability.{ext}", dpi=600, bbox_inches="tight")
    plt.close(fig)
    return goals


def main(root, category_only=False):
    data = root / "data"
    tables = root / "results/tables/journal_citation"
    figures = root / "results/figures/journal_citation"
    tables.mkdir(parents=True, exist_ok=True)
    df = load_base(data)
    if category_only:
        category_results(df, tables)
        return df, None
    extra = find_input(data, "article_journal_citation.csv")
    if extra is None:
        raise FileNotFoundError("Add data/article_journal_citation.csv.gz (see README), "
                                "or run --category-only using existing inputs.")
    df = add_citations(df, extra)
    figures.mkdir(parents=True, exist_ok=True)
    category_results(df, tables)
    goals = full_results(df, tables, figures)
    # In-memory model-ready data: one row per paper, and one row per paper-goal.
    # No private row-level data are saved.
    return df, goals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--category-only", action="store_true")
    args = parser.parse_args()
    main(args.root, args.category_only)

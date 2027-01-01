"""Prepare private SDG and country data, then export validated aggregate counts.

No article-level output is written outside data/private/trend_aggregates.
Country names are normalized before fractional counting; classification status
must distinguish successful negatives from unavailable classifications.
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



def write(df, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    df.to_csv(folder / name, index=False)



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



def canonical_id(series):
    """Match integer-like CSV IDs (1.0000 vs 1) without changing text IDs."""
    x = series.astype("string").str.strip()
    require(x.notna().all() and x.ne("").all(), "Missing publication ID")
    return x.str.replace(r"^(0|[1-9][0-9]*)\.0+$", r"\1", regex=True)


def read_selected(path, candidates):
    return pd.read_csv(path, usecols=lambda col: col in candidates,
                       dtype={"id":"string"}, keep_default_na=True)


def harmonize_year(frame):
    require("year" in frame or "year_clean" in frame, "Expected year or year_clean")
    if "year" in frame and "year_clean" in frame:
        require(pd.to_numeric(frame.year).eq(pd.to_numeric(frame.year_clean)).all(),
                "year and year_clean disagree")
    if "year" not in frame:
        frame = frame.rename(columns={"year_clean":"year"})
    frame = frame.copy()
    numeric(frame, ["year"])
    require(frame.year.isin(YEARS).all(), "Publication year outside 1894–2022")
    return frame


def article_country_metadata(frame):
    """One row per publication; no title, DOI, text, author names or journal."""
    require({"id","author_countries"} <= set(frame.columns),
            "Metadata requires id, year (or year_clean), author_countries")
    frame = harmonize_year(frame)[["id","year","author_countries"]].copy()
    frame["id"] = canonical_id(frame.id)
    frame["author_countries"] = frame.author_countries.fillna("").astype(str).str.strip()
    frame = frame.drop_duplicates()
    require(frame.id.is_unique, "Conflicting year or author_countries for a publication ID")
    return frame.sort_values(["year","id"]).reset_index(drop=True)


def interpretable_status(frame):
    require("id" in frame and ("status" in frame or "classified" in frame),
            "Classification coverage requires id,status or id,classified")
    x = frame[["id"]].copy()
    x["id"] = canonical_id(x.id)
    if "status" in frame:
        x["status"] = frame.status.astype("string").str.strip().str.lower()
        require(x.status.isin(["ok","missing_text","incomplete","failed"]).all(),
                "Status must be ok, missing_text, incomplete, or failed")
    if "classified" in frame:
        flags = frame.classified.astype("string").str.strip().str.lower().map(
            {"true":"ok","false":"incomplete","1":"ok","0":"incomplete",
             "1.0":"ok","0.0":"incomplete"})
        require(flags.notna().all(), "classified must be True/False or 1/0")
        if "status" in x:
            require(x.status.eq("ok").eq(flags.eq("ok")).all(),
                    "status and classified disagree")
        else:
            x["status"] = flags
    x = x.drop_duplicates()
    require(x.id.is_unique, "Conflicting classification statuses for an ID")
    return x


def labels_from_exploded(frame, metadata, status_frame=None):
    """Convert existing article_SDG_explode to the canonical long label format."""
    require({"id","SDG"} <= set(frame.columns), "SDG table requires id and SDG")
    x = frame.copy()
    x["id"] = canonical_id(x.id)
    require(x.id.isin(metadata.id).all(), "SDG table contains IDs not in metadata")
    if "year" in x or "year_clean" in x:
        x = harmonize_year(x)
        expected = x.id.map(metadata.set_index("id").year)
        require(x.year.eq(expected).all(), "Year disagrees between SDG table and metadata")
    if status_frame is None:
        status = interpretable_status(x)
    else:
        status = interpretable_status(status_frame)
        if "status" in x or "classified" in x:
            internal = interpretable_status(x).set_index("id").status.eq("ok")
            external = status.set_index("id").status.eq("ok")
            require(internal.index.isin(external.index).all() and
                    internal.eq(external.reindex(internal.index)).all(),
                    "Classification statuses disagree between inputs")
    require(status.id.isin(metadata.id).all(), "Status file contains unknown publication IDs")
    labels = x[["id","SDG"]].copy()
    labels["SDG"] = pd.to_numeric(labels.SDG, errors="raise")
    # Duplicated publication/goal pairs from an exploded metadata join count once.
    labels = labels.drop_duplicates()
    labels = labels.merge(status, on="id", how="outer", validate="many_to_one", indicator=True)
    require(not labels.status.isna().any(), "Every SDG-table ID needs explicit classification status")
    require(not ((labels._merge == "right_only") & labels.status.eq("ok")).any(),
            "A classified paper is absent from SDG table; missing rows cannot imply a negative")
    return labels[["id","status","SDG"]]


def prepare(root, metadata_path=None, labels_path=None, sdg_table=None,
            classification_status=None, metadata_only=False, lookup=None):
    private = root/"data/private/trend_aggregates"
    source = metadata_path or root/"data/articles_meta.csv"
    meta = article_country_metadata(read_selected(source, {"id","year","year_clean","author_countries"}))
    write(meta, private, "article_countries.csv")
    print("Private article-country metadata:", private/"article_countries.csv")
    if metadata_only:
        return
    if labels_path is not None and sdg_table is not None:
        raise ValueError("Use either --labels or --sdg-table, not both")
    if sdg_table is not None:
        x = read_selected(sdg_table, {"id","year","year_clean","SDG","status","classified"})
        if classification_status is not None:
            status = read_selected(classification_status, {"id","status","classified"})
        else:
            status = None
        labels = labels_from_exploded(x, meta, status)
    else:
        require(classification_status is None, "--classification-status is used with --sdg-table")
        x = read_selected(labels_path or root/"results/sdg_llm/ensemble_labels.csv",
                          {"id","SDG","status"})
        require({"id","SDG","status"} <= set(x.columns), "Labels require id,status,SDG")
        labels = labels_from_exploded(x, meta)
    a,c,v = private_aggregates(meta, labels, country_lookup() if lookup is None else lookup)
    write(a, private, "annual_sdg_counts.csv")
    write(c, private, "country_year_sdg_counts.csv")
    write(v, private, "country_coverage.csv")
    print("Prepared local aggregate inputs:", private)
    print("Review disclosure and annual totals before uploading; never publish article_countries.csv.")


def load_local_table(path):
    """Read a local trusted pickle or CSV. Pickles can execute code on load."""
    path = Path(path)
    if path.suffix.lower() in {".pkl", ".pickle"}:
        frame = pd.read_pickle(path)
    elif path.suffix.lower() == ".csv":
        frame = pd.read_csv(path, dtype={"id":"string"})
    else:
        raise ValueError("Expected .pkl, .pickle or .csv")
    require(isinstance(frame, pd.DataFrame), "Input must be a pandas DataFrame")
    if "id" not in frame.columns and frame.index.name == "id":
        frame = frame.reset_index()
    return frame


def goals_from_cell(value):
    """Handle a list of goals, a scalar goal, or a blank value."""
    import ast
    if isinstance(value, str):
        value = value.strip()
        if value.casefold() in MISSING:
            return []
        try:
            value = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            raise ValueError("SDG values must be numeric, list-like or blank") from None
    if isinstance(value, (list, tuple, set, np.ndarray)):
        items = list(value)
    elif value is None or pd.isna(value):
        items = []
    else:
        items = [value]
    out = []
    for item in items:
        require(not isinstance(item, (bool, np.bool_)), "Boolean SDG is invalid")
        try:
            number = float(item)
        except (TypeError, ValueError):
            raise ValueError("Invalid SDG value") from None
        require(np.isfinite(number) and number.is_integer() and int(number) in GOALS,
                "SDG must be an integer from 1 to 17")
        out.append(int(number))
    return sorted(set(out))


def article_pickle_labels(frame, confirm_zero=False):
    """One row per publication–goal; retain explicit classification coverage."""
    require({"id","SDG","SDG_paper"} <= set(frame.columns),
            "Article pickle requires id, year (or year_clean), SDG, SDG_paper")
    m = harmonize_year(frame).copy()
    m["id"] = canonical_id(m.id)
    require(m.id.is_unique, "Article pickle must have one row per publication")
    goals = m.SDG.map(goals_from_cell)
    flags = m.SDG_paper.astype("string").str.strip().str.lower().map(
        {"true":1,"false":0,"1":1,"0":0,"1.0":1,"0.0":0})
    invalid = m.SDG_paper.notna() & flags.isna()
    require(not invalid.any(), "SDG_paper must be binary or missing")
    positive = goals.map(bool)
    require(positive.eq(flags.eq(1).fillna(False)).all(),
            "SDG_paper and SDG labels disagree")
    if "status" in m or "classified" in m:
        status = interpretable_status(m).set_index("id").status.reindex(m.id).tolist()
        coverage_known = True
    elif flags.isna().any() or confirm_zero:
        # Explicit missing flag marks unclassified; 0 means successful negative.
        status = np.where(flags.isna(), "incomplete", "ok")
        coverage_known = True
    else:
        # A legacy binary flag may have collapsed unclassified records to 0.
        # Positive counts remain known; classified denominators cannot be recovered.
        status = np.where(positive, "ok", "incomplete")
        coverage_known = False
    rows = []
    for pid, assigned, st in zip(m.id, goals, status):
        require(not assigned or st == "ok", "Unclassified paper has positive SDGs")
        rows.extend((pid, st, goal) for goal in (assigned or [None]))
    return m, pd.DataFrame(rows, columns=["id","status","SDG"]), coverage_known


def study_locations(frame, articles, lookup):
    """Normalize/deduplicate study-country names before equal country weighting."""
    require({"id","study_country"} <= set(frame.columns),
            "Study country input requires id,study_country")
    f = frame[["id","study_country"]].copy()
    f["id"] = canonical_id(f.id)
    require(f.id.isin(articles.id).all(), "Study country input contains unknown publication IDs")
    pairs, unknown = [], Counter()
    for pid, raw in f.itertuples(index=False, name=None):
        if pd.isna(raw):
            continue
        for item in str(raw).split(";"):
            code = normalize_country(item, lookup)
            if code:
                pairs.append((pid, code))
            elif item.strip().casefold() not in MISSING:
                unknown[item.strip()] += 1
    require(not unknown, f"Unmapped study-country names (review locally): {dict(unknown)}")
    p = pd.DataFrame(pairs, columns=["id","country"]).drop_duplicates()
    p = p.sort_values(["id","country"]).groupby("id").country.agg(";".join)
    return articles[["id","year"]].assign(study_country=articles.id.map(p).fillna(""))


def write_two_file_aggregates(meta, labels, coverage_known, lookup, folder, geographic_col):
    # The shared counter treats semicolon-separated occurrences as weights.
    # Study country lists were deduplicated beforehand, so weights are equal
    # across distinct study locations. Affiliation occurrence weights differ.
    work = meta.rename(columns={geographic_col:"author_countries"}) if geographic_col != "author_countries" else meta
    a,c,v = private_aggregates(work, labels, lookup)
    if not coverage_known:
        # The internal classification counts are only a lower bound. Never
        # expose them as actual coverage, and do not compute classified rates.
        for f, cols in [(a,["n_classified"]), (c,["n_classified","w_classified"]),
                        (v,["n_classified","n_classified_country"])]:
            for col in cols:
                f[col] = pd.NA
    write(a, folder, "annual_sdg_counts.csv")
    write(c, folder, "country_year_sdg_counts.csv")
    write(v, folder, "country_coverage.csv")
    # Output tables based on universally recoverable denominators.
    y = a.drop(columns=["SDG","n_sdg"]).drop_duplicates("year").copy()
    y["sdg_share_all_publications"] = y.n_any / y.n_publications.replace(0,np.nan)
    y["sdg_share_classified"] = y.n_any / y.n_classified.replace(0,np.nan) if coverage_known else np.nan
    for col,name in [("n_publications","publication_change_pct"),("n_any","sdg_change_pct")]:
        prev=y[col].shift()
        y[name]=100*(y[col]-prev)/prev.replace(0,np.nan)
    write(y, folder/"results", "annual_publication_trends.csv")
    goals=a.copy()
    goals["share_all_publications"]=goals.n_sdg/goals.n_publications.replace(0,np.nan)
    goals["share_sdg_publications"]=goals.n_sdg/goals.n_any.replace(0,np.nan)
    goals["share_classified"]=goals.n_sdg/goals.n_classified.replace(0,np.nan) if coverage_known else np.nan
    write(goals, folder/"results", "annual_sdg_trends.csv")
    p = goals.assign(period=goals.year.map(lambda yr: "1894–1914" if yr<1915 else "2015–2022" if yr>=2015 else f"{1915+((yr-1915)//10)*10}–{1924+((yr-1915)//10)*10}"))
    p = p.groupby(["period","SDG"],as_index=False)[["n_publications","n_classified","n_any","n_sdg"]].sum(min_count=1)
    p["share_sdg_publications"] = p.n_sdg/p.n_any.replace(0,np.nan)
    p["share_all_assignments"] = p.n_sdg/p.groupby("period").n_sdg.transform("sum").replace(0,np.nan)
    write(p,folder/"results","period_sdg_trends.csv")
    overall = goals.groupby("SDG",as_index=False)[["n_publications","n_classified","n_any","n_sdg"]].sum(min_count=1)
    overall["share_sdg_publications"] = overall.n_sdg/overall.n_any.replace(0,np.nan)
    overall["share_all_publications"] = overall.n_sdg/overall.n_publications.replace(0,np.nan)
    write(overall,folder/"results","overall_sdg_counts.csv")
    cov=v.copy()
    cov["country_coverage"]=cov.n_country/cov.n_publications.replace(0,np.nan)
    cov["sdg_country_coverage"]=cov.n_any_country/cov.n_any.replace(0,np.nan)
    cov["classified_country_coverage"]=cov.n_classified_country/cov.n_classified.replace(0,np.nan) if coverage_known else np.nan
    write(cov,folder/"results","country_coverage_by_year.csv")
    # Preserve the affiliation analysis period; study locations use all years.
    geo = c[c.year >= COUNTRY_START].copy() if geographic_col == "author_countries" else c.copy()
    geo_v = v[v.year >= COUNTRY_START].copy() if geographic_col == "author_countries" else v.copy()
    cy=geo.copy()
    cy["share_classified"]=cy.n_sdg/cy.n_classified.replace(0,np.nan) if coverage_known else np.nan
    cy["share_all_publications"]=cy.n_sdg/cy.n_publications.replace(0,np.nan)
    cy["share_sdg_publications"]=cy.n_sdg/cy.n_any.replace(0,np.nan)
    cy["fractional_share_sdg_publications"]=cy.w_sdg/cy.w_any.replace(0,np.nan)
    write(cy,folder/"results","country_sdg_year_trends.csv")
    base=geo.drop(columns=["SDG","n_sdg","w_sdg"]).drop_duplicates(["year","country"])
    cols=["n_publications","n_classified","n_any","w_publications","w_classified","w_any"]
    def summary(keys):
        out=base.groupby(keys,as_index=False)[cols].sum(min_count=1)
        out["sdg_share_all_publications"]=out.n_any/out.n_publications.replace(0,np.nan)
        out["fractional_sdg_share_all_publications"]=out.w_any/out.w_publications.replace(0,np.nan)
        out["sdg_share_classified"]=out.n_any/out.n_classified.replace(0,np.nan) if coverage_known else np.nan
        out["fractional_sdg_share_classified"]=out.w_any/out.w_classified.replace(0,np.nan) if coverage_known else np.nan
        return out
    cy_base=summary(["year","country"]).merge(v[["year","n_any_country"]],on="year",validate="many_to_one")
    cy_base["fractional_share_of_country_known_sdg"]=cy_base.w_any/cy_base.n_any_country.replace(0,np.nan)
    write(cy_base,folder/"results","country_year_trends.csv")
    write(summary(["country"]),folder/"results","country_overall.csv")
    base["period"]=(np.where(base.year<2000,"1988–1999","2000–2022") if geographic_col=="author_countries"
                    else np.where(base.year<1950,"1894–1949",np.where(base.year<2000,"1950–1999","2000–2022")))
    write(summary(["period","country"]),folder/"results","country_period_trends.csv")
    profile=geo.groupby(["country","SDG"],as_index=False)[COUNTRY[3:]].sum(min_count=1)
    profile["share_sdg_publications"]=profile.n_sdg/profile.n_any.replace(0,np.nan)
    profile["fractional_share_sdg_publications"]=profile.w_sdg/profile.w_any.replace(0,np.nan)
    profile["share_classified"]=profile.n_sdg/profile.n_classified.replace(0,np.nan) if coverage_known else np.nan
    profile["fractional_share_classified"]=profile.w_sdg/profile.w_classified.replace(0,np.nan) if coverage_known else np.nan
    write(profile,folder/"results","country_sdg_profile.csv")
    z=cy_base.dropna(subset=["fractional_share_of_country_known_sdg"])
    diversity=(1-z.groupby("year").fractional_share_of_country_known_sdg.apply(lambda s:(s**2).sum())).rename("simpson_diversity")
    d=geo_v[["year","n_any_country"]].merge(diversity,on="year",how="left")
    usa=z[z.country=="USA"].set_index("year").fractional_share_of_country_known_sdg
    d["usa_fractional_share"]=d.year.map(usa)
    d.loc[d.n_any_country>0,"usa_fractional_share"]=d.loc[d.n_any_country>0,"usa_fractional_share"].fillna(0)
    write(d,folder/"results","country_diversity_by_year.csv")
    return a,c,v


def prepare_two_files(root, articles_path, study_path, confirm_zero=False, lookup=None):
    """Process the two local files; never publish pickle contents or IDs."""
    articles, labels, known = article_pickle_labels(load_local_table(articles_path),confirm_zero)
    lookup = country_lookup() if lookup is None else lookup
    # Include ISO3 codes from aliases in lookup even for already-normalized entries.
    lookup = {**{code.casefold():code for code in ALIASES.values()},**lookup}
    locations=study_locations(load_local_table(study_path),articles,lookup)
    folder=root/"data/private/study_country_aggregates"
    write(locations, folder, "article_study_countries.csv")
    write_two_file_aggregates(locations,labels,known,lookup,folder,"study_country")
    if "author_countries" in articles.columns:
        meta=article_country_metadata(articles)
        affiliation=root/"data/private/trend_aggregates"
        write(meta,affiliation,"article_countries.csv")
        write_two_file_aggregates(meta,labels,known,lookup,affiliation,"author_countries")
        print("Optional affiliation-country outputs:",affiliation)
    else:
        print("No author_countries column: author-affiliation analysis cannot be reconstructed.")
    if not known:
        print("WARNING: binary SDG_paper alone does not distinguish unclassified papers. Classified counts/rates are blank. Use an explicit status or classified column in the same pickle to recover them.")
    print("Study-country aggregates and results:",folder)
    print("Review aggregates before uploading. Keep article-level data private.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--metadata", type=Path, help="Local CSV: id, year or year_clean, author_countries")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--labels", type=Path, help="Long LLM ensemble output: id,status,SDG")
    group.add_argument("--sdg-table", type=Path, help="Existing exploded publication–SDG table")
    parser.add_argument("--classification-status", type=Path, help="Coverage CSV: id,status or id,classified")
    parser.add_argument("--metadata-only", action="store_true", help="Export article_countries.csv only")
    parser.add_argument("--articles-pkl", type=Path, help="Trusted local article_SDG.pkl")
    parser.add_argument("--study-countries", type=Path, help="Local Study_ctr.csv or trusted .pkl")
    parser.add_argument("--confirm-zero-is-classified", action="store_true", help="Only when every binary zero is a confirmed successful negative")
    args = parser.parse_args(argv)
    if args.articles_pkl is not None or args.study_countries is not None:
        require(args.articles_pkl is not None and args.study_countries is not None, "Both --articles-pkl and --study-countries are required")
        require(not any([args.metadata,args.labels,args.sdg_table,args.classification_status,args.metadata_only]), "Two-file mode cannot be combined with legacy inputs")
        prepare_two_files(args.root,args.articles_pkl,args.study_countries,args.confirm_zero_is_classified)
        return
    require(not args.confirm_zero_is_classified, "--confirm-zero-is-classified requires two-file mode")
    prepare(args.root, args.metadata, args.labels, args.sdg_table,
            args.classification_status, args.metadata_only)


if __name__ == "__main__":
    main()

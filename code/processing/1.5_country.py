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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--metadata", type=Path, help="Local CSV: id, year or year_clean, author_countries")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--labels", type=Path, help="Long LLM ensemble output: id,status,SDG")
    group.add_argument("--sdg-table", type=Path, help="Existing exploded publication–SDG table")
    parser.add_argument("--classification-status", type=Path, help="Coverage CSV: id,status or id,classified")
    parser.add_argument("--metadata-only", action="store_true", help="Export article_countries.csv only")
    args = parser.parse_args(argv)
    prepare(args.root, args.metadata, args.labels, args.sdg_table,
            args.classification_status, args.metadata_only)


if __name__ == "__main__":
    main()

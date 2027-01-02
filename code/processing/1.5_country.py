"""Study-country and SDG trend aggregation from two local source files.

Only aggregate tables are written, directly under results/tables.
Source pickles are trusted local files, never public replication artifacts.
"""
from pathlib import Path
import argparse
from collections import Counter
import numpy as np
import pandas as pd

GOALS = list(range(1, 18))
YEARS = range(1894, 2023)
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
    "brunei": "BRN", "côte d’ivoire": "CIV", "st. helena": "SHN",
    "palestinian territories": "PSE",
    # Preserve historical states and subnational study locations separately.
    "german democratic republic": "LOC_GERMAN_DEMOCRATIC_REPUBLIC",
    "yugoslavia": "LOC_YUGOSLAVIA", "czechoslovakia": "LOC_CZECHOSLOVAKIA",
    "netherlands antilles": "LOC_NETHERLANDS_ANTILLES",
    "saxony": "LOC_SAXONY", "parma": "LOC_PARMA", "brunswick": "LOC_BRUNSWICK",
    "hamburg": "LOC_HAMBURG", "hanover": "LOC_HANOVER", "oldenburg": "LOC_OLDENBURG",
    "bavaria": "LOC_BAVARIA", "prussia": "LOC_PRUSSIA", "sardinia": "LOC_SARDINIA",
    "tibet": "LOC_TIBET", "nassau": "LOC_NASSAU", "somaliland": "LOC_SOMALILAND",
    "baden": "LOC_BADEN", "zanzibar": "LOC_ZANZIBAR",
}
ANNUAL = ["year", "SDG", "n_publications", "n_classified", "n_any", "n_sdg"]
COUNTRY = ["year", "country", "SDG", "n_publications", "n_classified", "n_any",
           "n_sdg", "w_publications", "w_classified", "w_any", "w_sdg"]
COVERAGE = ["year", "n_publications", "n_classified", "n_any",
            "n_country", "n_classified_country", "n_any_country"]


def require(condition, message):
    if not condition:
        raise ValueError(message)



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
    require(c.country.str.fullmatch(r"(?:[A-Z]{3}|LOC_[A-Z_]+)").fillna(False).all(), "Use ISO3 or documented LOC_ historical/regional codes")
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



def aggregate_counts(metadata, labels, lookup):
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
    # Each semicolon entry represents one distinct normalized study location.
    # Normalize before deduplication; unresolved names require manual review.
    records, unknown = [], Counter()
    for pid, raw in m[["id","study_country"]].itertuples(index=False, name=None):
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
    require(not unknown, f"Unmapped study-country names (resolve locally before rerunning): {dict(unknown)}")
    weights = pd.DataFrame(records, columns=["id","country","w"])
    m["known"] = m.id.isin(weights.id)
    m["classified_known"] = m.classified & m.known
    m["any_known"] = m.any_sdg & m.known
    v = m.groupby("year").agg(n_country=("known","sum"),n_classified_country=("classified_known","sum"),n_any_country=("any_known","sum")).reindex(YEARS,fill_value=0).join(totals).reset_index()[COVERAGE]
    require(not weights.empty, "No usable study-country entries")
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



def load_local_table(path):
    """Read a local trusted pickle or CSV. Pickles can execute code on load."""
    path = Path(path)
    if path.suffix.lower() in {".pkl", ".pickle"}:
        frame = pd.read_pickle(path)
    elif path.suffix.lower() == ".csv" or path.name.lower().endswith(".csv.gz"):
        with path.open("rb") as stream:
            gzip_magic = stream.read(2) == b"\x1f\x8b"
        frame = pd.read_csv(path, dtype={"id":"string"}, compression="gzip" if gzip_magic else None)
    else:
        raise ValueError("Expected .pkl, .pickle, .csv or .csv.gz")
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



def period(year):
    if year < 1915:
        return "1894–1914"
    if year >= 2015:
        return "2015–2022"
    lo = 1915 + ((year - 1915) // 10) * 10
    return f"{lo}–{lo+9}"


def ratio(num, den):
    return num / den.replace(0, np.nan)


def reuse_annual_classification_coverage(a, v, root):
    """Use only the existing LLM-ensemble aggregate if all positive counts match."""
    path=root/"data/validation/yearly_method_counts.csv"
    if not path.is_file():
        return False
    prior=pd.read_csv(path)
    required={"method","year","SDG","n_sdg","n_any","n_classified"}
    if not required<=set(prior):
        print("Existing classifier summary lacks required fields; classified totals remain blank.")
        return False
    prior=prior.loc[prior.method.eq("LLM_ensemble"),["year","SDG","n_sdg","n_any","n_classified"]]
    if prior.duplicated(["year","SDG"]).any() or len(prior)!=len(a):
        print("Existing LLM summary has different year/goal keys; classified totals remain blank.")
        return False
    compare=a[["year","SDG","n_sdg","n_any","n_publications"]].merge(
        prior,on=["year","SDG"],how="outer",suffixes=("_current","_prior"),validate="one_to_one")
    if not (compare.n_sdg_current.eq(compare.n_sdg_prior).all()
            and compare.n_any_current.eq(compare.n_any_prior).all()
            and compare.n_classified.notna().all()
            and compare.n_classified.between(compare.n_any_current,compare.n_publications).all()
            and (compare.n_classified%1==0).all()
            and compare.groupby("year").n_classified.nunique().eq(1).all()):
        print("Existing LLM summary disagrees with article counts; classified totals remain blank.")
        return False
    by_year=compare.drop_duplicates("year").set_index("year").n_classified
    a["n_classified"]=a.year.map(by_year).astype(int)
    v["n_classified"]=v.year.map(by_year).astype(int)
    print("Reused verified year-level classification coverage from data/validation/yearly_method_counts.csv.")
    return True



def result_tables(a, c, v, coverage_known, root):
    trends = root/"results/tables/sdg_trends"
    country = root/"results/tables/study_country"
    # If classification status is unavailable, the internal classified counts
    # are lower bounds only. Leave those fields blank in every delivered table.
    if not coverage_known:
        for f, cols in [(a,["n_classified"]), (c,["n_classified","w_classified"]),
                        (v,["n_classified","n_classified_country"])]:
            for col in cols:
                f[col] = np.nan
        reuse_annual_classification_coverage(a,v,root)

    y = a.drop(columns=["SDG","n_sdg"]).drop_duplicates("year").sort_values("year").copy()
    y["n_unclassified"] = y.n_publications-y.n_classified
    y["sdg_share_all_publications"] = ratio(y.n_any,y.n_publications)
    y["sdg_share_classified"] = ratio(y.n_any,y.n_classified)
    for col,name in [("n_publications","publication_change_pct"),("n_any","sdg_change_pct")]:
        prev=y[col].shift()
        y[name]=100*ratio(y[col]-prev,prev)
    write(y,trends,"annual_publication_trends.csv")
    goals=a.copy()
    goals["share_all_publications"]=ratio(goals.n_sdg,goals.n_publications)
    goals["share_sdg_publications"]=ratio(goals.n_sdg,goals.n_any)
    goals["share_classified"]=ratio(goals.n_sdg,goals.n_classified)
    # One annual SDG file includes both counts and shares; no duplicate output.
    write(goals,trends,"annual_sdg_counts.csv")
    p=goals.assign(period=goals.year.map(period)).groupby(["period","SDG"],as_index=False)[["n_publications","n_classified","n_any","n_sdg"]].sum(min_count=1)
    p["share_sdg_publications"]=ratio(p.n_sdg,p.n_any)
    p["share_all_assignments"]=ratio(p.n_sdg,p.groupby("period").n_sdg.transform("sum"))
    write(p,trends,"period_sdg_trends.csv")
    overall=goals.groupby("SDG",as_index=False)[["n_publications","n_classified","n_any","n_sdg"]].sum(min_count=1)
    overall["share_sdg_publications"]=ratio(overall.n_sdg,overall.n_any)
    overall["share_all_publications"]=ratio(overall.n_sdg,overall.n_publications)
    overall["share_classified"]=ratio(overall.n_sdg,overall.n_classified)
    write(overall,trends,"overall_sdg_counts.csv")

    cov=v.copy()
    cov["country_coverage"]=ratio(cov.n_country,cov.n_publications)
    cov["sdg_country_coverage"]=ratio(cov.n_any_country,cov.n_any)
    cov["classified_country_coverage"]=ratio(cov.n_classified_country,cov.n_classified)
    write(cov,country,"country_coverage.csv")
    cy=c.copy()
    cy["share_all_publications"]=ratio(cy.n_sdg,cy.n_publications)
    cy["share_sdg_publications"]=ratio(cy.n_sdg,cy.n_any)
    cy["share_classified"]=ratio(cy.n_sdg,cy.n_classified)
    cy["fractional_share_sdg_publications"]=ratio(cy.w_sdg,cy.w_any)
    write(cy,country,"country_year_sdg_counts.csv")
    base=c.drop(columns=["SDG","n_sdg","w_sdg"]).drop_duplicates(["year","country"])
    cols=["n_publications","n_classified","n_any","w_publications","w_classified","w_any"]
    def summary(keys):
        out=base.groupby(keys,as_index=False)[cols].sum(min_count=1)
        out["sdg_share_all_publications"]=ratio(out.n_any,out.n_publications)
        out["fractional_sdg_share_all_publications"]=ratio(out.w_any,out.w_publications)
        out["sdg_share_classified"]=ratio(out.n_any,out.n_classified)
        out["fractional_sdg_share_classified"]=ratio(out.w_any,out.w_classified)
        return out
    cy_base=summary(["year","country"]).merge(v[["year","n_any_country"]],on="year",validate="many_to_one")
    cy_base["fractional_share_of_country_known_sdg"]=ratio(cy_base.w_any,cy_base.n_any_country)
    write(cy_base,country,"country_year_trends.csv")
    write(summary(["country"]),country,"country_overall.csv")
    base["period"]=np.where(base.year<1950,"1894–1949",np.where(base.year<2000,"1950–1999","2000–2022"))
    write(summary(["period","country"]),country,"country_period_trends.csv")
    profile=c.groupby(["country","SDG"],as_index=False)[COUNTRY[3:]].sum(min_count=1)
    profile["share_sdg_publications"]=ratio(profile.n_sdg,profile.n_any)
    profile["fractional_share_sdg_publications"]=ratio(profile.w_sdg,profile.w_any)
    profile["share_classified"]=ratio(profile.n_sdg,profile.n_classified)
    write(profile,country,"country_sdg_profile.csv")
    z=cy_base.dropna(subset=["fractional_share_of_country_known_sdg"])
    diversity=(1-z.groupby("year").fractional_share_of_country_known_sdg.apply(lambda s:(s**2).sum())).rename("simpson_diversity")
    d=v[["year","n_any_country"]].merge(diversity,on="year",how="left")
    usa=z[z.country=="USA"].set_index("year").fractional_share_of_country_known_sdg
    d["usa_fractional_share"]=d.year.map(usa)
    d.loc[d.n_any_country>0,"usa_fractional_share"]=d.loc[d.n_any_country>0,"usa_fractional_share"].fillna(0)
    write(d,country,"country_diversity_by_year.csv")


def prepare_two_files(root, articles_path, study_path, confirm_zero=False, lookup=None):
    articles,labels,known=article_pickle_labels(load_local_table(articles_path),confirm_zero)
    lookup=country_lookup() if lookup is None else lookup
    lookup={**{code.casefold():code for code in ALIASES.values()},**lookup}
    locations=study_locations(load_local_table(study_path),articles,lookup)
    annual,counts,coverage=aggregate_counts(locations,labels,lookup)
    result_tables(annual,counts,coverage,known,root)
    if not known:
        print("Publication-level classification status unavailable: country-specific classified counts/rates remain blank; annual totals were reused if verified.")
    print("Aggregate outputs: results/tables/sdg_trends and results/tables/study_country")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument("--articles-pkl",type=Path,help="Trusted local article_SDG.pkl")
    parser.add_argument("--study-countries",type=Path,help="Local Study_ctr.csv or trusted Study_ctr.pkl")
    parser.add_argument("--confirm-zero-is-classified",action="store_true",help="Only if every zero is a confirmed successful negative")
    args=parser.parse_args(argv)
    articles=args.articles_pkl or args.root/"data/article_SDG.pkl"
    study=args.study_countries
    if study is None:
        options=[args.root/"data/Study_ctr.csv",args.root/"data/Study_ctr.csv.gz",args.root/"data/Study_ctr.pkl"]
        found=[p for p in options if p.is_file()]
        require(len(found)==1,"Provide exactly one of data/Study_ctr.csv, data/Study_ctr.csv.gz or data/Study_ctr.pkl (or specify --study-countries)")
        study=found[0]
    prepare_two_files(args.root,articles,study,args.confirm_zero_is_classified)


if __name__=="__main__":
    main()

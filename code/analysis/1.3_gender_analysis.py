"""Aggregate gender indicators by year, SDG and classification threshold.

Reuses the article SDG source and existing trend results, if present.
Only aggregate results are written. Gender is inferred, not self-reported.
"""
from pathlib import Path
import argparse
import math
import runpy
import warnings
import numpy as np
import pandas as pd

GOALS = list(range(1,18))
METRICS = ["female_first","female_last","female_percent"]
VARIANTS = ["no_threshold","threshold_070"]
GENDER_COLS = ["id",*METRICS,"n_authors"]


def require(condition,message):
    if not condition:
        raise ValueError(message)


def ratio(num,den):
    return num/den.replace(0,np.nan)


def binary(s,name):
    x=s.astype("string").str.strip().str.lower()
    out=x.map({"true":1.0,"false":0.0,"1":1.0,"0":0.0,"1.0":1.0,"0.0":0.0})
    require(not (s.notna() & out.isna()).any(), f"{name} must be Boolean, 0/1 or missing")
    return out.astype(float)


def read_gender(path, default_variant, processing):
    x=processing["load_local_table"](path)
    require(set(GENDER_COLS)<=set(x.columns),f"{path.name}: missing {set(GENDER_COLS)-set(x.columns)}")
    x=x[[c for c in GENDER_COLS+["variant","year","year_clean","category"] if c in x.columns]].copy()
    x["id"]=processing["canonical_id"](x.id)
    if "variant" not in x:
        x["variant"]=default_variant
    require(x.variant.isin(VARIANTS).all(),"variant must be no_threshold or threshold_070")
    if "year" in x or "year_clean" in x:
        x=processing["harmonize_year"](x)
    x=x.drop(columns="year_clean",errors="ignore")
    for col in ["female_first","female_last"]:
        x[col]=binary(x[col],col)
    for col in ["female_percent","n_authors"]:
        x[col]=pd.to_numeric(x[col],errors="raise")
    require(x.female_percent.dropna().between(0,1).all(),"female_percent must be a proportion between 0 and 1")
    n=x.n_authors.dropna()
    require(np.isfinite(n).all() and (n>=1).all() and (n%1==0).all(),"n_authors must be a positive integer or missing")
    if "category" in x:
        x["category"]=x.category.astype("string").str.strip().replace("",pd.NA)
    x=x.drop_duplicates()
    require(not x.duplicated(["id","variant"]).any(),"Conflicting gender records for a publication and variant")
    # Full-team match follows the original notebook's complete-case rule.
    matched=x[METRICS+["n_authors"]].notna().all(axis=1)
    g=x.loc[matched]
    require(np.allclose(g.female_percent*g.n_authors,np.round(g.female_percent*g.n_authors),atol=1e-3,rtol=0),
            "Female proportion must correspond to an integer author count")
    solo=g.n_authors.eq(1)
    require((g.loc[solo,"female_first"]==g.loc[solo,"female_last"]).all() and
            np.allclose(g.loc[solo,"female_first"],g.loc[solo,"female_percent"]),
            "Inconsistent single-author gender indicators")
    return x


def article_data(root,article_path,processing):
    source=processing["load_local_table"](article_path)
    articles,labels,known=processing["article_pickle_labels"](source)
    base=articles[["id","year"]].copy()
    if "category" in articles:
        base["category"]=articles.category.astype("string").str.strip().replace("",pd.NA)
    positive=labels[labels.SDG.notna()][["id","SDG"]].copy()
    positive["SDG"]=positive.SDG.astype(int)
    base["sdg_group"]="unclassified" if known else "no_recorded_sdg"
    if known:
        ok=labels.loc[labels.status.eq("ok"),"id"].unique()
        base.loc[base.id.isin(ok),"sdg_group"]="non_sdg"
    base.loc[base.id.isin(positive.id),"sdg_group"]="sdg"
    base["has_sdg"]=base.sdg_group.eq("sdg")
    # Compute only the necessary trend totals directly from the same source.
    # Prefer the previous analysis's output if its keys/counts match.
    years=pd.Index(range(1894,2023),name="year")
    y=base.groupby("year").agg(n_publications=("id","size"),n_any=("has_sdg","sum")).reindex(years,fill_value=0).reset_index()
    if known:
        nc=base.sdg_group.ne("unclassified").groupby(base.year).sum()
        y["n_classified"]=y.year.map(nc).fillna(0).astype(int)
    else:
        y["n_classified"]=np.nan
    long=positive.merge(base[["id","year"]],on="id",validate="many_to_one")
    idx=pd.MultiIndex.from_product([years,GOALS],names=["year","SDG"])
    annual=long.groupby(["year","SDG"]).size().reindex(idx,fill_value=0).rename("n_sdg").reset_index()
    trend=root/"results/tables/sdg_trends/annual_sdg_counts.csv"
    if trend.is_file():
        prior=pd.read_csv(trend)
        require({"year","SDG","n_sdg","n_publications","n_any"}<=set(prior),"Existing annual SDG trend table has wrong schema; rerun trend analysis")
        require(not prior.duplicated(["year","SDG"]).any(),"Duplicate rows in existing annual trend table")
        check=annual.merge(prior[["year","SDG","n_sdg"]],on=["year","SDG"],how="outer",suffixes=("_new","_prior"),validate="one_to_one")
        old_y=prior[["year","n_publications","n_any"]].drop_duplicates()
        agree=not old_y.year.duplicated().any() and len(old_y)==len(y) and np.array_equal(old_y.sort_values("year").to_numpy(),y[["year","n_publications","n_any"]].sort_values("year").to_numpy())
        if agree and check.n_sdg_new.eq(check.n_sdg_prior).all():
            annual=prior[["year","SDG","n_sdg"]].copy()
            if "n_classified" in prior:
                cv=prior[["year","n_classified"]].drop_duplicates()
                if not cv.year.duplicated().any() and cv.n_classified.notna().all():
                    cv=y[["year","n_any","n_publications"]].merge(cv,on="year",validate="one_to_one")
                    if len(cv)==len(y) and cv.n_classified.between(cv.n_any,cv.n_publications).all():
                        if not known:
                            # Reuse global coverage only, not publication-level classification.
                            y["n_classified"]=y.year.map(cv.set_index("year").n_classified)
                        elif not y.set_index("year").n_classified.eq(cv.set_index("year").n_classified).all():
                            warnings.warn("Previous classification coverage differs; using current article status.")
            print("Reused existing annual SDG trend counts after verification against article source.")
        else:
            warnings.warn("Previous trend results differ from current article source; using recomputed counts without overwriting previous outputs.")
    else:
        print("Annual trend counts calculated from article_SDG.pkl; no additional trend input required.")
    return base,positive,y,annual,known


def attach_variant(base,g,variant):
    z=g[g.variant.eq(variant)].drop(columns="variant").copy()
    require(z.id.isin(base.id).all(),f"{variant} gender input has publication IDs absent from article_SDG")
    if "year" in z:
        require(z.year.eq(z.id.map(base.set_index("id").year)).all(),"Gender and SDG publication years disagree")
        z=z.drop(columns="year")
    if "category" in z and "category" in base:
        expected=z.id.map(base.set_index("id").category)
        both=expected.notna()&z.category.notna()
        require(z.loc[both,"category"].eq(expected[both]).all(),"Gender and SDG category fields disagree")
        z=z.rename(columns={"category":"gender_category"})
    out=base.merge(z,on="id",how="left",validate="one_to_one")
    if "gender_category" in out:
        out["category"]=out.category.fillna(out.gender_category)
        out=out.drop(columns="gender_category")
    out["gender_matched"]=out[METRICS+["n_authors"]].notna().all(axis=1)
    return out


def summarize(frame,keys):
    """Publication-weighted means; input must have one row per publication/group."""
    x=frame.copy()
    x["single_author"]=x.n_authors.eq(1)
    x["female_single"]=x.single_author & x.female_first.eq(1)
    r=x.groupby(keys,as_index=False,dropna=False).agg(
        n_gender_matched=("id","size"),n_female_first=("female_first","sum"),
        n_female_last=("female_last","sum"),mean_female_authorship=("female_percent","mean"),
        n_single_author=("single_author","sum"),n_female_single=("female_single","sum"))
    r["prop_female_first"]=ratio(r.n_female_first,r.n_gender_matched)
    r["prop_female_last"]=ratio(r.n_female_last,r.n_gender_matched)
    # Original measure vs a different, commonly used solo-authorship denominator.
    r["prop_female_single_all_papers"]=ratio(r.n_female_single,r.n_gender_matched)
    r["prop_female_among_single_authored"]=ratio(r.n_female_single,r.n_single_author)
    return r


def group_tables(z,positive,annual,yearly,variant):
    matched=z[z.gender_matched].copy()
    # Do NOT explode goal labels for all-paper or binary-SDG statistics.
    year_all=summarize(matched.assign(group="all"),["year","group"])
    year_sdg=summarize(matched.rename(columns={"sdg_group":"group"}),["year","group"])
    totals=z.assign(group=z.sdg_group).groupby(["year","group"]).size().rename("n_group_publications").reset_index()
    totals=pd.concat([totals,yearly[["year","n_publications"]].rename(columns={"n_publications":"n_group_publications"}).assign(group="all")],ignore_index=True)
    annual_gender=totals.merge(pd.concat([year_all,year_sdg],ignore_index=True),on=["year","group"],how="left",validate="one_to_one").merge(yearly,on="year",validate="many_to_one")
    overall=totals.groupby("group",as_index=False).n_group_publications.sum().merge(
        pd.concat([summarize(matched.assign(group="all"),["group"]),summarize(matched.rename(columns={"sdg_group":"group"}),["group"])],ignore_index=True),
        on="group",how="left",validate="one_to_one")

    long=positive.merge(matched,on="id",validate="many_to_one")
    by_goal_year=annual.merge(summarize(long,["year","SDG"]),on=["year","SDG"],how="left",validate="one_to_one")
    by_goal=annual.groupby("SDG",as_index=False).n_sdg.sum().merge(summarize(long,["SDG"]),on="SDG",how="left",validate="one_to_one")
    # Zero matched papers is a count of zero, not a measured zero gender proportion.
    for f in (annual_gender,overall,by_goal_year,by_goal):
        for col in ["n_gender_matched","n_female_first","n_female_last","n_single_author","n_female_single"]:
            f[col]=f[col].fillna(0).astype(int)
    annual_gender["gender_coverage"]=ratio(annual_gender.n_gender_matched,annual_gender.n_group_publications)
    overall["gender_coverage"]=ratio(overall.n_gender_matched,overall.n_group_publications)
    by_goal_year["gender_coverage"]=ratio(by_goal_year.n_gender_matched,by_goal_year.n_sdg)
    by_goal["gender_coverage"]=ratio(by_goal.n_gender_matched,by_goal.n_sdg)
    # Unique-paper denominator for any-SDG benchmark, never sum goal assignments.
    benchmark=year_sdg[year_sdg.group.eq("sdg")][["year","prop_female_first","prop_female_last","mean_female_authorship"]].rename(columns={"prop_female_first":"all_sdg_prop_female_first","prop_female_last":"all_sdg_prop_female_last","mean_female_authorship":"all_sdg_mean_female_authorship"})
    by_goal_year=by_goal_year.merge(benchmark,on="year",how="left",validate="many_to_one")
    return [f.assign(variant=variant) for f in (annual_gender,overall,by_goal_year,by_goal)]


def distribution_table(z,positive):
    """SI Table 4: denominator is SDG-related papers in each match group."""
    sdg=z[z.has_sdg][["id","gender_matched"]]
    hits=positive.merge(sdg,on="id",validate="many_to_one")
    out=pd.DataFrame({"SDG":GOALS})
    for name,subset,den in [
        ("with_gender",hits[hits.gender_matched],int(sdg.gender_matched.sum())),
        ("without_gender",hits[~hits.gender_matched],int((~sdg.gender_matched).sum())),
        ("overall",hits,len(sdg))]:
        out[f"n_{name}"]=out.SDG.map(subset.groupby("SDG").size()).fillna(0).astype(int)
        out[f"denominator_{name}"]=den
        out[f"pct_{name}"]=100*out[f"n_{name}"]/den if den else np.nan
    out["with_minus_overall_pp"]=out.pct_with_gender-out.pct_overall
    return out


def threshold_comparison(z0,z1):
    """SI Table 5 descriptive comparison plus overlap-aware paper-level SE.

    Difference of two available-case means; influence contributions from
    the same publication are combined, rather than assuming independent
    samples. Approximate normal test treats publications as independent.
    """
    joined=z0[["id","gender_matched",*METRICS]].merge(z1[["id","gender_matched",*METRICS]],on="id",validate="one_to_one",suffixes=("_no","_threshold"))
    rows=[]
    for col in METRICS:
        x=joined[col+"_no"].where(joined.gender_matched_no)
        y=joined[col+"_threshold"].where(joined.gender_matched_threshold)
        n,m=x.count(),y.count()
        av,bv=x.mean(),y.mean()
        diff=av-bv
        se=np.sqrt(((x-av).fillna(0)/n-(y-bv).fillna(0)/m).pow(2).sum()) if n and m else np.nan
        stat=diff/se if se>0 else np.nan
        p=math.erfc(abs(stat)/math.sqrt(2)) if np.isfinite(stat) else np.nan
        rows.append({"measure":col,"n_no_threshold":n,"n_threshold_070":m,
                     "n_overlap":int((x.notna()&y.notna()).sum()),
                     "no_threshold":av,"threshold_070":bv,"difference_pp":100*diff,
                     "overlap_aware_se":se,"z_approx":stat,"p_approx":p if p != 0 else np.nan,
                     "p_value_display":"<1e-300" if p == 0 else (f"{p:.4g}" if np.isfinite(p) else "")})
    return pd.DataFrame(rows)


def decomposition(z,positive):
    """SI Table 6: expected female proportion by category and category–decade."""
    if "category" not in z or not z.category.notna().any():
        return None
    d=z.loc[z.gender_matched & z.category.notna(),["id","year","category","female_percent"]].copy()
    if d.empty:
        return None
    d["decade"]=(d.year//10)*10
    d["expected_subfield"]=d.groupby("category").female_percent.transform("mean")
    d["expected_subfield_decade"]=d.groupby(["category","decade"]).female_percent.transform("mean")
    long=positive.merge(d,on="id",validate="many_to_one")
    out=long.groupby("SDG",as_index=False).agg(n_publications=("id","size"),
        observed=("female_percent","mean"),expected_subfield=("expected_subfield","mean"),
        expected_subfield_decade=("expected_subfield_decade","mean"))
    for name in ["observed","expected_subfield","expected_subfield_decade"]:
        out[name+"_pct"]=100*out[name]
    out["residual_subfield_pp"]=100*(out.observed-out.expected_subfield)
    out["residual_subfield_decade_pp"]=100*(out.observed-out.expected_subfield_decade)
    out["n_reference_gender_matched_with_category"]=len(d)
    # Retain the original observed full gender-matched sample separately.
    all_goals=positive.merge(z.loc[z.gender_matched,["id","female_percent"]],on="id",validate="many_to_one")
    observed_all=all_goals.groupby("SDG",as_index=False).agg(
        n_publications_all_gender_matched=("id","size"),observed_all=("female_percent","mean"))
    observed_all["observed_all_pct"]=100*observed_all.pop("observed_all")
    out=out.merge(observed_all,on="SDG",how="outer",validate="one_to_one")
    out["n_reference_gender_matched"]=int(z.gender_matched.sum())
    return out.drop(columns=["observed","expected_subfield","expected_subfield_decade"])


def write(frame,out,name):
    out.mkdir(parents=True,exist_ok=True)
    require("id" not in frame.columns,"Publication IDs are prohibited in aggregate outputs")
    frame.to_csv(out/name,index=False)


def run(root,article_path,gender_path,threshold_path=None):
    processing=runpy.run_path(str(Path(__file__).resolve().parents[1]/"processing/1.5_country.py"))
    base,pos,year,annual,known=article_data(root,article_path,processing)
    g=read_gender(gender_path,"no_threshold",processing)
    if threshold_path is None and not g.variant.eq("threshold_070").any():
        choices=[root/"data/article_gender_threshold.csv",root/"data/article_gender_threshold.csv.gz",root/"results/processing/gender_threshold.csv"]
        threshold_path=next((x for x in choices if x.is_file()),None)
    if threshold_path is not None:
        other=read_gender(threshold_path,"threshold_070",processing)
        require(other.variant.eq("threshold_070").all(),"Threshold file contains non-threshold variant")
        g=pd.concat([g,other],ignore_index=True)
        require(not g.duplicated(["id","variant"]).any(),"Duplicate variants across gender files")
    require(g.variant.eq("no_threshold").any(),"No baseline gender input")
    out=root/"results/tables/gender"
    tables=[[],[],[],[]]
    sets={}
    for variant in VARIANTS:
        if not g.variant.eq(variant).any():
            continue
        z=attach_variant(base,g,variant)
        sets[variant]=z
        print(f"{variant}: {z.gender_matched.sum():,} fully matched papers")
        for parts,f in zip(tables,group_tables(z,pos,annual,year,variant)):
            parts.append(f)
    for parts,name in zip(tables,["gender_year_trends.csv","gender_overall.csv","gender_sdg_year_trends.csv","gender_sdg_overall.csv"]):
        write(pd.concat(parts,ignore_index=True),out,name)
    z0=sets["no_threshold"]
    write(distribution_table(z0,pos),out,"Table_S4_sdg_distribution_gender_coverage.csv")
    if "threshold_070" in sets:
        z1=sets["threshold_070"]
        if (z1.gender_matched & ~z0.gender_matched).any():
            warnings.warn("Threshold sample is not a subset of baseline; check whether both use the same gender-inference source.")
        write(threshold_comparison(z0,sets["threshold_070"]),out,"Table_S5_gender_threshold_comparison.csv")
    else:
        print("Threshold comparison pending: supply threshold_070 variant, or use existing threshold processing output.")
    d=decomposition(z0,pos)
    if d is not None:
        write(d,out,"Table_S6_gender_subfield_decomposition.csv")
    else:
        print("Subfield decomposition pending: retain category in the baseline gender input or article pickle.")
    if not known:
        print("Binary SDG zero is not confirmed classification coverage; group labelled no_recorded_sdg rather than non_sdg.")
    print("Aggregate outputs:",out)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument("--articles-pkl",type=Path)
    parser.add_argument("--gender",type=Path,help="Combined long CSV, or baseline gender output")
    parser.add_argument("--threshold",type=Path,help="Optional separate threshold CSV")
    args=parser.parse_args(argv)
    root=args.root
    gender=args.gender
    if gender is None:
        choices=[root/"data/article_gender.csv",root/"data/article_gender.csv.gz",root/"results/processing/gender.csv"]
        gender=next((x for x in choices if x.is_file()),None)
        require(gender is not None,"Missing article_gender.csv or results/processing/gender.csv")
    run(root,args.articles_pkl or root/"data/article_SDG.pkl",gender,args.threshold)


if __name__=="__main__":
    main()

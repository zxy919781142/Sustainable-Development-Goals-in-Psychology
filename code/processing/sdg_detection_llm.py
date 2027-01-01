"""SDG classification using three open-weight LLMs and majority voting.

Run from any directory; see --help and the accompanying notebook.
Python 3.10+; no third-party Python packages required.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

PROMPT = Path(__file__).with_name("sdg_prompt_v4.txt").read_text(encoding="utf-8")
MODELS = {
    "gemma": "google/gemma-4-31B-it",
    "qwen": "qwen3.8-27b",
    "mistral": "mistralai/Mistral-Medium-3.5-128B",
}
SYSTEM = ("You are an SDG classification system. Return only valid JSON. "
          "Do not include reasoning, thinking tags, Markdown code fences, "
          "or additional commentary.")


def read_articles(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not {"id", "title", "abstract"}.issubset(reader.fieldnames or []):
            raise ValueError("Input must have id, title and abstract columns.")
        records = [{k: (row[k] or "") for k in ("id", "title", "abstract")}
                   for row in reader]
    ids = [r["id"] for r in records]
    if any(not x.strip() for x in ids) or len(set(ids)) != len(ids):
        raise ValueError("Article IDs must be nonempty and unique.")
    return records


def parse_labels(content):
    """Validate response schema; empty list is a valid negative result."""
    if not isinstance(content, str):
        raise ValueError("Response content is not text.")
    content = content.strip()
    if "</think>" in content:
        content = content.split("</think>", 1)[1].strip()
    if content.startswith("```"):
        content = re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", content,
                         flags=re.IGNORECASE)
    obj = json.loads(content)
    if not isinstance(obj, dict) or not isinstance(obj.get("sdg_labels"), list):
        raise ValueError("Expected an object with an sdg_labels array.")
    seen = set()
    for label in obj["sdg_labels"]:
        if not isinstance(label, dict):
            raise ValueError("Invalid label.")
        sdg, confidence = label.get("sdg"), label.get("confidence")
        if type(sdg) is not int or not 1 <= sdg <= 17 or sdg in seen:
            raise ValueError("SDG must be a unique integer from 1 to 17.")
        if type(confidence) is not int or not 1 <= confidence <= 100:
            raise ValueError("Confidence must be an integer from 1 to 100.")
        if not all(isinstance(label.get(k), str) and label[k].strip()
                   for k in ("evidence", "reason")):
            raise ValueError("Evidence and reason must be nonempty strings.")
        seen.add(sdg)
    return obj["sdg_labels"]


def classify(article, model, base_url, token="", retries=3, timeout=180,
             max_tokens=1500, qwen_options=False, model_family=None, request_fn=urlopen):
    """Call an OpenAI-compatible endpoint. Never convert failures to negatives."""
    if not article["title"].strip() or not article["abstract"].strip():
        return {"id": article["id"], "status": "missing_text", "sdg_labels": None}
    prompt = PROMPT.format(title=article["title"], abstract=article["abstract"])
    messages = [{"role": "user", "content": prompt}]
    if model_family != "gemma":
        messages.insert(0, {"role": "system", "content": SYSTEM})
    payload = {"model": model, "messages": messages, "temperature": 0,
               "max_tokens": max_tokens}
    if qwen_options:
        payload.update(chat_template_kwargs={"enable_thinking": False},
                       response_format={"type": "json_object"})
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(base_url.rstrip("/") + "/chat/completions",
                  data=json.dumps(payload).encode(), headers=headers)
    for attempt in range(retries):
        try:
            with request_fn(req, timeout=timeout) as response:
                choice = json.load(response)["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise ValueError("Incomplete model response.")
            labels = parse_labels(choice["message"]["content"])
            return {"id": article["id"], "status": "ok", "sdg_labels": labels}
        except Exception as exc:
            # Do not log request content, server addresses or authentication data.
            error = type(exc).__name__
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 8))
    return {"id": article["id"], "status": "failed", "sdg_labels": None,
            "error_type": error}


def fingerprint(records, model_id, qwen_options, max_tokens, batch_size):
    config = [records, model_id, PROMPT, SYSTEM, qwen_options, max_tokens, 0,
              batch_size, "schema-v1"]
    return hashlib.sha256(json.dumps(config, ensure_ascii=False).encode()).hexdigest()


def write_json(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def run_model(records, name, model_id, base_url, output_dir, token="",
              workers=20, batch_size=1000, retries=3, max_tokens=1500,
              qwen_options=False, classifier=classify):
    """Save atomic checkpoints per batch and retry failed papers on rerun."""
    directory = Path(output_dir) / name
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "manifest.json"
    expected = fingerprint(records, model_id, qwen_options, max_tokens, batch_size)
    if manifest.exists():
        if json.loads(manifest.read_text())["fingerprint"] != expected:
            raise ValueError(f"{name}: input or settings changed; use a new output directory.")
    else:
        write_json(manifest, {"fingerprint": expected, "model": model_id,
                              "temperature": 0, "max_tokens": max_tokens})
    results = {}
    for start in range(0, len(records), batch_size):
        batch = records[start:start + batch_size]
        checkpoint = directory / f"batch_{start:09d}.json"
        old = {}
        if checkpoint.exists():
            old = {r["id"]: r for r in json.loads(checkpoint.read_text(encoding="utf-8"))}
        pending = [r for r in batch if old.get(r["id"], {}).get("status")
                   not in {"ok", "missing_text"}]
        def work(article):
            # Only the Gemma run uses user-only messages, as in the original code.
            return classifier(article, model_id, base_url, token=token,
                              retries=retries, max_tokens=max_tokens,
                              qwen_options=qwen_options, model_family=name)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(work, pending):
                old[result["id"]] = result
        ordered = [old[r["id"]] for r in batch]
        write_json(checkpoint, ordered)
        results.update(old)
        print(f"{name}: {min(start + batch_size, len(records))}/{len(records)} processed")
    return results


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def export_model(path, records, results):
    rows = []
    for article in records:
        result = results[article["id"]]
        base = {"id": article["id"], "status": result["status"],
                "error_type": result.get("error_type", "")}
        labels = result["sdg_labels"]
        rows.extend([{**base, **label} for label in labels] if labels else [base])
    write_csv(path, rows, ["id", "status", "sdg", "confidence", "evidence",
                            "reason", "error_type"])


def ensemble_rows(records, model_results):
    """Two-of-three vote; no additional confidence cutoff.

    Incomplete classifications are explicitly unresolved, not SDG-negative.
    """
    for article in records:
        paper_id = article["id"]
        results = [model_results[name][paper_id] for name in MODELS]
        statuses = [r["status"] for r in results]
        if any(s != "ok" for s in statuses):
            status = "missing_text" if all(s == "missing_text" for s in statuses) else "incomplete"
            yield {"id": paper_id, "status": status}
            continue
        votes = {goal: sum(goal in {l["sdg"] for l in r["sdg_labels"]}
                           for r in results) for goal in range(1, 18)}
        selected = [goal for goal, count in votes.items() if count >= 2]
        if not selected:
            yield {"id": paper_id, "status": "ok"}
        for goal in selected:
            yield {"id": paper_id, "status": "ok", "SDG": goal, "votes": votes[goal]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", default=Path("results/sdg_llm"), type=Path)
    parser.add_argument("--workers", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--max-tokens", type=int, default=1500)
    parser.add_argument("--limit", type=int, help="Optional first N papers for a smoke test.")
    parser.add_argument("--qwen-basic", action="store_true",
                        help="Omit Qwen-specific request options if unsupported by your server.")
    args = parser.parse_args(argv)
    if min(args.workers, args.batch_size, args.retries, args.max_tokens) < 1:
        parser.error("Workers, batch size, retries and max tokens must be positive.")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive.")
    records = read_articles(args.input)
    if args.limit:
        records = records[:args.limit]
    if not records:
        parser.error("No input articles.")
    configs = {}
    for name, default_id in MODELS.items():
        prefix = name.upper()
        url = os.environ.get(prefix + "_BASE_URL", os.environ.get("LLM_BASE_URL"))
        if not url:
            parser.error(f"Set {prefix}_BASE_URL or LLM_BASE_URL to your server's /v1 endpoint.")
        configs[name] = (os.environ.get(prefix + "_MODEL", default_id), url,
                         os.environ.get(prefix + "_API_KEY", os.environ.get("LLM_API_KEY", "")))
    args.output.mkdir(parents=True, exist_ok=True)
    all_results = {}
    for name, (model, url, token) in configs.items():
        results = run_model(records, name, model, url, args.output, token,
                            workers=args.workers, batch_size=args.batch_size,
                            retries=args.retries, max_tokens=args.max_tokens,
                            qwen_options=name == "qwen" and not args.qwen_basic)
        export_model(args.output / f"{name}_labels.csv", records, results)
        all_results[name] = results
    write_csv(args.output / "ensemble_labels.csv", ensemble_rows(records, all_results),
              ["id", "status", "SDG", "votes"])
    counts = {name: sum(r["status"] == "failed" for r in results.values())
              for name, results in all_results.items()}
    print("Failed classifications:", counts)
    return int(any(counts.values()))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# tools/analyze_trends_robust.py
"""
Robust trend analyzer (study-focused)

Behavior changes vs. original:
- Uses pre-extracted `tech_terms` field from each input document when present.
- Falls back to a strict whitelist substring scan over title+text if `tech_terms` is absent.
- Filters to only study-related technology trends (strict whitelist).
- Keeps aggregation, merging, scoring, and output format compatible with previous pipeline.

Usage:
    python tools/analyze_trends_robust.py data/raw/merged-7day.ndjson --out outputs/final_trends.json --min-docs 2 --min-domain 2
"""
import json
import re
import argparse
from pathlib import Path
from collections import defaultdict

# ----------------- whitelist of study-related tech (strict) -----------------
STUDY_WHITELIST = {
    "tinyml": "tinyml",
    "tiny ml": "tinyml",
    "cloud platform": "cloud platforms",
    "cloud": "cloud platforms",
    "model distillation": "model distillation",
    "distillation": "model distillation",
    "multimodal": "multimodal models",
    "multimodal model": "multimodal models",
    "rag pipeline": "rag pipelines",
    "rag": "rag pipelines",
    "vector search": "vector search",
    "vector": "vector search",
    "open-source llm": "open-source llm",
    "open source llm": "open-source llm",
    "llm": "open-source llm",
    "quantum sdk": "quantum sdk",
    "quantum": "quantum sdk",
    "sdk": "quantum sdk",
    "battery": "battery technology",
    "battery technology": "battery technology",
    "production system": "production systems",
    "production systems": "production systems",
    "research report": "research report",
    "research reports": "research report",
}

# small helpers / legacy config (kept to preserve scoring/cleanup behavior)
_ALLOWED_ACRO = {"llm", "gpu", "api", "ml", "nlp", "ocr", "cv", "rl", "rnn", "cnn", "rag", "mlops", "tinyml"}
_SINGLE_WORD_JUNK = {"adoption", "appear", "appears", "first", "new", "companies", "production", "research", "startups", "opinion", "policy"}

# reuse some of your original noise filters (shortened)
_EXTRA_FORBID_TOKENS = {
    "adopt", "adopts", "adopted", "adopting", "adoption",
    "launch", "launched", "launches", "launching",
    "appear", "appears", "appeared", "appearing",
    "improve", "improves", "improved", "improving",
    "update", "updates", "updated", "updating",
    "product", "products", "tool", "tools", "tooling", "toolkit",
    "company", "companies", "their", "based", "whether", "among", "across"
}

NOISE_PHRASES = {
    "more company", "more companies", "more companies adopt", "companies adopt",
    "adoption update", "adoption update more", "update more company", "update",
    "across", "opinion", "policy", "company", "some"
}

CANONICAL = {
    "llms": "open-source llm",
    "cloud platform": "cloud platforms",
    "multimodal model": "multimodal models",
    "ai agent": "ai agents",
    "rag pipeline": "rag pipelines",
    "tinyml": "tinyml",
    "accelerating model distillation": "model distillation",
    "open-source llm": "open-source llm",
    "quantum sdk": "quantum sdk",
    "battery technology": "battery technology",
    "production systems": "production systems",
    "research report": "research report",
}

# ---------- normalization utilities ----------
def normalize_term(t: str) -> str:
    if not t:
        return ""
    s = t.strip().lower()
    s = re.sub(r'[_\n\r\t]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    # canonical map
    if s in CANONICAL:
        return CANONICAL[s]
    # plural -> singular small heuristic
    if s.endswith("ies"):
        s = s[:-3] + "y"
    elif s.endswith("s") and not s.endswith("ss"):
        s = s[:-1]
    return s

def map_to_whitelist(term_norm: str):
    for k in sorted(STUDY_WHITELIST.keys(), key=lambda x: -len(x)):
        if k in term_norm:
            return STUDY_WHITELIST[k]
    return None

# ---------- aggregation using pre-extracted tech_terms or whitelist fallback ----------
def aggregate(docs):
    stats = defaultdict(lambda: {"doc_count":0,"mentions":0,"new_mentions":0,"growth":0,"also":0,"neg":0,"contexts":[],"domains":set()})
    for d in docs:
        # get text and domain
        title = d.get("title","") or ""
        text = d.get("text","") or d.get("content","") or ""
        full_text = (title + " " + text).strip()
        if not full_text:
            continue
        domain = d.get("source_domain") or d.get("source","unknown") or "unknown"

        # try to use precomputed tech_terms first
        tech_terms = d.get("tech_terms")  # expected to be list or pipe-separated string
        extracted = set()

        if isinstance(tech_terms, str):
            # pipe-separated or comma-separated?
            if "|" in tech_terms:
                parts = [p.strip() for p in tech_terms.split("|") if p.strip()]
            elif "," in tech_terms:
                parts = [p.strip() for p in tech_terms.split(",") if p.strip()]
            else:
                parts = [tech_terms.strip()] if tech_terms.strip() else []
            for p in parts:
                mapped = map_to_whitelist(normalize_term(p))
                if mapped:
                    extracted.add(mapped)
        elif isinstance(tech_terms, list):
            for p in tech_terms:
                mapped = map_to_whitelist(normalize_term(p))
                if mapped:
                    extracted.add(mapped)

        # fallback: conservative substring scan in title+text
        if not extracted:
            norm_full = normalize_term(full_text)
            for key, canon in STUDY_WHITELIST.items():
                if key in norm_full:
                    extracted.add(canon)

        # skip if nothing matched whitelist
        if not extracted:
            continue

        # aggregate per-document (count each canonical term once per doc)
        for ph in extracted:
            key = normalize_term(ph)
            # ignore known noisy noise phrases
            if key in NOISE_PHRASES:
                continue
            info = stats[key]
            info["doc_count"] += 1
            info["domains"].add(domain)
            # mentions: conservative count of substring occurrences
            info["mentions"] += full_text.lower().count(ph)
            # contexts: capture small window
            if len(info["contexts"]) < 3:
                idx = full_text.lower().find(ph.lower())
                if idx != -1:
                    start = max(0, idx-80)
                    ctx = full_text[start: idx + len(ph) + 80].strip()
                    if ctx and ctx not in info["contexts"]:
                        info["contexts"].append(ctx)
            # For this simplified version we don't compute growth/new/neg flags from text
            # (you can add detect_signals if you want those metrics back)
    return stats

# ---------- simple substring merge for close variants ----------
def merge_substring_variants(stats: dict):
    # Merge short keys into longer keys when appropriate (conservative)
    keys = sorted(list(stats.keys()), key=lambda k: len(k.split()), reverse=True)
    to_merge = {}

    for longer in keys:
        for shorter in keys[::-1]:
            if shorter == longer:
                continue
            if len(shorter.split()) >= len(longer.split()):
                continue
            # if shorter token appears inside longer (word boundary)
            if re.search(r"\b" + re.escape(shorter) + r"\b", longer):
                L = stats[longer]
                S = stats[shorter]
                cond = (len(L["domains"]) >= 2 or L["doc_count"] >= S["doc_count"])
                if cond:
                    L["doc_count"] = max(L["doc_count"], S["doc_count"])
                    L["mentions"] += S["mentions"]
                    L["new_mentions"] += S.get("new_mentions",0)
                    L["growth"] += S.get("growth",0)
                    L["also"] += S.get("also",0)
                    L["neg"] += S.get("neg",0)
                    L["domains"].update(S["domains"])
                    for c in S.get("contexts",[]):
                        if c not in L["contexts"] and len(L["contexts"]) < 3:
                            L["contexts"].append(c)
                    to_merge[shorter] = longer

    for s in to_merge:
        stats.pop(s, None)

    # remove obvious residual single-word junk
    to_remove = set()
    for k in list(stats.keys()):
        low = k.lower()
        if len(k.split()) == 1 and len(k) < 3 and k not in _ALLOWED_ACRO:
            to_remove.add(k)
    for k in to_remove:
        stats.pop(k, None)

# ---------- scoring & labeling (kept from original, but simplified usage) ----------
def score_and_label(term, info, total_docs):
    dc = info["doc_count"]
    domain_count = len(info["domains"])
    base = min(1.0, dc / max(1,total_docs))
    growth_boost = min(0.6, info.get("growth",0) * 0.2)
    new_boost = 0.3 if info.get("new_mentions",0) > 0 else 0.0
    also_boost = 0.1 if info.get("also",0) > 0 else 0.0
    neg_penalty = -0.4 if info.get("neg",0) > 0 else 0.0
    domain_boost = min(0.4, 0.15 * domain_count)
    score = max(0.0, min(1.0, round(base + growth_boost + new_boost + also_boost + domain_boost + neg_penalty, 2)))
    if info.get("new_mentions",0) > 0 and info.get("growth",0) > 0:
        label = "new-trend"
    elif info.get("growth",0) > 0 and (dc >= max(1,total_docs*0.15) or domain_count >= 2):
        label = "existing-trend"
    elif dc >= 2:
        label = "existing-trend"
    else:
        label = "candidate"
    return label, score, domain_count

# ---------- main ----------
def main():
    p = argparse.ArgumentParser()
    p.add_argument("infile")
    p.add_argument("--out", default="outputs/final_trends.json")
    p.add_argument("--min-docs", type=int, default=1)
    p.add_argument("--min-domain", type=int, default=1)
    args = p.parse_args()

    infile = Path(args.infile)
    if not infile.exists():
        print("Input not found:", infile)
        return 2

    docs = []
    with infile.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                docs.append(json.loads(line))
            except:
                continue

    total_docs = len(docs)
    if total_docs == 0:
        print("No documents loaded.")
        return 0

    stats = aggregate(docs)
    merge_substring_variants(stats)

    candidates = []
    for term, info in stats.items():
        if info["doc_count"] < args.min_docs:
            continue
        low = term.lower()
        if term in NOISE_PHRASES:
            continue
        if " " not in term and term in _SINGLE_WORD_JUNK:
            continue
        if len(term.split()) == 1 and len(term) < 3 and term not in _ALLOWED_ACRO:
            continue

        label, score, domain_count = score_and_label(term, info, total_docs)
        if " " not in term and domain_count < max(2,args.min_domain) and term not in _ALLOWED_ACRO:
            label = "candidate"
            score = min(score, 0.6)
        if label == "new-trend" and domain_count < args.min_domain:
            label = "candidate"

        candidates.append({
            "term": term,
            "label": label,
            "doc_count": info["doc_count"],
            "domains": sorted(info["domains"]),
            "mentions": info["mentions"],
            "new_mentions": info.get("new_mentions", 0),
            "growth": info.get("growth", 0),
            "also": info.get("also", 0),
            "neg": info.get("neg", 0),
            "score": score,
            "contexts": info["contexts"]
        })

    # sort: new-trend first, then by score and doc_count
    candidates.sort(key=lambda x: (x["label"]=="new-trend", x["score"], x["doc_count"]), reverse=True)

    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps({"meta":{"docs":total_docs},"trends":candidates}, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Wrote {len(candidates)} trends to {outp}")

if __name__ == "__main__":
    main()
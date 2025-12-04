"""
analyze.py (KeyBERT — final)

Usage:
  python src/analyze.py --input data/raw_articles.json --output outputs/emerging_terms.json

Notes:
- Requires packages installed inside your venv:
    pip install keybert sentence-transformers
- First run may download models; be patient.
- This version prefers multi-word phrases (bigrams/trigrams) and includes
  whitelist-only and minimum-doc thresholds to reduce noise.
"""

import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from typing import List, Dict

# Defensive imports with friendly error messages
try:
    from keybert import KeyBERT
    from sentence_transformers import SentenceTransformer
except Exception as e:
    print("Missing required packages. Install them inside your venv with:\n"
          "  pip install keybert sentence-transformers\n", file=sys.stderr)
    raise

# -------------------- Config --------------------
DEFAULT_INPUT = os.path.join("data", "raw_articles.json")
DEFAULT_OUTPUT = os.path.join("outputs", "emerging_terms.json")
DEFAULT_STOP_PHRASES = "stop_phrases.txt"

# Keyword whitelist (soft/high-precision filter available)
DEFAULT_KEYWORDS = [
    "ai", "agent", "agents", "llm", "model", "models", "generative",
    "inference", "pipeline", "vector", "database", "chip", "semiconductor",
    "compute", "gpu", "ml", "quantum", "robot", "robotics",
    "automation", "security", "privacy", "cloud", "data", "synthetic"
]

# KeyBERT extraction params — tuned to prefer multi-word meaningful phrases
KEYBERT_MODEL_NAME = "all-MiniLM-L6-v2"  # balance of speed/quality
KEYPHRASE_NGRAM_RANGE = (2, 3)           # prefer bi-/tri-grams (no unigrams)
KEYPHRASES_PER_DOC = 8                   # fewer, higher-quality candidates per doc
USE_MMR = True
MMR_DIVERSITY = 0.6

NOVELTY_ALPHA = 1.0
TOP_K_NEW = 50
TOP_K_BOOMING = 50

RE_PUNCT = re.compile(r"[^a-z0-9\s]")
RE_MULTI_SPACE = re.compile(r"\s+")

# -------------------- IO --------------------
def load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(obj, path: str):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def load_stop_phrases(path: str) -> List[str]:
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        phrases = [line.strip().lower() for line in f if line.strip() and not line.strip().startswith("#")]
    def norm(p):
        p = p.lower()
        p = RE_PUNCT.sub(" ", p)
        p = RE_MULTI_SPACE.sub(" ", p).strip()
        return p
    return [norm(p) for p in phrases]

# -------------------- Text helpers --------------------
def normalize_phrase(phrase: str) -> str:
    p = phrase.lower().strip()
    p = RE_PUNCT.sub(" ", p)
    p = RE_MULTI_SPACE.sub(" ", p).strip()
    return p

def extract_text_from_article(a: Dict) -> str:
    for k in ("content", "body", "summary", "description", "text"):
        if k in a and a[k]:
            return a[k]
    pieces = []
    if a.get("title"):
        pieces.append(a["title"])
    for k, v in a.items():
        if k in ("title", "published", "source", "url"):
            continue
        if isinstance(v, str) and len(v) < 4000:
            pieces.append(v)
    return " ".join(pieces)

# -------------------- KeyBERT pipeline --------------------
def extract_candidates_keybert(docs: List[str], stop_phrases: List[str], model_name=KEYBERT_MODEL_NAME):
    # load embedding model and KeyBERT
    embed_model = SentenceTransformer(model_name)
    kw_model = KeyBERT(model=embed_model)

    per_doc_candidates = []
    for doc in docs:
        text = doc or ""
        # remove stop_phrases from the document text to avoid junk keys
        for sp in stop_phrases:
            if sp and sp in text:
                text = text.replace(sp, " ")
        # guard
        if not text.strip():
            per_doc_candidates.append([])
            continue
        # extract keyphrases
        try:
            kws = kw_model.extract_keywords(
                text,
                keyphrase_ngram_range=KEYPHRASE_NGRAM_RANGE,
                stop_words="english",
                use_mmr=USE_MMR,
                diversity=MMR_DIVERSITY,
                top_n=KEYPHRASES_PER_DOC
            )
        except Exception:
            kws = kw_model.extract_keywords(
                text,
                keyphrase_ngram_range=KEYPHRASE_NGRAM_RANGE,
                stop_words="english",
                top_n=KEYPHRASES_PER_DOC
            )
        normalized = []
        seen = set()
        for phrase, score in kws:
            p = normalize_phrase(phrase)
            if not p or p in seen:
                continue
            seen.add(p)
            normalized.append((p, float(score)))
        per_doc_candidates.append(normalized)
    return per_doc_candidates

# -------------------- aggregation --------------------
def aggregate_candidates(per_doc_candidates: List[List[tuple]]):
    doc_freq = defaultdict(int)
    score_sums = defaultdict(float)
    occurrences = defaultdict(int)

    for doc_cands in per_doc_candidates:
        seen_in_doc = set()
        for phrase, score in doc_cands:
            occurrences[phrase] += 1
            score_sums[phrase] += score
            if phrase not in seen_in_doc:
                doc_freq[phrase] += 1
                seen_in_doc.add(phrase)

    stats = {}
    for phrase in doc_freq:
        df = doc_freq[phrase]
        mean_score = score_sums[phrase] / occurrences[phrase] if occurrences[phrase] > 0 else 0.0
        stats[phrase] = {
            "term": phrase,
            "doc_freq": int(df),
            "mean_score": float(mean_score),
            "occurrences": int(occurrences[phrase])
        }
    return stats

# -------------------- ranking & filters --------------------
def rank_candidates(stats: Dict[str, Dict], keywords: List[str], whitelist_only: bool=False):
    results = []
    kws = set([k.lower() for k in keywords])
    for phrase, info in stats.items():
        term = phrase
        df = info["doc_freq"]
        mean_score = info["mean_score"]
        booming_score = mean_score * math.log(1 + df)
        novelty_score = mean_score / ((1 + df) ** NOVELTY_ALPHA)
        contains_kw = any(kw in term for kw in kws)

        # HARD FILTER: require multi-word phrase OR explicit tech keyword presence
        if len(term.split()) < 2 and not contains_kw:
            continue

        if whitelist_only and not contains_kw:
            continue

        results.append({
            "term": term,
            "doc_freq": df,
            "mean_score": mean_score,
            "occurrences": info["occurrences"],
            "booming_score": booming_score,
            "novelty_score": novelty_score,
            "contains_keyword": contains_kw
        })

    results_sorted = sorted(results, key=lambda r: r["booming_score"], reverse=True)
    return results_sorted

# -------------------- CLI & main --------------------
def main(argv=None):
    parser = argparse.ArgumentParser(description="KeyBERT-based analyze for emerging technologies")
    parser.add_argument("--input", "-i", default=DEFAULT_INPUT, help="Path to input JSON (list of articles)")
    parser.add_argument("--output", "-o", default=DEFAULT_OUTPUT, help="Path to output JSON")
    parser.add_argument("--stop-phrases", default=DEFAULT_STOP_PHRASES, help="Path to stop phrases file")
    parser.add_argument("--whitelist-only", action="store_true", help="Keep only terms containing keywords from whitelist")
    parser.add_argument("--keywords", default=None, help="Comma-separated keywords to prefer/include")
    parser.add_argument("--min-docs", type=int, default=1, help="Minimum doc_freq to consider for booming (default 1)")
    parser.add_argument("--top-k", type=int, default=50, help="How many top items to return in each list")
    args = parser.parse_args(argv)

    if not os.path.exists(args.input):
        print(f"ERROR: input file not found: {args.input}", file=sys.stderr)
        sys.exit(2)

    articles = load_json(args.input)
    if not isinstance(articles, list):
        print(f"ERROR: expected a list of articles in {args.input}", file=sys.stderr)
        sys.exit(2)

    stop_phrases = load_stop_phrases(args.stop_phrases)
    if args.keywords:
        keywords = [k.strip().lower() for k in args.keywords.split(",") if k.strip()]
    else:
        keywords = DEFAULT_KEYWORDS

    docs = []
    for a in articles:
        text = extract_text_from_article(a)
        text = re.sub(r"\s+", " ", (text or "")).strip()
        docs.append(text)

    # extract and aggregate
    per_doc_candidates = extract_candidates_keybert(docs, stop_phrases)
    stats = aggregate_candidates(per_doc_candidates)
    candidates = rank_candidates(stats, keywords, whitelist_only=args.whitelist_only)

    # compute final scores and lists
    for c in candidates:
        df = c["doc_freq"]
        mean_score = c["mean_score"]
        c["novelty_score"] = mean_score / ((1 + df) ** NOVELTY_ALPHA)
        c["booming_score"] = mean_score * math.log(1 + df)

    top_k = args.top_k
    new_tech = sorted(candidates, key=lambda x: x["novelty_score"], reverse=True)[:top_k]
    booming_tech = sorted(candidates, key=lambda x: x["booming_score"], reverse=True)[:top_k]

    out = {
        "meta": {
            "corpus_size": len(docs),
            "candidates_count": len(candidates)
        },
        "new_technologies": new_tech,
        "booming_technologies": booming_tech,
        "all_candidates": candidates
    }
    save_json(out, args.output)

    # Decide what to print: print booming if any meet min-docs threshold, otherwise print new.
    printable_boosted = [t for t in booming_tech if t.get("doc_freq", 0) >= max(1, args.min_docs)]
    if len(printable_boosted) > 0:
        for t in printable_boosted:
            print(t["term"])
    else:
        for t in new_tech:
            print(t["term"])

if __name__ == "__main__":
    main()
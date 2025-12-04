# analyze_fast.py
# Fast TF-IDF based keyword extractor (no heavy models).
# Writes outputs/emerging_terms.json expected by postprocess_final.py

import json, os, re, math
from collections import Counter
from sklearn.feature_extraction.text import TfidfVectorizer

INPUT = "data/raw_articles.json"
OUTPUT = "outputs/emerging_terms.json"

RE_PUNCT = re.compile(r"[^a-z0-9\s]")
RE_MULTI = re.compile(r"\s+")

def load_json(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(obj, p):
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def clean(text):
    if not text:
        return ""
    s = text.lower()
    s = RE_PUNCT.sub(" ", s)
    s = RE_MULTI.sub(" ", s).strip()
    return s

def extract_text(a):
    # mirror earlier logic: prefer content/body/summary
    for k in ("content","body","summary","description","text"):
        if k in a and a[k]:
            return a[k]
    pieces = []
    if a.get("title"):
        pieces.append(a["title"])
    for k,v in a.items():
        if k in ("title","published","source","url"):
            continue
        if isinstance(v, str) and len(v) < 4000:
            pieces.append(v)
    return " ".join(pieces)

def main():
    if not os.path.exists(INPUT):
        print(f"ERROR: input missing: {INPUT}")
        return 2
    articles = load_json(INPUT)
    docs = []
    for a in articles:
        t = extract_text(a)
        docs.append(clean(t))

    if not docs:
        print("No documents found.")
        return 1

    # TF-IDF vectorizer (1-3 grams)
    vect = TfidfVectorizer(ngram_range=(1,3), min_df=2, max_df=0.75, stop_words="english", token_pattern=r"(?u)\b\w\w+\b")
    X = vect.fit_transform(docs)
    features = vect.get_feature_names_out()

    # doc freq and mean tfidf
    doc_counts = (X > 0).sum(axis=0).A1
    tfidf_means = X.mean(axis=0).A1

    items = []
    for i, f in enumerate(features):
        df = int(doc_counts[i])
        tfm = float(tfidf_means[i])
        score = tfm * math.log(1 + df)
        # basic trivial filtering
        if len(f) <= 1: continue
        if not re.search(r"[a-z]", f): continue
        items.append({"term": f, "doc_freq": df, "tfidf_mean": tfm, "score": score})

    # sort and keep top N
    items.sort(key=lambda x: x["score"], reverse=True)
    top = items[:200]

    # create output structure: include both booming/new placeholders so postprocess_final can use same keys
    out = {
        "meta": {"corpus_size": len(docs), "candidates_count": len(items)},
        "all_candidates": top,
        "booming_technologies": top,    # simple: treat same list as booming/new
        "new_technologies": top
    }

    save_json(out, OUTPUT)
    print(f"Wrote {len(top)} terms to {OUTPUT}")

if __name__ == "__main__":
    main()
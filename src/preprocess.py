# preprocess.py
"""
Preprocessing script (integrated with spaCy tech-term extraction)

What this version does:
- Loads raw articles from data/raw_articles.json
- Cleans & lemmatizes article text (simple pipeline)
- Extracts study-related technology terms per article using spaCy noun-chunk/entity scanning
- Writes:
    - data/preprocessed_articles.csv  (rows with preprocessed text + tech_terms)
    - data/preprocessed_articles_with_terms.json (full records with tech_terms)
- Safe about missing spaCy model / NLTK stopwords: it tries to auto-download if needed.

Usage:
    python src/preprocess.py
"""
import json
from pathlib import Path
import pandas as pd
import re
import sys

# local utilities (assumed present in your repo)
from utils import clean_text, save_json

# --- NLP imports (with graceful handling) ---
try:
    import nltk
    from nltk.corpus import stopwords
except Exception:
    nltk = None
    stopwords = None

try:
    import spacy
except Exception:
    spacy = None

# --- ensure NLTK stopwords available ---
if nltk:
    try:
        stopwords.words("english")
    except Exception:
        try:
            nltk.download("stopwords", quiet=True)
        except Exception:
            pass

STOP = set()
if stopwords:
    try:
        STOP = set(stopwords.words("english"))
    except Exception:
        STOP = set()

# --- load spaCy model (required for extraction + light lemmatization) ---
if spacy is None:
    print("ERROR: spaCy is not installed. Install it with `pip install spacy` and download a model.")
    sys.exit(1)

try:
    # load once; enable only required pipeline components
    nlp = spacy.load("en_core_web_sm", disable=[])
except Exception:
    # try to give a helpful instruction if model is missing
    print("spaCy model 'en_core_web_sm' not available. Attempting to download...")
    try:
        import subprocess
        subprocess.check_call([sys.executable, "-m", "spacy", "download", "en_core_web_sm"])
        nlp = spacy.load("en_core_web_sm", disable=[])
    except Exception as e:
        print("Failed to download/load spaCy model 'en_core_web_sm'.")
        print("Run: python -m spacy download en_core_web_sm")
        raise e

# --- Study-related technology whitelist (strict) ---
WHITELIST = {
    "tinyml": "TinyML",
    "tiny ml": "TinyML",
    "cloud platform": "Cloud platforms",
    "cloud": "Cloud platforms",
    "model distillation": "Model distillation",
    "distillation": "Model distillation",
    "multimodal": "Multimodal models",
    "multimodal model": "Multimodal models",
    "rag pipeline": "RAG pipelines",
    "rag": "RAG pipelines",
    "vector search": "Vector search",
    "vector": "Vector search",
    "open-source llm": "Open-source LLMs",
    "open source llm": "Open-source LLMs",
    "open source llms": "Open-source LLMs",
    "llm": "Open-source LLMs",
    "quantum sdk": "Quantum SDK / SDKs",
    "quantum": "Quantum SDK / SDKs",
    "sdk": "Quantum SDK / SDKs",
    "battery": "Battery technology",
    "battery technology": "Battery technology",
    "production system": "Production systems",
    "production systems": "Production systems",
    "research report": "Research reports",
    "research reports": "Research reports",
}

# helper functions ----------------------------------------------------------

def normalize(s: str) -> str:
    """Lowercase, collapse whitespace, strip."""
    if not s:
        return ""
    s = s.lower()
    s = s.replace("_", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()

def map_to_whitelist(term_norm: str):
    """
    Return canonical label from WHITELIST if any key is a substring of term_norm.
    Longest keys are matched first to avoid partial collisions.
    """
    for k in sorted(WHITELIST.keys(), key=lambda x: -len(x)):
        if k in term_norm:
            return WHITELIST[k]
    return None

def extract_candidates_spacy(paragraph: str):
    """
    Use spaCy to extract noun chunks and named entities, then map to canonical
    study-related technology labels (WHITELIST). Returns sorted list of unique labels.
    """
    if not paragraph or not paragraph.strip():
        return []
    doc = nlp(paragraph)
    found = set()

    # noun chunks
    for nc in doc.noun_chunks:
        cand = normalize(nc.text)
        mapped = map_to_whitelist(cand)
        if mapped:
            found.add(mapped)

    # named entities and tokens (some tech terms may appear as entities)
    for ent in doc.ents:
        ent_norm = normalize(ent.text)
        mapped = map_to_whitelist(ent_norm)
        if mapped:
            found.add(mapped)

    # fallback: also scan sentences and whole paragraph for whitelist substrings
    full_norm = normalize(paragraph)
    for k, v in WHITELIST.items():
        if k in full_norm:
            found.add(v)

    return sorted(found)

def preprocess_text(text: str) -> str:
    """
    Basic cleaning + light lemmatization using spaCy.
    Returns a whitespace-joined string of filtered lemmas.
    """
    if not text:
        return ""
    # run repo-level clean_text first (remove html, weird chars, etc.)
    text = clean_text(text)
    text = text.lower()
    # remove isolated numbers
    text = re.sub(r"\b\d+\b", " ", text)
    # small normalization
    text = re.sub(r"\s+", " ", text).strip()

    doc = nlp(text)
    lemmas = []
    for tok in doc:
        if tok.is_punct or tok.is_space:
            continue
        lemma = tok.lemma_.strip().lower()
        if not lemma:
            continue
        if lemma in STOP:
            continue
        if len(lemma) <= 2:
            continue
        lemmas.append(lemma)
    return " ".join(lemmas)

# main pipeline --------------------------------------------------------------

def main():
    raw_path = Path("data/raw_articles.json")
    if not raw_path.exists():
        print("data/raw_articles.json not found. Run fetch_articles.py first.")
        return

    # read raw articles (expecting a list of dicts)
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    rows = []
    enriched = []

    for a in raw:
        text = a.get("text") or a.get("content") or ""
        title = a.get("title", "") or ""
        combined_text = " ".join([title, text]).strip()
        preprocessed = preprocess_text(combined_text)
        tech_terms = extract_candidates_spacy(combined_text)

        # row for CSV (flat view)
        rows.append({
            "source": a.get("source", ""),
            "url": a.get("url", ""),
            "title": title,
            "publish_date": a.get("publish_date", None),
            "text": text,
            "preprocessed": preprocessed,
            # store as pipe-separated string for CSV readability
            "tech_terms": "|".join(tech_terms) if tech_terms else ""
        })

        # enriched JSON record (keeps original plus extracted terms)
        enriched_record = dict(a)  # shallow copy
        enriched_record["preprocessed"] = preprocessed
        enriched_record["tech_terms"] = tech_terms
        enriched.append(enriched_record)

    # ensure output directory
    Path("data").mkdir(parents=True, exist_ok=True)

    # write CSV
    df = pd.DataFrame(rows)
    csv_path = Path("data/preprocessed_articles.csv")
    df.to_csv(csv_path, index=False, encoding="utf-8")
    print(f"Saved {len(df)} preprocessed articles to {csv_path}")

    # write enriched JSON
    json_path = Path("data/preprocessed_articles_with_terms.json")
    save_json(enriched, json_path)  # uses your utils.save_json if available
    print(f"Saved enriched JSON with tech terms to {json_path}")

if __name__ == "__main__":
    main()
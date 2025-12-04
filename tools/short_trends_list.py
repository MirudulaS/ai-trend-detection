#!/usr/bin/env python3
"""
tools/short_trends_study.py

Strict filter that reads outputs/final_trends.json and prints ONLY
study-related technology trends (one per line). Writes outputs/short_trends_study.txt.

Usage:
    python tools/short_trends_study.py outputs/final_trends.json
    python tools/short_trends_study.py outputs/final_trends.json --top 5
"""
import json
import sys
import os
from collections import defaultdict

# STRICT study-related technology whitelist: substring -> canonical label
STUDY_WHITELIST = {
    'tinyml': 'TinyML',
    'cloud': 'Cloud platforms',
    'platform': 'Cloud platforms',
    'agent': 'AI agents',
    'agents': 'AI agents',
    'ai agent': 'AI agents',
    'distill': 'Model distillation',
    'model distillation': 'Model distillation',
    'multimodal': 'Multimodal models',
    'rag': 'RAG pipelines',
    'rag pipeline': 'RAG pipelines',
    'vector': 'Vector search',
    'vector search': 'Vector search',
    'open-source llm': 'Open-source LLMs',
    'open source llm': 'Open-source LLMs',
    'llm': 'Open-source LLMs',
    'quantum sdk': 'Quantum SDK / SDKs',
    'quantum': 'Quantum SDK / SDKs',
    'sdk': 'Quantum SDK / SDKs',
    'battery': 'Battery technology',
    'production system': 'Production systems',
    'production systems': 'Production systems',
    'research report': 'Research reports',
    # note: excluding 'startup', 'economy', 'cost', 'policy' etc. — not study-technology
}

def load_trends(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict) and 'trends' in data:
        return data['trends']
    if isinstance(data, list):
        return data
    for v in (data.values() if isinstance(data, dict) else []):
        if isinstance(v, list):
            return v
    raise ValueError("Could not find a 'trends' list in the provided JSON")

def normalize(s):
    if not s:
        return ''
    s = s.lower().replace('_', ' ')
    s = ' '.join(s.split())
    return s

def map_to_study_canonical(term_norm):
    # match the longest keys first
    for key in sorted(STUDY_WHITELIST.keys(), key=lambda k: -len(k)):
        if key in term_norm:
            return STUDY_WHITELIST[key]
    return None

def main():
    if len(sys.argv) < 2:
        print("Usage: python tools/short_trends_study.py <path-to-final_trends.json> [--top N]")
        sys.exit(1)

    path = sys.argv[1]
    top_n = None
    if '--top' in sys.argv:
        try:
            idx = sys.argv.index('--top')
            top_n = int(sys.argv[idx + 1])
        except Exception:
            print("Invalid --top usage. Example: --top 5")
            sys.exit(1)

    if not os.path.exists(path):
        print(f"File not found: {path}")
        sys.exit(1)

    trends = load_trends(path)
    agg = defaultdict(int)

    for t in trends:
        term_raw = (t.get('term') or '').strip()
        term_norm = normalize(term_raw)
        canonical = map_to_study_canonical(term_norm)

        # if term didn't match, try scanning contexts for study keywords
        if not canonical:
            contexts = t.get('contexts') or []
            for c in contexts:
                c_norm = normalize(c)
                canonical = map_to_study_canonical(c_norm)
                if canonical:
                    break

        if not canonical:
            # skip everything not in the study whitelist
            continue

        doc_count = int(t.get('doc_count', 0) or 0)
        agg[canonical] += doc_count

    if not agg:
        print("No study-related technology trends found in the JSON.")
        sys.exit(0)

    sorted_items = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)
    if top_n is not None:
        sorted_items = sorted_items[:top_n]

    out_lines = [label for label, _ in sorted_items]

    # Print one-per-line (user requested)
    for line in out_lines:
        print(line)

    # Also write outputs/short_trends_study.txt beside the provided JSON file
    out_dir = os.path.dirname(path) or '.'
    out_file = os.path.join(out_dir, 'short_trends_study.txt')
    try:
        with open(out_file, 'w', encoding='utf-8') as f:
            for line in out_lines:
                f.write(line + '\n')
    except Exception as e:
        print(f"Warning: failed to write {out_file}: {e}")

if __name__ == '__main__':
    main()
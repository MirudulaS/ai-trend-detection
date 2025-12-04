# postprocess_final.py - FINAL (overwrite)
# Robust filtering + canonicalization for daily pipeline
# Writes outputs/cleaned_trends_latest.txt and outputs/final_trends.json

import json, re, os

IN_PATH = "outputs/emerging_terms.json"
OUT_TXT = "outputs/cleaned_trends_latest.txt"
OUT_JSON = "outputs/final_trends.json"

# Canonical mapping: substring -> canonical label
CANONICAL_MAP = {
    "agent": "Autonomous / Agentic AI",
    "agents": "Autonomous / Agentic AI",
    "open model": "Open-source & Usable Models",
    "open models": "Open-source & Usable Models",
    "open source": "Open-source & Usable Models",
    "openai": "Open-source & Usable Models",
    "usable openai": "Open-source & Usable Models",
    "safety": "AI Safety, Governance & Regulation",
    "regulation": "AI Safety, Governance & Regulation",
    "legal ai": "AI Safety, Governance & Regulation",
    "oversight": "AI Safety, Governance & Regulation",
    "enterprise": "Enterprise AI Adoption",
    "sell enterprise": "Enterprise AI Adoption",
    "prompt": "Prompt Engineering & Optimization",
    "fintech": "Generative AI in Finance / Fintech",
    "financial": "Generative AI in Finance / Fintech",
    "invest": "AI-driven Investment / Finance",
    "funding": "AI Funding & Investment",
    "cyber": "AI for Cybersecurity",
    "security": "AI for Cybersecurity",
    "opsec": "AI for Cybersecurity",
    "robot": "Autonomous Robotics & Navigation",
    "robotics": "Autonomous Robotics & Navigation",
    "drones": "Autonomous Robotics & Navigation",
    "navigate": "Autonomous Robotics & Navigation",
    "navigation": "Autonomous Robotics & Navigation",
    "automation": "Adaptive Automation",
    "adaptive": "Adaptive Automation",
    "chatgpt": "Conversational & Chat Models",
    "chatbot": "Conversational & Chat Models",
    "conversation": "Conversational & Chat Models",
    "embedding": "Embeddings & Retrieval",
    "embeddings": "Embeddings & Retrieval",
    "retrieval": "Embeddings & Retrieval",
    "vector": "Vector DBs & Retrieval",
    "edge": "Edge / On-device AI",
    "device": "Edge / On-device AI",
    "character": "Synthetic media & AI-generated characters",
    "synthetic": "Synthetic media & AI-generated characters",
    "lab": "AI Research Labs & Nonprofits",
    "ai2": "AI Research Labs & Nonprofits",
    "infrastructure": "AI Infrastructure & Compute",
    "chip": "Semiconductors & AI Chips",
    "quantum": "Quantum & Advanced Compute",
    "privacy": "Privacy & Data Governance",
    "surveillance": "AI-enabled Surveillance / Smart Security",
    "camera": "AI-enabled Surveillance / Smart Security",
    "fintechs": "Generative AI in Finance / Fintech"
}

# BAN words/tokens (lowercase)
BAN_WORDS = {
    "epstein","jmail","situsamc","lieber","macbook","gmail","watts","trump",
    "s10","inbox","black friday","cyber monday","hbo","amazon","uber",
    "secrets","festival","gained","sitting","pain","cancelled","genai","ity","opposite",
    "bruey","viola","stella","burry","daver","said","waitlist","disrupt","raised",
    "announced","introduced","profit","runs","run"
}

# substrings that indicate junk headlines/products
JUNK_CONTAINS = {
    "festival","scandal","conspiracy","followers","account","paying","deals","sale",
    "shopping","podcast","podcasts","movies","movie","gopro","pixel","kobo","watch","swatch"
}

# single tokens to always drop when they appear alone
STOP_SINGLE = {"ai","said","models","model","open","waitlist","disrupt","raised","run","runs","profit","open-source","open_source"}

# allow list for single token trends (exact lowercase)
ALLOW_SINGLE = {"openai","nvidia", "google"}  # expand if you want single-word accepted

RE_NONALNUM = re.compile(r"[^a-z0-9\s\-]")
RE_MULTI = re.compile(r"\s+")

def clean(s):
    s = (s or "").lower()
    s = RE_NONALNUM.sub(" ", s)
    s = RE_MULTI.sub(" ", s).strip()
    return s

def phrase_is_junk(phrase):
    if not phrase:
        return True
    toks = set(phrase.split())
    # ban tokens
    if toks & BAN_WORDS:
        return True
    # contains explicit junk substrings
    for j in JUNK_CONTAINS:
        if j in phrase:
            return True
    # drop plain year tokens or phrases that are mostly year markers
    if re.fullmatch(r"\d{4}", phrase) or re.search(r"\b20\d{2}\b", phrase):
        return True
    # drop single tokens that are in STOP_SINGLE
    if len(toks) == 1 and phrase in STOP_SINGLE:
        return True
    # allow only very specific single tokens
    if len(toks) == 1 and phrase not in ALLOW_SINGLE:
        return True
    return False

def canonicalize(phrase):
    for key, label in CANONICAL_MAP.items():
        if key in phrase:
            return label
    return None

def normalize_label(label):
    if not label: return label
    label = re.sub(r"\bAi\b", "AI", label, flags=re.IGNORECASE)
    label = re.sub(r"\bLlms?\b", "LLM", label, flags=re.IGNORECASE)
    label = label.replace(" ai ", " AI ")
    return label

def main():
    if not os.path.exists(IN_PATH):
        print(f"ERROR: input file not found: {IN_PATH}")
        return 2
    data = json.load(open(IN_PATH, "r", encoding="utf-8"))
    # prefer booming list if present, otherwise new or all_candidates
    candidates = data.get("booming_technologies") or data.get("new_technologies") or data.get("all_candidates", [])
    phrases = []
    for c in candidates:
        term = c.get("term") if isinstance(c, dict) else str(c)
        cleaned = clean(term)
        if phrase_is_junk(cleaned):
            continue
        score = float(c.get("booming_score", c.get("novelty_score", c.get("score", 0)) or 0.0))
        df = int(c.get("doc_freq", 0) or 0)
        phrases.append((cleaned, score, df))

    mapped = {}
    unmapped = []
    for phrase, score, df in phrases:
        lab = canonicalize(phrase)
        if lab:
            prev = mapped.get(lab)
            if prev is None or score > prev["score"]:
                mapped[lab] = {"label": normalize_label(lab), "score": score, "doc_freq": df}
        else:
            unmapped.append((phrase, score, df))

    # keep unmapped phrases that are multiword and contain technical signals
    signals = ["ai","model","agent","open","cloud","fintech","robot","automation","prompt","embed","vector","edge","security","cyber","lab","research","surveillance","fund"]
    for phrase, score, df in unmapped:
        if len(phrase.split()) > 1 and any(s in phrase for s in signals):
            label = phrase.title()
            label = label.replace("Ai", "AI")
            if label not in mapped:
                mapped[label] = {"label": label, "score": score, "doc_freq": df}

    final = sorted(mapped.values(), key=lambda x: x["score"], reverse=True)

    # fallback: if nothing remains, use top N raw phrases (best-effort)
    if not final and phrases:
        top = sorted(phrases, key=lambda x: x[1], reverse=True)[:20]
        final = [{"label": p[0].title(), "score": p[1], "doc_freq": p[2]} for p in top]

    os.makedirs("outputs", exist_ok=True)
    with open(OUT_TXT, "w", encoding="utf-8") as ftxt:
        for item in final:
            ftxt.write(item["label"] + "\n")
    with open(OUT_JSON, "w", encoding="utf-8") as fj:
        json.dump({"trends": final}, fj, ensure_ascii=False, indent=2)

    if final:
        print("Final trends:")
        for item in final:
            print(item["label"])
    else:
        print("No trends detected (all filtered).")

if __name__ == "__main__":
    main()

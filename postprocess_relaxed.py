import json, re
from collections import OrderedDict

j = json.load(open("outputs/emerging_terms.json","r",encoding="utf-8"))
booming = j.get("booming_technologies", [])
newt = j.get("new_technologies", [])

# SIGNALS: tech words we care about
SIGNALS = {"ai","llm","model","models","agent","agents","generative","inference","vector","database","chip","quantum","robot","robotics","security","cloud","privacy","ml","automation","system","systems","retrieval","multimodal","benchmark","fintech","fintechs","openai"}

# smaller explicit ban list (only clear noise)
BAN_TOKENS = {"jmail","situsamc","epstein","inbox"}
BAN_WORDS = {"rainy","gmail","macbook","watts","s10"}

def clean_term(t):
    s = t.lower().strip()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def is_noise(term, toks):
    # ban tokens we know are junk
    if any(b in toks for b in BAN_TOKENS): return True
    # ban common product words if they dominate and no signal
    if toks & BAN_WORDS and not (toks & SIGNALS): return True
    # otherwise keep
    return False

# Use both pools (prefer booming first, but include new)
pool = booming + newt
# Normalize, filter, dedupe (keep highest booming_score if present else novelty)
seen = {}
for entry in pool:
    term = entry.get("term","") if isinstance(entry, dict) else str(entry)
    cleaned = clean_term(term)
    if not cleaned: continue
    toks = set(cleaned.split())
    # require either multiword or a SIGNAL token
    if len(toks) == 1 and not (toks & SIGNALS):
        continue
    if is_noise(cleaned, toks):
        continue
    # score: prefer booming_score if present else novelty
    score = entry.get("booming_score", entry.get("novelty_score", 0))
    prev = seen.get(cleaned)
    if prev is None or score > prev["score"]:
        seen[cleaned] = {"term": cleaned, "score": score, "df": entry.get("doc_freq",0)}

final = sorted(seen.values(), key=lambda x: x["score"], reverse=True)
for item in final[:40]:
    print(item["term"])

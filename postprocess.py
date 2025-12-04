import json, re
from collections import OrderedDict

j = json.load(open("outputs/emerging_terms.json","r",encoding="utf-8"))
booming = j.get("booming_technologies", [])
newt = j.get("new_technologies", [])

SIGNALS = {"ai","llm","model","models","agent","agents","generative","inference","vector","database","chip","quantum","robot","robotics","security","cloud","privacy","ml","automation","system","systems","retrieval","multimodal","benchmark","fintech","fintechs"}
BAN_TOKENS = {"lieber","epstein","situsamc","jmail","macbook","gmail","rainy","watts","inbox","trump","cameras","camera","s10","amazon","uber"}
BAN_WORDS = {"just","new","latest","report","reports","announced","introduced"}

def clean_term(t):
    s = t.lower().strip()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def is_noise(term, toks, df):
    if re.search(r"\b20\d{2}\b", term): return True
    if re.search(r"\d", term): return True
    if any(b in toks for b in BAN_TOKENS): return True
    if len(toks) == 1 and not (toks & SIGNALS): return True
    if toks <= BAN_WORDS: return True
    return False

printable_boosted = [t for t in booming if t.get("doc_freq",0) >= 2]
if printable_boosted:
    pool = printable_boosted
    score_key = "booming_score"
else:
    pool = newt
    score_key = "novelty_score"

seen = {}
for entry in pool:
    term = entry.get("term","") if isinstance(entry, dict) else str(entry)
    cleaned = clean_term(term)
    toks = set(cleaned.split())
    df = entry.get("doc_freq", 0)
    if is_noise(cleaned, toks, df): continue
    if any(len(w) <= 2 for w in toks) and (toks & SIGNALS)==set(): continue
    cur_score = entry.get(score_key, entry.get("booming_score", entry.get("novelty_score",0)))
    prev = seen.get(cleaned)
    if prev is None or cur_score > prev.get("score", 0):
        seen[cleaned] = {"term": cleaned, "score": cur_score, "df": df}

final = sorted(seen.values(), key=lambda x: x["score"], reverse=True)
for item in final[:30]:
    print(item["term"])

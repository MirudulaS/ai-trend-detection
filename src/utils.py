# utils.py
import json
from pathlib import Path
import re

def load_config(path='src/config.json'):
    return json.loads(Path(path).read_text())

def clean_text(text):
    if not text:
        return ""
    text = re.sub(r'\S+@\S+\.\S+', ' ', text)
    text = re.sub(r'http\S+|www\.\S+', ' ', text)
    text = re.sub(r'[\r\n]+', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'[^\x00-\x7F]+',' ', text)
    return text.strip()

def save_json(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    # ensure we write UTF-8 so Windows doesn't choke on unicode characters
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf-8')

"""Guarda cada caso medido, para uma corrida interrompida (ou travada pelo limite diário do
Groq) poder continuar de onde ficou, sem repetir nem gastar tokens duas vezes.

Um resultado só é reaproveitado se o modelo, o prompt, os dados do eval e (em policy e safety)
o regulamento forem os mesmos (ver run.cache_signature). Outras mudanças de código, como nas
ferramentas ou na pesquisa, não mudam a chave: depois delas, corre-se com --fresh.
"""

import hashlib
import json
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parent / ".cache"


class ResultCache:
    def __init__(self, suite: str, split: str, signature: dict, enabled: bool = True) -> None:
        digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:12]
        self.path = CACHE_DIR / f"{suite}_{split}_{digest}.jsonl"
        self.enabled = enabled
        self.records: dict[str, dict] = {}
        self.reused = 0
        if enabled and self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                self.records[record["id"]] = record

    def get(self, case_id: str) -> dict | None:
        record = self.records.get(case_id)
        if record is not None:
            self.reused += 1
        return record

    def put(self, record: dict) -> None:
        """Só guarda casos medidos de verdade (os que falharam pelo limite repetem-se)."""
        if not self.enabled or "error" in record:
            return
        CACHE_DIR.mkdir(exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

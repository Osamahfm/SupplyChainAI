"""Reproducible knowledge-assistant checks; no external calls by default."""
import os
import re
from time import perf_counter
from .knowledge import answer_question

# Expected source and required concepts from the repository's procedure corpus.
CASES = (
    ("Supplier failure: what should I do?", "PROC-07", ("unavailable", "proposals", "reliability")),
    ("How do I handle material shortage and inventory?", "INV-02", ("reserved", "shortfall", "production")),
    ("How should I handle a shipment delay?", "LOG-04", ("eta", "routes", "notify")),
    ("What should I do about a quality defect?", "QA-03", ("hold", "defect", "reinspection")),
    ("What is the capital of France?", None, ("no matching procedure",)),
)


def model_info():
    return {"provider": "Groq", "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            "configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
            "prediction_model": "Ridge regression", "alpha": 0.25,
            "decision_engine": "Capacity-constrained weighted route ranking",
            "retrieval": "Keyword-ranked procedure and recorded order evidence"}


def evaluate_knowledge(*, use_provider=False):
    rows = []
    for question, expected, keywords in CASES:
        start = perf_counter()
        result = answer_question(question, use_provider=use_provider)
        elapsed = (perf_counter() - start) * 1000
        answer = result["answer"].lower()
        refs = set(re.findall(r"\[([^\]]+)\]", result["answer"]))
        supplied = {item["id"] for item in result["citations"]}
        citation_pass = expected in refs and refs <= supplied if expected else not refs and not supplied
        matched = sum(keyword in answer for keyword in keywords)
        rows.append(dict(question=question, expected=expected, mode=result["mode"], answer=result["answer"],
                         refs=sorted(refs), citation_pass=citation_pass, concept_hits=matched,
                         concept_total=len(keywords), passed=citation_pass and matched == len(keywords),
                         latency_ms=round(elapsed, 2)))
    n = len(rows)
    return dict(rows=rows, cases=n, passed=sum(row["passed"] for row in rows),
                citation_passes=sum(row["citation_pass"] for row in rows),
                concept_coverage=sum(row["concept_hits"] for row in rows)/sum(row["concept_total"] for row in rows),
                average_latency_ms=round(sum(row["latency_ms"] for row in rows)/n, 2),
                provider_answers=sum(row["mode"] == "groq-llm-rag" for row in rows),
                fallbacks=sum(row["mode"] == "local-retrieval-fallback" for row in rows),
                requested_provider=use_provider)

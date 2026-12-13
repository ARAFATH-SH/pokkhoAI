"""Deterministic stand-in analysis for TESTS ONLY (never imported by app/): derives elements from a
provision's own clauses and matches facts by word overlap, so it never invents law."""

import re

from app.case_analysis.analyzer import FactInput, ProvisionInput, sentence_numbers
from app.case_analysis.schemas import AnalysisDraft, ElementDraft, FindingDraft, QuoteRef
from app.rag.text import BANGLA_STOPWORDS, nfc

_WORD = re.compile(r"[\wঀ-৿]+", re.UNICODE)
_EN_STOP = {"the", "and", "for", "with", "that", "this", "from", "shall", "which", "such", "any", "his", "her",
            "their", "been", "have", "has", "was", "were", "are", "not", "all", "under", "into", "upon", "other",
            "person", "whoever", "section", "sample_data_not_real_law", "sample"}


def _content_words(value: str) -> set[str]:
    words = {w.lower() for w in _WORD.findall(nfc(value))}
    return {w for w in words if len(w) >= 4 and w not in _EN_STOP and w not in BANGLA_STOPWORDS}


def _clauses(provision_text: str) -> list[str]:
    body = provision_text.split("\n", 1)[1] if "\n" in provision_text else provision_text
    parts = [p.strip(" ,;:-—") for p in re.split(r"[;।\n]|(?<=[a-z])\.\s", body)]
    return [p for p in parts if len(p.split()) >= 4 and len(p) <= 600][:4]


def mock_analysis(facts: list[FactInput], provisions: list[ProvisionInput]) -> AnalysisDraft:
    findings = []
    for provision in provisions[:3]:
        clauses = _clauses(provision.text)
        if not clauses:
            continue
        elements = []
        for clause in clauses:
            words = _content_words(clause)
            best = max(facts, key=lambda f: len(words & _content_words(f.statement)), default=None)
            overlap = len(words & _content_words(best.statement)) if best else 0
            if best and overlap >= 2:
                status = "disputed" if best.fact_status == "disputed" else "met"
                elements.append(ElementDraft(element=clause[:500], element_quote=clause, matched_fact_id=best.id,
                                             status=status,
                                             element_quote_sentences=sentence_numbers(provision.text, clause)))
            else:
                elements.append(ElementDraft(element=clause[:500], element_quote=clause, matched_fact_id=None,
                                             status="missing",
                                             element_quote_sentences=sentence_numbers(provision.text, clause)))
        met = sum(e.status == "met" for e in elements)
        share = met / len(elements)
        strength = "strong" if share == 1 else "moderate" if share >= 0.5 else "weak" if met else "insufficient"
        label = f"{provision.act_title}, section {provision.section}" if provision.section else provision.act_title
        findings.append(FindingDraft(
            offence_or_claim=label[:300], chunk_id=provision.chunk_id, quote=clauses[0], elements=elements,
            quote_ref=QuoteRef(chunk_id=provision.chunk_id,
                               sentences=sentence_numbers(provision.text, clauses[0]) or [1]),
            strength=strength,
            reasons=[f"{met} of {len(elements)} provision clauses matched a confirmed fact (mock: word overlap, "
                     "not legal reasoning)."],
        ))
    missing = sorted({e.element for f in findings for e in f.elements if e.status == "missing"})[:10]
    return AnalysisDraft(findings=findings, missing_information=[f"No confirmed fact for: {m[:200]}" for m in missing])

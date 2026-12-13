"""Deterministic stand-in fact extractor for TESTS ONLY (never imported by app/)."""

import json
import re

from app.facts.extractor import PageInput
from app.facts.sentences import sentence_spans

_YEAR = re.compile(r"(?<![\d০-৯])(?:1[89]|20)\d{2}(?![\d০-৯])|(?<![০-৯\d])(?:১[৮৯]|২০)[০-৯]{2}(?![০-৯\d])")


class MockFactExtractor:
    """Development/test stand-in: copies sentences that contain a year verbatim as date facts.

    Labelled origin 'ai_mock'. It reads no instructions and invents nothing.
    """

    origin = "ai_mock"
    provider = "mock"
    model = None

    def extract_batch(self, pages: list[PageInput]) -> str:
        facts = []
        for page in pages:
            for start, end in sentence_spans(page.text):
                quote = page.text[start:end]  # verbatim page text, line breaks included
                sentence = " ".join(quote.split())
                if 10 <= len(sentence) <= 500 and _YEAR.search(sentence):
                    facts.append({
                        "category": "date",
                        "statement": sentence,
                        "statement_type": "document_says",
                        "attributes": {"date_certainty": "unknown"},
                        "sources": [{"document_id": str(page.document_id), "page_no": page.page_no,
                                     "quote": quote[:2000]}],
                    })
                if len(facts) >= 50:
                    break
        return json.dumps({"facts": facts}, ensure_ascii=False)

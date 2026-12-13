"""Deterministic stand-in strategy builder for TESTS ONLY (never imported by app/)."""

from app.strategy_tree.schemas import (
    FlatLegalBasis,
    FlatNode,
    LegalBasisDraft,
    Ply1Draft,
    Ply2Draft,
    Ply3Draft,
    StrategyDraft,
    StrategyFlatDraft,
)
from app.strategy_tree.service import RISK_FROM_STRENGTH, usable_findings


def mock_strategy(findings: list[dict]) -> StrategyDraft:
    """Deterministic tree from findings with a verified citation: it restates the analysis, adds no law."""
    moves = []
    for finding in usable_findings(findings)[:4]:
        citation = finding["section_citation"]
        basis = [LegalBasisDraft(chunk_id=citation["chunk_id"], quote=citation["quote"])]
        open_elements = [e for e in finding["elements"] if e["status"] != "met"][:3]
        met = sum(e["status"] == "met" for e in finding["elements"])
        responses = []
        for element in open_elements:
            element_basis = [LegalBasisDraft(chunk_id=citation["chunk_id"],
                                             quote=element["element_quote"] or citation["quote"])]
            responses.append(Ply2Draft(
                actor="opponent",
                move=f"Argue this element is not proved: {element['element'][:250]}",
                legal_basis=element_basis, requirements=[], risk="high" if element["status"] == "missing" else "medium",
                cost="unknown", time="unknown", strength="moderate" if element["status"] == "missing" else "weak",
                reasons=[f"The analysis marks this element {element['status']} (mock)."],
                children=[Ply3Draft(
                    actor="us", move=f"Produce evidence or a confirmed fact for: {element['element'][:250]}",
                    legal_basis=element_basis, requirements=["Lawyer to identify admissible evidence"],
                    risk="medium", cost="unknown", time="unknown", strength="insufficient",
                    reasons=["No confirmed fact covers this element yet (mock)."])],
            ))
        if not responses:
            responses.append(Ply2Draft(
                actor="opponent", move="Dispute the confirmed facts relied on", legal_basis=basis, requirements=[],
                risk="medium", cost="unknown", time="unknown", strength="insufficient",
                reasons=["All elements are matched; the opponent may contest the facts themselves (mock)."],
                children=[Ply3Draft(actor="us", move="Prove each matched fact with its source document",
                                    legal_basis=basis, requirements=["Keep source pages ready"], risk="low",
                                    cost="unknown", time="unknown", strength=finding["strength"],
                                    reasons=["Facts are lawyer-confirmed with sources (mock)."])],
            ))
        moves.append(Ply1Draft(
            actor="us", move=f"Proceed on: {finding['offence_or_claim'][:300]}", legal_basis=basis,
            requirements=[f"Evidence for: {e['element'][:200]}" for e in open_elements],
            risk=RISK_FROM_STRENGTH[finding["strength"]], cost="unknown", time="unknown",
            strength=finding["strength"],
            reasons=[f"{met} of {len(finding['elements'])} elements matched to confirmed facts in the analysis (mock)."],
            children=responses,
        ))
    return StrategyDraft(moves=moves, missing_information=[])


def flatten(draft: StrategyDraft) -> StrategyFlatDraft:
    """The nested tree as the flat node list the model returns (used for the mock)."""
    nodes: list[FlatNode] = []

    def add(node, node_id: str, parent: str | None) -> None:
        nodes.append(FlatNode(
            id=node_id, parent_id=parent, actor=node.actor, move=node.move,
            legal_basis=[FlatLegalBasis(chunk_id=str(b.chunk_id), quote=b.quote) for b in node.legal_basis],
            requirements=node.requirements, risk=node.risk, cost=node.cost, time=node.time,
            strength=node.strength, reasons=node.reasons))
        for index, child in enumerate(getattr(node, "children", []), start=1):
            add(child, f"{node_id}{'r' if parent is None else 'c'}{index}", node_id)

    for index, move in enumerate(draft.moves, start=1):
        add(move, f"m{index}", None)
    return StrategyFlatDraft(nodes=nodes, missing_information=draft.missing_information)

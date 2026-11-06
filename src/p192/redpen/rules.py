"""The rules the red pen cites. Every flag points at one or more of these.

`quote` holds exact wording only when it was checked against the source; everything in
`summary` is our paraphrase and says so. Fill in the TODO(verify) items from the official
documents before showing these cards to customers.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RuleRef:
    id: str
    citation: str
    title: str
    url: str
    summary: str  # our paraphrase, never presented as the rule's wording
    quote: str | None = None  # exact wording, only when checked against the source
    checked: str = ""  # what was verified, when, and against which copy


RULES: dict[str, RuleRef] = {
    rule.id: rule
    for rule in (
        RuleRef(
            id="21CFR211.192",
            citation="21 CFR 211.192",
            title="Production record review",
            url=(
                "https://www.ecfr.gov/current/title-21/chapter-I/subchapter-C/part-211"
                "/subpart-J/section-211.192"
            ),
            summary=(
                "Paraphrase: any unexplained discrepancy, and any batch or component that fails "
                "its specifications, must be thoroughly investigated even if the batch has been "
                "distributed. The investigation must extend to other batches and other products "
                "that may be associated with the failure, and a written record must include the "
                "conclusions and follow-up."
            ),
            checked=(
                "2026-11-06: paraphrase checked against the eCFR page. TODO(verify): store the "
                "official text from the govinfo PDF."
            ),
        ),
        RuleRef(
            id="ICH-Q10-3.2.2",
            citation="ICH Q10, section 3.2.2",
            title="Corrective Action and Preventive Action (CAPA) System",
            url="https://www.nihs.go.jp/dbcb/TEXT/Q10.pdf",
            summary=(
                "Paraphrase: investigations should follow a structured approach aimed at the "
                "root cause, with effort and documentation proportionate to the risk."
            ),
            quote=(
                "A structured approach to the investigation process should be used with the "
                "objective of determining the root cause."
            ),
            checked="2026-11-06: quote checked against the ICH Q10 Step 4 text (4 June 2008).",
        ),
        RuleRef(
            id="ICH-Q10-TableII",
            citation="ICH Q10, Table II (commercial manufacturing)",
            title="Application of the CAPA system across the product lifecycle",
            url="https://www.nihs.go.jp/dbcb/TEXT/Q10.pdf",
            summary="Paraphrase: during commercial manufacturing, CAPA effectiveness is evaluated.",
            quote="CAPA should be used and the effectiveness of the actions should be evaluated.",
            checked="2026-11-06: quote checked against the ICH Q10 Step 4 text (4 June 2008).",
        ),
        RuleRef(
            id="FDA-OOS-2022",
            citation=(
                "FDA guidance: Investigating Out-of-Specification (OOS) Test Results for "
                "Pharmaceutical Production, Revision 1 (May 2022)"
            ),
            title="Out-of-specification investigations",
            url=(
                "https://www.fda.gov/regulatory-information/search-fda-guidance-documents"
                "/investigating-out-specification-test-results-pharmaceutical-production"
            ),
            summary=(
                "Paraphrase: an OOS result is investigated, starting in the laboratory; setting "
                "the original result aside needs a documented, assignable cause, and retesting "
                "is not a way to replace an unexplained OOS result."
            ),
            checked=(
                "2026-11-06: title, revision and date checked. TODO(verify): add section numbers "
                "and exact wording from the guidance PDF."
            ),
        ),
    )
}

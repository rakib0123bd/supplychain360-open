"""Corrective-action recommendations and downloadable exception-management protocols.

The protocols are generic operating procedures written for a small or
mid-sized manufacturer's logistics team. They are starting points to be
adapted to each company's contracts, carriers and internal roles. Nothing in
them is legal advice.
"""
from __future__ import annotations

from typing import Any

from .classify import (
    DATA_MISMATCH,
    DND_EXPOSURE,
    EXCEPTION_TYPES,
    FREIGHT_DELAY,
    INVENTORY_RISK,
    PORT_CONGESTION,
    PRODUCTION_DISRUPTION,
    SEVERITY_ORDER,
    Finding,
)

PROTOCOLS: dict[str, dict[str, Any]] = {
    FREIGHT_DELAY: {
        "title": "Freight delay",
        "trigger": "An active shipment's current ETA is at least the configured number of days (default 2) later than its planned ETA.",
        "owner": "Logistics coordinator",
        "response_time": {"medium": "next business day", "high": "same business day", "critical": "within 4 hours"},
        "actions": {
            "medium": [
                "Confirm the revised ETA with the carrier or forwarder and record the stated cause.",
                "Update the expected receipt date on the purchase order in the ERP.",
                "Notify the purchasing contact and the receiving dock of the new date.",
            ],
            "high": [
                "Check which materials are on the shipment and their current days of cover.",
                "Ask the carrier for a recovery plan (priority discharge, transload, team drivers).",
                "Re-book drayage and warehouse appointments to the new ETA to avoid no-show fees.",
            ],
            "critical": [
                "Escalate to the supply-chain manager and production planning.",
                "Request quotes for partial expedite (air or expedited truck) of the constrained items only.",
                "Review alternate sources or inter-plant transfers for the affected materials.",
            ],
        },
        "evidence": ["Carrier's revised ETA and stated cause", "Date/time and name of each contact", "ERP date change reference"],
        "closure": "Shipment delivered, or ETA restored to within tolerance for two consecutive updates.",
    },
    PORT_CONGESTION: {
        "title": "Port congestion risk",
        "trigger": "A shipment still in transit to, or sitting at, a port whose congestion risk level is high or critical in the port-risk feed.",
        "owner": "Logistics coordinator",
        "response_time": {"high": "next business day", "critical": "same business day"},
        "actions": {
            "high": [
                "Pre-file customs entry and confirm documents are complete so the container can move on first availability.",
                "Pre-book the drayage carrier and confirm chassis availability.",
                "Add buffer days to the expected receipt date for shipments not yet arrived.",
            ],
            "critical": [
                "Ask the forwarder about discharge at an alternate port or inland routing for bookings not yet sailed.",
                "Ask the terminal/carrier about extended gate hours or priority pickup programs.",
                "Brief purchasing so that new orders are routed away from the affected gateway where practical.",
            ],
        },
        "evidence": ["Port-risk record (period, score, drivers)", "Routing alternatives considered and their cost"],
        "closure": "Container gated out of the port, or the port's risk level returns to moderate or low.",
    },
    DND_EXPOSURE: {
        "title": "Detention and demurrage exposure",
        "trigger": "A container's demurrage or detention free time has one day or less remaining (high) or has expired (critical).",
        "owner": "Logistics coordinator, with accounts payable for invoices",
        "response_time": {"high": "same business day", "critical": "within 4 hours"},
        "actions": {
            "high": [
                "Schedule pickup (demurrage) or empty return (detention) before the last free day.",
                "Confirm the container is released: freight paid, customs cleared, no holds.",
                "If the terminal has no appointments or the return location refuses empties, save dated proof (screenshots, e-mails).",
            ],
            "critical": [
                "Move the container today if at all possible; each further day adds a per-diem charge.",
                "Request a free-time extension or waiver in writing where the delay was outside your control, attaching the proof collected.",
                "When the invoice arrives, check it for completeness and accuracy before paying, and dispute within the window allowed by the applicable rule and your contract.",
            ],
        },
        "evidence": [
            "Availability, last-free-day and gate-out/return dates",
            "Appointment attempts and terminal/carrier responses",
            "Invoice, completeness check result, dispute correspondence",
        ],
        "closure": "Container returned and all related invoices paid, corrected or waived.",
        "note": (
            "In the United States, detention and demurrage invoices issued by ocean common carriers and marine "
            "terminal operators are subject to the Federal Maritime Commission's billing requirements "
            "(46 CFR Part 541), adopted under the Ocean Shipping Reform Act of 2022. Check the current text of "
            "the regulation for required invoice contents and for invoicing and dispute time limits. "
            "The FreightCostGuard project provides an invoice completeness checker."
        ),
    },
    DATA_MISMATCH: {
        "title": "ERP / TMS data mismatch",
        "trigger": "The reconciliation feed reports a missing, duplicate or inconsistent record linked to the shipment or its purchase order.",
        "owner": "ERP data steward or purchasing",
        "response_time": {"low": "within 5 business days", "medium": "within 2 business days", "high": "next business day"},
        "actions": {
            "low": ["Correct the record at its source system during the regular data-quality review."],
            "medium": [
                "Compare the purchase order, the shipment record and the goods receipt side by side.",
                "Correct the wrong record in its source system (never only in the report).",
                "Re-run reconciliation and confirm the exception clears.",
            ],
            "high": [
                "Hold payment of the related freight and supplier invoices until quantities are confirmed.",
                "Physically verify received quantity if the mismatch involves a goods receipt.",
                "Record the root cause (keying error, interface failure, supplier short-ship) for the monthly review.",
            ],
        },
        "evidence": ["Before/after values of the corrected record", "Root cause category"],
        "closure": "The reconciliation run no longer reports the exception.",
    },
    INVENTORY_RISK: {
        "title": "Inventory at risk",
        "trigger": "An active shipment carries a material whose stockout risk level is high or critical in the material-risk feed.",
        "owner": "Materials planner",
        "response_time": {"high": "next business day", "critical": "same business day"},
        "actions": {
            "high": [
                "Confirm on-hand quantity with a cycle count of the affected material.",
                "Flag the shipment for priority handling: customs, drayage and receiving.",
                "Check open orders and other inbound shipments of the same material that could be pulled in.",
            ],
            "critical": [
                "Agree a production sequence with planning that conserves the constrained material.",
                "Request expedite or split-shipment quotes and compare them with the cost of line downtime.",
                "Contact alternate or domestic suppliers for a bridging quantity.",
            ],
        },
        "evidence": ["Cycle count result", "Options considered with cost and days recovered", "Decision and approver"],
        "closure": "Material received, or projected days of cover back above the safety-stock threshold.",
    },
    PRODUCTION_DISRUPTION: {
        "title": "Production disruption risk",
        "trigger": "A shipment that is delayed, or exposed to a congested port, also carries a material at high or critical stockout risk.",
        "owner": "Supply-chain manager",
        "response_time": {"critical": "within 4 hours"},
        "actions": {
            "critical": [
                "Convene logistics, purchasing and production planning the same day.",
                "Quantify the gap: date the material runs out versus the realistic arrival date.",
                "Decide between expedite, alternate supply, substitution or a planned schedule change, and record the decision.",
                "Inform customer service if finished-goods commitments are affected.",
            ],
        },
        "evidence": ["Gap calculation", "Decision, cost and approver", "Customer commitments affected"],
        "closure": "The triggering delay or inventory risk is cleared, or the schedule change has been executed.",
    },
}

assert set(PROTOCOLS) == set(EXCEPTION_TYPES)


def recommend(finding: Finding) -> list[str]:
    """Corrective actions for one finding: its own severity tier plus every lower tier defined."""
    tiers = PROTOCOLS[finding.type]["actions"]
    limit = SEVERITY_ORDER[finding.severity]
    actions: list[str] = []
    for severity in sorted(tiers, key=SEVERITY_ORDER.__getitem__):
        if SEVERITY_ORDER[severity] <= limit:
            actions.extend(tiers[severity])
    if not actions:  # severity below the lowest tier defined: fall back to the lowest tier
        lowest = min(tiers, key=SEVERITY_ORDER.__getitem__)
        actions = list(tiers[lowest])
    return actions


def protocol_markdown(exception_type: str) -> str:
    """Render one exception-management protocol as a standalone Markdown document."""
    p = PROTOCOLS[exception_type]
    lines = [
        f"# Exception-management protocol: {p['title']}",
        "",
        f"**Exception type:** `{exception_type}`  ",
        f"**Owner:** {p['owner']}",
        "",
        "## Trigger",
        "",
        p["trigger"],
        "",
        "## Response time by severity",
        "",
        "| Severity | First response |",
        "|---|---|",
    ]
    lines += [f"| {sev} | {when} |" for sev, when in p["response_time"].items()]
    lines += ["", "## Corrective actions", ""]
    for severity in sorted(p["actions"], key=SEVERITY_ORDER.__getitem__):
        lines += [f"### {severity.capitalize()} (in addition to lower tiers)", ""]
        lines += [f"{i}. {step}" for i, step in enumerate(p["actions"][severity], 1)]
        lines.append("")
    lines += ["## Evidence to record", ""]
    lines += [f"- {item}" for item in p["evidence"]]
    lines += ["", "## Closure criteria", "", p["closure"], ""]
    if p.get("note"):
        lines += ["## Regulatory note", "", p["note"], ""]
    lines += [
        "---",
        "",
        "Generic template from the SupplyChain360 open-source project (MIT License). Adapt roles, time limits and "
        "steps to your own contracts and organization. This document is operational guidance, not legal advice.",
        "",
    ]
    return "\n".join(lines)


def all_protocols_markdown() -> str:
    return "\n\n".join(protocol_markdown(t) for t in EXCEPTION_TYPES)

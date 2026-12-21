"""Annual reporting duties and deadlines.

Which rule set applies is decided by the financial year end (thresholds for
financial years ending on or after 30 September 2026 differ from earlier
years). All figures come from rule values.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from dateutil.relativedelta import relativedelta


@dataclass
class Duty:
    key: str
    label: str
    required: bool
    explanation: str
    rule_keys: list[str] = field(default_factory=list)
    deadline: date | None = None


@dataclass
class ComplianceResult:
    rule_set_key: str
    rule_set_version: int
    financial_year_end: date
    duties: list[Duty]
    notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["financial_year_end"] = self.financial_year_end.isoformat()
        for duty in d["duties"]:
            if duty["deadline"]:
                duty["deadline"] = duty["deadline"].isoformat()
        return d


def filing_deadline(year_end: date, months: int) -> date:
    """Deadline 'within N months of the financial year end'.

    Calendar months are added; if the target month is shorter, the last day
    of that month is used (e.g. FYE 30 April + 10 months -> 28/29 February).
    """
    return year_end + relativedelta(months=months)


def reminder_dates(deadline: date, offsets_days: list[int]) -> list[tuple[int, date]]:
    """Reminder schedule; positive offsets are days before the deadline, negative are after."""
    return [(o, deadline - timedelta(days=o)) for o in offsets_days]


def _gt(income: Decimal, v: Any) -> bool:
    return income > Decimal(str(v))


def annual_duties(*, structure: str, registered: bool, gross_income: Decimal, gross_assets: Decimal | None,
                  year_end: date, rules: dict[str, Any], rule_set_key: str, rule_set_version: int) -> ComplianceResult:
    r = rules
    months = int(r["filing_deadline_months"])
    deadline = filing_deadline(year_end, months)
    notes: list[str] = []
    duties: list[Duty] = []
    inc = gross_income
    assets = gross_assets if gross_assets is not None else Decimal(0)
    all_file = bool(r.get("annual_return_all_registered", False))

    # Annual return / annual update
    if not registered:
        duties.append(Duty("annual_return", "Annual return to the Charity Commission", False,
                           "Not required while the church is not registered (for example while excepted).", []))
    elif all_file or _gt(inc, r["annual_return_income_over"]):
        why = ("All charities with this structure must submit an annual return whatever their income."
               if all_file else f"Income is over £{Decimal(str(r['annual_return_income_over'])):,.0f}.")
        duties.append(Duty("annual_return", "Annual return to the Charity Commission", True, why,
                           ["annual_return_income_over" if not all_file else "annual_return_all_registered",
                            "filing_deadline_months"], deadline))
    else:
        duties.append(Duty("annual_update", "Update charity details on the register", True,
                           "Income is not over the annual return threshold, but registered charities must keep "
                           "their details up to date each year.", ["annual_return_income_over"], deadline))

    # Accounts and TAR submission
    tar_all = bool(r.get("tar_submission_all_registered", False))
    if registered and (tar_all or _gt(inc, r["tar_accounts_submission_income_over"])):
        duties.append(Duty("submit_accounts_tar", "Send accounts and trustees' annual report to the Commission", True,
                           "Required for all charities with this structure." if tar_all else
                           f"Income is over £{Decimal(str(r['tar_accounts_submission_income_over'])):,.0f}.",
                           ["tar_accounts_submission_income_over"], deadline))
    else:
        duties.append(Duty("submit_accounts_tar", "Send accounts and trustees' annual report to the Commission", False,
                           "Not required to be sent, but accounts must still be prepared and provided on request.",
                           ["tar_accounts_submission_income_over"]))

    # Accounts basis
    if r.get("accruals_always"):
        duties.append(Duty("accruals_accounts", "Prepare accruals accounts (SORP)", True,
                           "Charitable companies must always prepare accruals accounts.", ["accruals_always"]))
    elif _gt(inc, r["receipts_payments_max_income"]):
        duties.append(Duty("accruals_accounts", "Prepare accruals accounts (SORP)", True,
                           f"Income is over £{Decimal(str(r['receipts_payments_max_income'])):,.0f}, so receipts and "
                           "payments accounts are not permitted.", ["receipts_payments_max_income"]))
    else:
        duties.append(Duty("receipts_payments_permitted", "Receipts and payments accounts permitted", True,
                           "The church may prepare simpler receipts and payments accounts unless its governing "
                           "document requires accruals accounts.", ["receipts_payments_max_income"]))

    # External scrutiny
    audit = _gt(inc, r["audit_income_over"]) or (_gt(inc, r["audit_assets_income_over"]) and
                                                 assets > Decimal(str(r["audit_assets_over"])))
    if audit:
        duties.append(Duty("audit", "Audit by a registered auditor", True,
                           "Income and/or gross assets exceed the audit thresholds.",
                           ["audit_income_over", "audit_assets_income_over", "audit_assets_over"]))
    elif _gt(inc, r["independent_examination_income_over"]):
        qualified = _gt(inc, r["qualified_examiner_income_over"])
        duties.append(Duty("independent_examination",
                           "Independent examination (or audit)" + (" by a qualified examiner" if qualified else ""),
                           True,
                           f"Income is over £{Decimal(str(r['independent_examination_income_over'])):,.0f}."
                           + (" Above "
                              f"£{Decimal(str(r['qualified_examiner_income_over'])):,.0f} the examiner must be a member "
                              "of a body listed in the Charities Act 2011." if qualified else ""),
                           ["independent_examination_income_over", "qualified_examiner_income_over"]))
    else:
        duties.append(Duty("no_external_scrutiny", "No independent examination or audit required by law", True,
                           "Check the governing document and any funding agreements, which may still require one.",
                           ["independent_examination_income_over"]))

    if structure == "charitable_company":
        notes.append("Charitable companies must also file accounts and a confirmation statement with Companies "
                     "House under the Companies Act 2006. Those deadlines are not calculated here yet.")
    return ComplianceResult(rule_set_key, rule_set_version, year_end, duties, notes)


def return_requirements(*, registered: bool, gross_income: Decimal, duties: list[Duty], return_rules: dict[str, Any]) -> list[Duty]:
    """Extra items the annual return asks for, from the 'annual_return' rule set."""
    out: list[Duty] = []
    if not registered:
        return out
    if _gt(gross_income, return_rules["serious_incident_declaration_income_over"]):
        out.append(Duty("serious_incident_declaration", "Declare there were no unreported serious incidents", True,
                        f"Income is over £{Decimal(str(return_rules['serious_incident_declaration_income_over'])):,.0f}, so the "
                        "annual return asks the trustees to confirm there were no serious incidents in the year that should "
                        "have been reported but were not.", ["serious_incident_declaration_income_over"]))
    scrutiny = any(d.required and d.key in ("independent_examination", "audit") for d in duties)
    sending = any(d.required and d.key == "submit_accounts_tar" for d in duties)
    if scrutiny and sending and return_rules.get("examiner_report_with_accounts"):
        out.append(Duty("examiner_report", "Upload the examiner's or auditor's report with the accounts", True,
                        "The accounts must be independently examined or audited and are sent to the Commission, so the "
                        "report goes with them.", ["examiner_report_with_accounts"]))
    return out

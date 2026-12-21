"""Registration eligibility and legal triage engine (England and Wales).

Pure function: answers + rule values + date -> outcome with reasons and
citations. It never reads thresholds from code; every number and list comes
from the active rule set (see app/seed/rules.py and the rules admin API).

This is a regulatory guidance and triage tool, not a legal determination.
Authorised professionals may override the outcome with a documented reason.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any


class Outcome(str, Enum):
    registration_required = "registration_required"
    voluntary = "eligible_for_voluntary_registration"
    excepted_prepare = "currently_excepted_prepare_for_2031"
    already_registered = "already_registered"
    part_of_another = "potentially_part_of_another_charity"
    further_assessment = "further_assessment_required"
    outside_jurisdiction = "outside_jurisdiction"


OUTCOME_LABELS = {
    Outcome.registration_required: "Registration required",
    Outcome.voluntary: "Eligible for voluntary registration",
    Outcome.excepted_prepare: "Currently excepted: registration preparation required before 2031",
    Outcome.already_registered: "Already registered",
    Outcome.part_of_another: "Potentially part of another registered charity",
    Outcome.further_assessment: "Further legal assessment required",
    Outcome.outside_jurisdiction: "Outside the jurisdiction of the Charity Commission for England and Wales",
}


@dataclass
class Citation:
    rule_key: str
    title: str
    url: str
    classification: str


@dataclass
class Reason:
    text: str
    rule_keys: list[str] = field(default_factory=list)


@dataclass
class AssessmentResult:
    outcome: Outcome
    label: str
    summary: str
    reasons: list[Reason]
    citations: list[Citation]
    flags: list[str]
    after_exception_ends: str | None
    disclaimer: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        return d


@dataclass
class RuleValue:
    value: Any
    title: str
    url: str
    classification: str


DISCLAIMER = (
    "This assessment is regulatory guidance to help you prepare. It is not a legal determination. "
    "If you are unsure, or the result is 'Further legal assessment required', take advice from a "
    "charity law professional or contact the Charity Commission."
)

JURISDICTION_IN = {"england", "wales"}


def _money(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    return Decimal(str(v))


def _fmt(v: Decimal | int) -> str:
    return f"£{Decimal(v):,.0f}"


class _Ctx:
    def __init__(self, rules: dict[str, RuleValue]):
        self.rules = rules
        self.used: dict[str, Citation] = {}

    def get(self, key: str) -> Any:
        r = self.rules[key]
        self.used.setdefault(key, Citation(key, r.title, r.url, r.classification))
        return r.value


def assess(answers: dict[str, Any], rules: dict[str, RuleValue], on: date) -> AssessmentResult:
    ctx = _Ctx(rules)
    reasons: list[Reason] = []
    flags: list[str] = []
    flag_keys: list[str] = []

    def done(outcome: Outcome, summary: str, after: str | None = None) -> AssessmentResult:
        # Cite only the rules the reasoning and flags actually relied on, in order of first use.
        keys: list[str] = []
        for k in [k for r in reasons for k in r.rule_keys] + flag_keys:
            if k in rules and k not in keys:
                keys.append(k)
        cites = [Citation(k, rules[k].title, rules[k].url, rules[k].classification) for k in keys]
        return AssessmentResult(outcome, OUTCOME_LABELS[outcome], summary, reasons, cites, flags, after, DISCLAIMER)

    # Readiness flags that never change the legal outcome on their own.
    if answers.get("governing_document_status") in {"incomplete", "none"}:
        flags.append("No complete governing document has been identified. The Charity Commission requires a "
                     "governing document with each registration application.")
        flag_keys.append("governing_document_required")
    if int(answers.get("trustees_overseas") or 0) > 0:
        flags.append("One or more trustees live outside the UK. This does not prevent registration, but trustee "
                     "identity and eligibility checks may take longer; record a UK correspondence address.")
    if answers.get("property_arrangements") and len(answers["property_arrangements"]) > 1:
        flags.append("The church has more than one property-holding arrangement (for example custodian or "
                     "denominational property trustees). Check whether any property is held by a separate "
                     "charity; professional review is recommended.")
    if int(answers.get("number_of_trustees") or 0) and int(answers["number_of_trustees"]) < int(ctx.get("recommended_minimum_trustees")):
        flags.append("Fewer than three trustees: having at least three is widely recommended good practice. Check the governing document, which may set a minimum.")
        flag_keys.append("recommended_minimum_trustees")

    # 1. Jurisdiction
    country = (answers.get("country") or "").lower()
    if not country:
        reasons.append(Reason("We do not yet know where the church is based."))
        return done(Outcome.further_assessment, "Tell us where the church is based to continue.")
    if country not in JURISDICTION_IN:
        reasons.append(Reason(
            "The church is based outside England and Wales. The Charity Commission for England and Wales "
            "registers charities in England and Wales only. Scottish charities are regulated by OSCR and Northern "
            "Ireland charities by the Charity Commission for Northern Ireland.", ["jurisdiction"]))
        return done(Outcome.outside_jurisdiction, "The church appears to fall under another regulator.")

    # 2. Already registered
    if answers.get("already_registered") is True:
        num = answers.get("charity_number")
        if num:
            reasons.append(Reason(f"You told us the church is registered with charity number {num}. "
                                  "We will check this against the Register of Charities when that check is enabled."))
            return done(Outcome.already_registered, "The church is already on the Register of Charities.")
        reasons.append(Reason("You told us the church is registered but no charity number was given."))
        flags.append("Add the registered charity number so it can be checked against the Register of Charities.")
        return done(Outcome.further_assessment, "We need the registered charity number to confirm this.")

    # 3. Charitable status
    charitable = answers.get("charitable_purposes_exclusive")
    if charitable == "no":
        reasons.append(Reason("You told us the organisation does not have exclusively charitable purposes. "
                              "Only charities can register with the Charity Commission.", ["charity_definition"]))
        ctx.get("charity_definition")
        return done(Outcome.further_assessment, "The organisation may not be a charity. Take professional advice.")
    if charitable in (None, "unsure"):
        flags.append("Confirm that the church's purposes are exclusively charitable (advancement of religion is a "
                     "recognised charitable purpose, but it must be for the public benefit).")
        flag_keys.append("charity_definition")

    # 4. Part of another charity
    part = answers.get("part_of_larger_charity")
    if part == "yes":
        reasons.append(Reason(
            "You told us the church is part of a larger charity. If the church is a branch or part of another "
            "charity rather than a separate charity, that charity is responsible for registration and the "
            "church may not need to register separately.", ["separate_charity_test"]))
        ctx.get("separate_charity_test")
        return done(Outcome.part_of_another,
                    "Confirm with the larger charity whether the church is a separate charity.")
    if part == "unsure":
        reasons.append(Reason("It is not yet clear whether the church is a separate charity or part of a larger "
                              "charity. This affects who is responsible for registration.", ["separate_charity_test"]))
        ctx.get("separate_charity_test")
        return done(Outcome.further_assessment, "Establish whether the church is a separate charity.")

    # 5. Legal structure
    structure = answers.get("legal_structure")
    if structure in (None, "", "unknown", "other"):
        reasons.append(Reason("The church's legal structure is not yet known. The registration position depends "
                              "on it (for example, CIOs must always register)."))
        return done(Outcome.further_assessment, "Identify the church's legal structure.")

    if structure == "cio":
        ctx.get("cio_must_register")
        reasons.append(Reason(
            "A charitable incorporated organisation (CIO) must register whatever its income, and only exists once "
            "registered. The church exception does not apply to CIOs.", ["cio_must_register"]))
        return done(Outcome.registration_required,
                    "As a CIO, the church must be registered with the Charity Commission.")

    income = _money(answers.get("gross_income"))
    if income is None:
        reasons.append(Reason("We need the church's gross annual income for its last financial year (or a "
                              "reasonable estimate) to apply the registration thresholds."))
        return done(Outcome.further_assessment, "Enter the church's annual income.")
    if answers.get("income_basis") == "estimate":
        flags.append("Income is an estimate. Re-run the assessment once accounts are available.")

    general = Decimal(str(ctx.get("general_registration_income_threshold")))
    excepted_limit = Decimal(str(ctx.get("excepted_income_limit")))
    end_date = date.fromisoformat(ctx.get("church_exception_end_date"))
    bodies = {b["key"]: b["name"] for b in ctx.get("excepted_church_bodies")}
    condition_defs = {c["key"]: c for c in ctx.get("excepted_church_connection_conditions")}
    former = {b["key"]: b["name"] for b in (rules["formerly_excepted_bodies"].value if "formerly_excepted_bodies" in rules else [])}

    # 6. Church exception (Charities (Exception from Registration) Regulations 1996, as amended 2021)
    body_key = answers.get("denomination_body_key")
    religion = answers.get("wholly_or_mainly_religion")
    condition = answers.get("affiliation_condition")
    exception_live = on <= end_date
    in_listed_body = body_key in bodies
    cdef = condition_defs.get(condition or "")
    condition_met = bool(cdef) and (not cdef.get("applies_to_bodies") or body_key in cdef["applies_to_bodies"])

    if in_listed_body and structure == "charitable_company":
        reasons.append(Reason(
            "The church is a charitable company linked to a body listed in the exception regulations. Whether the "
            "exception applies to a company structure needs to be confirmed by a professional before relying on it.",
            ["excepted_church_bodies"]))
        flags.append("Professional review: confirm whether the church exception applies to this charitable company.")
        return done(Outcome.further_assessment, "A professional should confirm the position for this company.")

    if in_listed_body and exception_live:
        missing = []
        if religion is not True:
            missing.append("be wholly or mainly concerned with the advancement of religion")
        if not condition_met:
            missing.append("meet one of the connection conditions (a place of public religious worship, a trust "
                           "corporation connected to the body as trustee, or accounts sent to the body)")
        if missing:
            reasons.append(Reason(
                f"The church is linked to {bodies[body_key]}, which is listed in the exception regulations, but to "
                f"be excepted it must also {' and '.join(missing)}. We could not confirm this.",
                ["excepted_church_bodies", "excepted_church_connection_conditions"]))
            if religion is None or condition in (None, "", "unsure"):
                return done(Outcome.further_assessment,
                            "Confirm the church's purposes and its connection with the denomination.")
            # Conditions clearly not met: the general rules apply.
        elif income <= excepted_limit:
            reasons.append(Reason(
                f"The church is linked to {bodies[body_key]}, a body listed in the exception regulations, is wholly "
                f"or mainly concerned with advancing religion, meets a connection condition, and has gross income of "
                f"{_fmt(income)}, which is not more than the {_fmt(excepted_limit)} limit for excepted charities.",
                ["excepted_church_bodies", "excepted_church_connection_conditions", "excepted_income_limit"]))
            reasons.append(Reason(
                f"This exception is temporary and ends on {end_date:%d %B %Y}. The church may also ask to register "
                "voluntarily before then.", ["church_exception_end_date", "excepted_voluntary_registration"]))
            ctx.get("excepted_voluntary_registration")
            if income > general:
                after = (f"When the exception ends on {end_date:%d %B %Y}, a church with income over {_fmt(general)} "
                         "will need to be registered. Start preparing the application now.")
            else:
                after = (f"When the exception ends, the normal {_fmt(general)} threshold applies. At current income "
                         f"the church would not be required to register, but check again before {end_date:%B %Y}.")
            return done(Outcome.excepted_prepare, "The church does not need to register yet, but should prepare.",
                        after)
        else:
            reasons.append(Reason(
                f"The church is linked to {bodies[body_key]}, but its gross income of {_fmt(income)} is more than "
                f"the {_fmt(excepted_limit)} limit for excepted charities, so the exception does not apply.",
                ["excepted_income_limit"]))
            return done(Outcome.registration_required, "The church must register with the Charity Commission.")
    elif in_listed_body and not exception_live:
        reasons.append(Reason(f"The temporary church exception ended on {end_date:%d %B %Y}.",
                              ["church_exception_end_date"]))
    elif body_key in former:
        ctx.get("formerly_excepted_bodies")
        reasons.append(Reason(
            f"Churches connected with {former[body_key]} are no longer excepted under the 1996 regulations, so the "
            "church exception does not apply.", ["formerly_excepted_bodies"]))
    elif body_key and body_key not in bodies:
        reasons.append(Reason(
            "The church's denomination or network is not one of the bodies listed in the exception regulations, so "
            "the church exception does not apply. Being a Christian church does not by itself make a church "
            "excepted.", ["excepted_church_bodies"]))
        ctx.get("excepted_church_bodies")

    # 7. General threshold (Charities Act 2011 s.30(2)(d))
    if income > general:
        reasons.append(Reason(f"The church's gross income of {_fmt(income)} is over the {_fmt(general)} "
                              "registration threshold.", ["general_registration_income_threshold"]))
        return done(Outcome.registration_required, "The church must register with the Charity Commission.")
    reasons.append(Reason(
        f"The church's gross income of {_fmt(income)} is not over the {_fmt(general)} threshold, so it is not "
        "required to register. It may apply voluntarily, but the Commission only accepts voluntary applications "
        "from small charities in exceptional circumstances. It could instead consider becoming a CIO, which must "
        "register whatever its income.", ["general_registration_income_threshold", "small_charity_voluntary_registration"]))
    ctx.get("small_charity_voluntary_registration")
    return done(Outcome.voluntary, "Registration is not currently required.")

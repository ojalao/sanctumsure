from app.engines.eligibility import RuleValue


def rule_values_from_seed(rule_set: dict) -> dict[str, RuleValue]:
    return {x["key"]: RuleValue(x["value"], x["citation_title"], x["citation_url"], x["classification"])
            for x in rule_set["rules"]}


def plain_values_from_seed(rule_set: dict) -> dict:
    return {x["key"]: x["value"] for x in rule_set["rules"]}

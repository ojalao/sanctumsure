"""The regulatory assistant: answers questions only from SanctumSure's reviewed knowledge base and
the active regulatory rules, with a link to the official source for every point.

How an answer is built:
1. Find the most relevant knowledge entries (PostgreSQL full-text search) and rules in force.
2. If AI is configured, send the question (with personal details removed) and only those
   numbered sources to the model, and require every paragraph to name the sources it uses.
   Paragraphs that cite nothing we sent are dropped and counted.
3. Without AI (or if the AI call fails), show the most relevant entries themselves.
4. Add warnings when a cited source has changed since it was reviewed, has not been checked
   recently, or when nothing relevant was found. Every answer says it is guidance, not legal advice.

The assistant never changes rules or records, and it never decides a church's legal position.
"""
import logging
import re
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.documents import ai
from app.documents.redact import redact
from app.services import billing
from app.models import (AssistantQuery, KnowledgeChunk, RegulatoryRuleSet, RegulatorySource, RegulatoryUpdate)

log = logging.getLogger(__name__)

MAX_QUESTION = 1000
MAX_CHUNKS = 6
MAX_RULES = 4
STALE_CHECK_DAYS = 31
STALE_REVIEW_DAYS = 366
DISCLAIMER = ("This is general guidance from official sources, not legal advice or a decision about your church. "
              "Check the linked source, and take professional advice where your situation is unusual.")
CLASS_LABEL = {"legal_requirement": "Legal requirement", "commission_guidance": "Charity Commission guidance",
               "denominational_requirement": "Denominational requirement", "good_practice": "Good practice",
               "platform_option": "SanctumSure setting"}
_STOP = set("a an and are as at be by can do does for from has have how i if in is it its my of on or our should "
            "so that the their there this to we what when where which who why will with you your church churches "
            "charity charities need needs".split())


# Everyday words mapped to the words the guidance uses.
_SYNONYMS = {"many": "number", "minimum": "number", "due": "deadline", "late": "deadline", "examiner": "examination",
             "audited": "audit", "gdpr": "data", "religious": "religion", "belief": "religion", "beliefs": "religion",
             "sign": "declaration", "signature": "declaration"}


def _terms(q: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z]+", q.lower()) if w not in _STOP and len(w) > 1]
    words += [_SYNONYMS[w] for w in words if w in _SYNONYMS]
    return list(dict.fromkeys(words))[:20]


def retrieve_chunks(db: Session, question: str, limit: int = MAX_CHUNKS) -> list[KnowledgeChunk]:
    terms = _terms(question)
    if not terms:
        return []
    tsq = " | ".join(f"{t}:*" for t in terms)
    rows = db.execute(text(
        "SELECT id, ts_rank_cd(search, q) AS rank FROM knowledge_chunks, to_tsquery('english', :tsq) q "
        "WHERE superseded_at IS NULL AND search @@ q ORDER BY rank DESC, key LIMIT :n"), {"tsq": tsq, "n": limit}).all()
    if not rows:
        return []
    by_id = {c.id: c for c in db.scalars(select(KnowledgeChunk).options(selectinload(KnowledgeChunk.source))
                                          .where(KnowledgeChunk.id.in_([r.id for r in rows]))).all()}
    return [by_id[r.id] for r in rows if r.id in by_id]


def retrieve_rules(db: Session, question: str, on: date, limit: int = MAX_RULES) -> list[dict]:
    """Rules from rule sets that are active and approved, scored by shared words with the question."""
    terms = set(_terms(question))
    if not terms:
        return []
    sets = db.scalars(select(RegulatoryRuleSet).options(selectinload(RegulatoryRuleSet.rules))
                      .where(RegulatoryRuleSet.status == "active", RegulatoryRuleSet.approved_at.is_not(None))
                      .where((RegulatoryRuleSet.effective_to.is_(None)) | (RegulatoryRuleSet.effective_to >= on - timedelta(days=730)))
                      ).all()
    scored = []
    for rs in sets:
        for r in rs.rules:
            words = set(_terms(f"{r.description} {rs.title}"))
            score = len(terms & words) + sum(1 for t in terms for w in words if len(t) > 3 and w.startswith(t) and w != t) * 0.5
            if score >= 2:
                window = f"from {rs.effective_from:%-d %B %Y}" + (f" to {rs.effective_to:%-d %B %Y}" if rs.effective_to else "")
                in_force = rs.effective_from <= on and (rs.effective_to is None or rs.effective_to >= on)
                scored.append((score, {
                    "in_force": in_force, "rule_set": rs.key, "version": rs.version, "key": r.key, "title": rs.title, "window": window,
                    "description": r.description, "value": r.value, "classification": r.classification,
                    "citation_title": r.citation_title, "citation_url": r.citation_url}))
    # Best matches first; among equals, rules in force today before older or future versions.
    scored.sort(key=lambda x: (-x[0], not x[1]["in_force"]))
    out, per_key = [], {}
    for _, s in scored:
        if per_key.get(s["key"], 0) >= 2:
            continue
        per_key[s["key"]] = per_key.get(s["key"], 0) + 1
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _fmt_value(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)) and abs(v) >= 1000:
        return f"£{v:,.0f}"
    if isinstance(v, list):
        return f"{len(v)} items"
    return str(v)


def build_sources(chunks: list[KnowledgeChunk], rules: list[dict]) -> list[dict]:
    out = []
    for i, c in enumerate(chunks, 1):
        out.append({"id": f"K{i}", "kind": "knowledge", "chunk_id": str(c.id), "heading": c.heading, "text": c.body,
                    "classification": c.classification, "source_key": c.source.key, "source_title": c.source.title,
                    "url": c.anchor_url or c.source.url, "verified_on": c.verified_on.isoformat()})
    for i, r in enumerate(rules, 1):
        out.append({"id": f"R{i}", "kind": "rule", "heading": f"{r['title']} (v{r['version']}, {r['window']})",
                    "text": f"{r['description'].rstrip('.')}. Value used by SanctumSure: {_fmt_value(r['value'])}.", "classification": r["classification"],
                    "source_key": r["rule_set"], "source_title": r["citation_title"], "url": r["citation_url"],
                    "rule_set": r["rule_set"], "rule_key": r["key"]})
    return out


def _warnings(db: Session, sources: list[dict], cited: set[str], today: date) -> list[str]:
    keys = {s["source_key"] for s in sources if s["id"] in cited and s["kind"] == "knowledge"}
    if not keys:
        return []
    out = []
    srcs = db.scalars(select(RegulatorySource).where(RegulatorySource.key.in_(keys))).all()
    # A source is "pending" while it has an update that isn't dismissed and that is newer than the last time a
    # person confirmed our summaries still match it.
    rows = db.execute(select(RegulatoryUpdate.source_id, RegulatoryUpdate.created_at).where(
        RegulatoryUpdate.status != "dismissed", RegulatoryUpdate.source_id.in_([s.id for s in srcs]))).all()
    reviewed = {s.id: s.reviewed_at for s in srcs}
    pending = {sid for sid, at in rows if not reviewed[sid] or at > reviewed[sid]}
    now = datetime.combine(today, datetime.min.time(), UTC)
    for s in sorted(srcs, key=lambda s: s.title):
        if s.id in pending:
            out.append(f"\"{s.title}\" has changed since SanctumSure last reviewed it. Our summary may be out of date "
                       "until a regulatory administrator has checked the change, so read the official page.")
        elif s.monitor_method == "govuk_content" and s.monitor_enabled and (
                not s.last_checked_at or now - s.last_checked_at > timedelta(days=STALE_CHECK_DAYS)):
            out.append(f"\"{s.title}\" has not been checked for changes in the last {STALE_CHECK_DAYS} days.")
        elif s.monitor_method == "manual" and (not s.reviewed_at or now - s.reviewed_at > timedelta(days=STALE_REVIEW_DAYS)):
            out.append(f"\"{s.title}\" is checked by hand, and has not been re-checked in the last year.")
    return out


def _excerpt_answer(sources: list[dict]) -> dict:
    picks = [s for s in sources if s["kind"] == "knowledge"][:3] or sources[:2]
    return {"coverage": "partial" if picks else "not_covered",
            "paragraphs": [{"text": s["text"], "source_ids": [s["id"]]} for s in picks], "conflicts": []}


def _validate(raw: dict, sources: list[dict]) -> tuple[dict, int]:
    """Keep only paragraphs that cite sources we actually supplied.

    Returns the answer and how many citations were dropped (unknown ids, plus paragraphs citing nothing)."""
    ids = {s["id"] for s in sources}
    dropped, paras = 0, []
    for p in (raw.get("paragraphs") or [])[:12]:
        given = [i for i in (p.get("source_ids") or []) if isinstance(i, str)]
        good = [i for i in dict.fromkeys(given) if i in ids]
        dropped += len(given) - len(good)
        if good and str(p.get("text", "")).strip():
            paras.append({"text": str(p["text"])[:2000], "source_ids": good})
        elif str(p.get("text", "")).strip() and not given:
            dropped += 1  # a paragraph citing no source at all is not shown either
    coverage = raw.get("coverage") if raw.get("coverage") in {"supported", "partial", "not_covered"} else "partial"
    if not paras:
        coverage = "not_covered"
    elif dropped and coverage == "supported":
        coverage = "partial"
    conflicts = [str(c)[:500] for c in (raw.get("conflicts") or [])][:5]
    return {"coverage": coverage, "paragraphs": paras, "conflicts": conflicts}, dropped


def ask(db: Session, user_id: uuid.UUID, question: str, organisation_id: uuid.UUID | None = None,
        today: date | None = None) -> dict:
    today = today or date.today()
    question = question.strip()[:MAX_QUESTION]
    chunks = retrieve_chunks(db, question)
    rules = retrieve_rules(db, question, today)
    sources = build_sources(chunks, rules)
    prov = ai.provider()
    log_row = AssistantQuery(user_id=user_id, organisation_id=organisation_id, question_chars=len(question),
                             chunk_ids=[str(c.id) for c in chunks], cited_chunk_ids=[], dropped_citations=0,
                             mode="excerpts", confidence="not_covered", outcome="ok")
    notes: list[str] = []
    if not sources:
        answer, log_row.outcome = {"coverage": "not_covered", "paragraphs": [], "conflicts": []}, "no_sources"
    elif prov is None:
        answer = _excerpt_answer(sources)
        notes.append("AI answers are switched off, so these are the most relevant entries from the knowledge base.")
    elif organisation_id and not billing.require_capacity(organisation_id, "ai_questions_per_month", soft=True):
        answer = _excerpt_answer(sources)
        notes.append("Your plan's AI answers for this month are used up, so these are the most relevant entries instead.")
    else:
        clean, counts = redact(question)
        log_row.redactions = counts or None
        try:
            res = prov.answer(clean, sources)
            log_row.mode, log_row.provider, log_row.model = "ai", prov.name, res.model
            log_row.input_tokens, log_row.output_tokens, log_row.request_id = res.input_tokens, res.output_tokens, res.request_id
            if res.outcome == "refused":
                log_row.outcome = "refused"
                answer = _excerpt_answer(sources)
                notes.append("The AI service declined this question, so these are the most relevant entries instead.")
            else:
                answer, log_row.dropped_citations = _validate(res.data, sources)
                if log_row.dropped_citations:
                    notes.append("Part of the AI's answer was removed because it did not point to one of our sources.")
        except ai.AIUnavailable as e:
            log.warning("Assistant AI unavailable: %s", e)
            log_row.mode, log_row.provider, log_row.outcome = "excerpts", prov.name, "error"
            answer = _excerpt_answer(sources)
            notes.append("The AI service is not available at the moment, so these are the most relevant entries instead.")
    cited = {i for p in answer["paragraphs"] for i in p["source_ids"]}
    log_row.cited_chunk_ids = [s["chunk_id"] for s in sources if s["id"] in cited and s["kind"] == "knowledge"]
    log_row.confidence = answer["coverage"]
    db.add(log_row)
    warnings = _warnings(db, sources, cited, today)
    if answer["coverage"] == "not_covered":
        warnings.insert(0, "SanctumSure's knowledge base does not cover this question, so we can't give a reliable "
                           "answer. Look at the Charity Commission's guidance on GOV.UK or ask a professional adviser.")
    if answer["conflicts"]:
        warnings.extend(f"Sources may disagree: {c}" for c in answer["conflicts"])
    return {"question": question, "mode": log_row.mode, "coverage": answer["coverage"],
            "paragraphs": answer["paragraphs"],
            "sources": [{**{k: v for k, v in s.items() if k != "text"},
                         "classification_label": CLASS_LABEL.get(s["classification"], s["classification"]),
                         "excerpt": s["text"], "cited": s["id"] in cited} for s in sources],
            "warnings": warnings, "notes": notes, "disclaimer": DISCLAIMER}


def usage_summary(db: Session, since: datetime) -> dict:
    rows = db.execute(select(AssistantQuery.mode, AssistantQuery.confidence, func.count())
                      .where(AssistantQuery.created_at >= since)
                      .group_by(AssistantQuery.mode, AssistantQuery.confidence)).all()
    return {"total": sum(r[2] for r in rows), "by": [{"mode": m, "coverage": c, "count": n} for m, c, n in rows]}

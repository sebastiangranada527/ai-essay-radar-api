import pytest
from errors import BusinessRuleError, NotFoundError
from fakes import make_essay
from processing import ALLOWED_TAGS, build_mock_draft, render_markdown, slugify, target_path_for, validate_draft


def read_essay(repos, essay_id="e1", **over):
    repos.essays.docs[essay_id] = make_essay(essay_id, status="read", **over)
    repos.decisions.add({"id": "d1", "essay_id": essay_id, "action": "marked_read", "decided_at": "2026-12-13T03:00:00.000Z"})


def draft_payload(**over):
    payload = build_mock_draft(make_essay("e1"), "2026-12-13")
    payload.update(over)
    return payload


def test_mock_draft_is_valid_and_deterministic():
    payload = draft_payload()
    assert validate_draft(payload) == []
    assert payload == build_mock_draft(make_essay("e1"), "2026-12-13")
    assert len(payload["connections"]) >= 2 and len(payload["tags"]) >= 2 and payload["srs_cards"]
    assert set(payload["tags"]) <= set(ALLOWED_TAGS)
    assert {c["type"] for c in payload["connections"]} <= {"[CONEXIÓN]", "[TENSIÓN]", "[EXTENSIÓN]"}


def test_mock_draft_handles_missing_author_and_summary():
    payload = build_mock_draft(make_essay("e1", author=None, summary=None, published_at=None), "2026-12-13")
    assert payload["author"] == "Autor por confirmar" and payload["summary"] and validate_draft(payload) == []


def test_validation_reports_each_kind_of_problem():
    errors = validate_draft(draft_payload(
        thesis="  ", source_url="ftp://x", tags=["philosophy", "inventada"], srs_cards=[],
        connections=[{"entity": "no-existe", "type": "[OTRO]", "notes": "n"}],
    ))
    text = " | ".join(errors)
    for expected in ("thesis", "source_url", "Tags fuera de SCHEMA.md: inventada", "srs_cards", "al menos 2 conexiones", "tipo debe ser",
                     "Conexiones ausentes de index.md: no-existe"):
        assert expected in text


def test_target_path_uses_last_name_title_and_year():
    payload = draft_payload(author="Ana María Pérez", title="¿Qué es un ensayo?", published_at="2026-12-10T10:00:00.000Z")
    assert target_path_for(payload) == "raw/articles/perez-que-es-un-ensayo-2026.md"
    assert target_path_for(draft_payload(published_at="")).endswith("-sin-fecha.md")
    assert len(slugify("x" * 300)) == 90


def test_render_markdown_has_frontmatter_body_and_hash_of_the_body():
    import hashlib
    markdown = render_markdown(draft_payload(title='Título: "con" comillas'), "2026-12-14")
    assert markdown.startswith("---\ntipo: ensayo\n") and '\ntitulo: "Título: \\"con\\" comillas"\n' in markdown
    front, body = markdown[4:].split("\n---\n", 1)
    assert f"sha256: {hashlib.sha256(body.encode()).hexdigest()}" in front and "ingested: \"2026-12-14\"" in front
    assert body.startswith("# Título") and "## Tesis desnuda" in body and "- [[ai-ethics]] — [CONEXIÓN]" in body


# --- servicio ----------------------------------------------------------------------------------------------------------
def test_draft_only_after_the_essay_is_read(repos, processing_service):
    repos.essays.docs["e1"] = make_essay("e1", status="ranked")
    with pytest.raises(BusinessRuleError, match="Solo un ensayo confirmado como leído puede procesarse."):
        processing_service.create_draft("e1")
    with pytest.raises(NotFoundError):
        processing_service.create_draft("nope")
    repos.essays.docs["e1"]["status"] = "read"
    assert processing_service.create_draft("e1")["status"] == "draft"


def test_create_draft_is_idempotent_and_uses_the_reading_day_in_bogota(repos, processing_service):
    read_essay(repos)
    first = processing_service.create_draft("e1")
    assert first["payload"]["read_at"] == "2026-12-12"  # 03:00 UTC del 13 = 22:00 del 12 en Bogotá
    assert processing_service.create_draft("e1")["id"] == first["id"]
    assert processing_service.get_draft("e1")["id"] == first["id"]


def test_get_draft_before_creating_is_not_found(repos, processing_service):
    read_essay(repos)
    with pytest.raises(NotFoundError, match="Todavía no hay un borrador"):
        processing_service.get_draft("e1")


def test_finalize_requires_a_draft(repos, processing_service):
    read_essay(repos)
    with pytest.raises(BusinessRuleError, match="Primero genera el borrador."):
        processing_service.finalize("e1")


def test_finalize_returns_path_markdown_and_is_immutable_afterwards(repos, processing_service, clock):
    read_essay(repos)
    processing_service.create_draft("e1")
    result = processing_service.finalize("e1")
    assert result["target_path"].startswith("raw/articles/perez-ensayo-e1-2026") and result["markdown"].startswith("---\n")
    assert result["finalized_at"] == "2026-12-14T12:00:00.000Z"
    stored = repos.drafts.docs["e1"]
    assert stored["status"] == "finalized" and stored["rendered_markdown"] == result["markdown"]
    with pytest.raises(BusinessRuleError, match="El raw ya fue finalizado y no puede regenerarse."):
        processing_service.create_draft("e1")
    with pytest.raises(BusinessRuleError, match="finalizada|finalizado"):
        processing_service.finalize("e1")
    assert repos.drafts.docs["e1"]["rendered_markdown"] == result["markdown"]


def test_finalize_with_an_invalid_draft_lists_errors_and_stays_a_draft(repos, processing_service):
    read_essay(repos)
    draft = processing_service.create_draft("e1")
    repos.drafts.docs["e1"]["payload"]["tags"] = ["inventada"]
    with pytest.raises(BusinessRuleError) as raised:
        processing_service.finalize("e1")
    assert "Tags fuera de SCHEMA.md: inventada." in str(raised.value) and "al menos 2 etiquetas" in str(raised.value)
    assert repos.drafts.docs["e1"]["status"] == "draft" and repos.drafts.docs["e1"]["id"] == draft["id"]

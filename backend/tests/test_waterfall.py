from app.providers.waterfall import get_registered_providers
from app.providers.web_deep_provider import extract_people_from_html
from app.providers.xray_social_provider import parse_ddgs_linkedin_hits


def test_registered_providers_are_cost_ordered():
    providers = get_registered_providers()
    tiers = [p.cost_tier for p in providers]
    assert tiers == sorted(tiers)
    names = [p.name for p in providers]
    assert "web_deep_crawler" in names
    assert "xray_public_social" in names
    assert "hunter_byok_api" in names


def test_web_deep_jsonld_person_extraction():
    html = """
    <html><head>
      <script type="application/ld+json">
      {"@context":"https://schema.org","@type":"Person","name":"María Gómez","jobTitle":"Gerente General","email":"mailto:maria@acme.ec"}
      </script>
    </head><body></body></html>
    """
    people = extract_people_from_html(html, "https://acme.ec/equipo")
    assert len(people) == 1
    assert people[0].full_name == "María Gómez"
    assert people[0].role == "Gerente General"
    assert people[0].email == "maria@acme.ec"


def test_xray_linkedin_parser():
    hits = [
        {"href": "https://ec.linkedin.com/company/acme-corp", "title": "Acme Corp | LinkedIn", "body": "Acme Corp Ecuador"},
        {"href": "https://ec.linkedin.com/in/carlos-mendoza-123", "title": "Carlos Mendoza - Director Comercial - Acme Corp | LinkedIn", "body": "Acme Corp"},
        {"href": "https://ec.linkedin.com/in/unrelated-person", "title": "Unrelated Person - Other Co | LinkedIn", "body": "Nothing here"},
    ]
    comp_li, contacts = parse_ddgs_linkedin_hits(hits, "Acme Corp S.A.", "acmecorp.ec")
    assert comp_li == "https://ec.linkedin.com/company/acme-corp"
    assert len(contacts) == 1
    assert contacts[0].full_name == "Carlos Mendoza"
    assert contacts[0].role == "Director Comercial"
    assert contacts[0].linkedin_url == "https://ec.linkedin.com/in/carlos-mendoza-123"

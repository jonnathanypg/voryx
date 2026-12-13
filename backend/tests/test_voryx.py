import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.db.database import init_db
from app.services.email_validator import validate_email_sync
from app.services.web_enricher import parse_html_signals


def test_email_validator_syntax_and_disposable():
    assert validate_email_sync("bad-email", check_dns=False).status == "invalid"
    assert validate_email_sync("test@mailinator.com", check_dns=False).is_disposable is True
    res = validate_email_sync("ventas@empresa.com", check_dns=False)
    assert res.syntax_valid is True
    assert res.is_role_account is True


def test_html_signal_parser():
    html = """
    <html>
      <head><script src="https://connect.facebook.net/en_US/fbevents.js"></script></head>
      <body>
        <h1>Acme Global Logistics</h1>
        <a href="https://wa.me/593991234567">WhatsApp</a>
        <a href="https://linkedin.com/company/acme-global">LinkedIn</a>
        <p>Contact us at sales@acmeglobal.com</p>
      </body>
    </html>
    """
    signals = parse_html_signals(html, "https://acmeglobal.com", "EC")
    assert signals["domain_root"] == "acmeglobal.com"
    assert signals["has_whatsapp"] is True
    assert signals["has_active_ads"] is True
    assert "Meta Pixel" in signals["tech_stack"]
    assert "linkedin" in signals["social_profiles"]


@pytest.mark.asyncio
async def test_auth_leads_optout_and_mcp_flow():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Health
        h = await client.get("/health")
        assert h.status_code == 200
        assert h.json()["service"] == "voryx"

        # 2. Register user & get API key + JWT
        reg = await client.post("/v1/auth/register", json={
            "email": "founder@voryx.io",
            "full_name": "Voryx Founder",
            "password": "securepassword123",
            "locale": "es",
        })
        assert reg.status_code in (200, 409)
        if reg.status_code == 200:
            token = reg.json()["access_token"]
            api_key = reg.json()["user"]["api_key"]
        else:
            log = await client.post("/v1/auth/login", json={
                "email": "founder@voryx.io",
                "password": "securepassword123",
            })
            assert log.status_code == 200
            token = log.json()["access_token"]
            api_key = log.json()["user"]["api_key"]

        headers = {"Authorization": f"Bearer {token}"}

        # 3. Create lead (unique email per test run so opt-out test is idempotent on Neon)
        import uuid
        test_email = f"hello+{uuid.uuid4().hex[:8]}@svcloud.example.com"
        created = await client.post("/v1/leads", headers=headers, json={
            "country_code": "US",
            "legal_name": "Silicon Valley Cloud Corp",
            "city": "San Francisco",
            "website": f"https://svcloud-{uuid.uuid4().hex[:6]}.example.com",
            "primary_email": test_email,
        })
        assert created.status_code == 200
        comp_id = created.json()["company"]["id"]

        # 4. Search lead via MCP using X-API-Key
        mcp_res = await client.post("/mcp", headers={"X-API-Key": api_key}, json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "search_b2b_leads", "arguments": {"query": "Silicon Valley", "min_icp": 0}},
        })
        assert mcp_res.status_code == 200
        assert len(mcp_res.json()["result"]["data"]) >= 1

        # 5. LOPDP / GDPR Opt-out suppresses the company from search & push
        opt = await client.post("/v1/leads/opt-out", json={
            "identifier": test_email,
            "identifier_type": "email",
            "reason": "LOPDP test",
        })
        assert opt.status_code == 200

        push = await client.post("/v1/leads/push-aikrofy", headers=headers, json={
            "company_ids": [comp_id],
        })
        assert push.status_code == 200
        assert push.json()["skipped_opt_out_count"] == 1

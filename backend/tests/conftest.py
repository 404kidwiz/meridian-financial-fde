import httpx
import pytest
from app.config import settings


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "allow_operator", True)
    monkeypatch.setattr(settings, "db_path", str(tmp_path / "test.sqlite"))


@pytest.fixture
async def client(monkeypatch):
    from app.main import app
    from app.platform_core import connector_runtime

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            base_url="http://localhost", transport=httpx.ASGITransport(app=app)
        ) as c:
            monkeypatch.setattr(connector_runtime, "client", c)
            yield c

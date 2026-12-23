"""Tests for the /settings API endpoints."""

from poliloom.models import UserSettings

# The mock_auth fixture sets user_id=12345; the endpoint stringifies it.
USER_ID = "12345"


class TestGetSettings:
    def test_requires_authentication(self, client):
        response = client.get("/settings")
        assert response.status_code == 401

    def test_returns_defaults_without_creating_row(self, client, db_session, mock_auth):
        response = client.get("/settings", headers=mock_auth)
        assert response.status_code == 200
        assert response.json() == {"tutorial_completed": False}
        assert db_session.get(UserSettings, USER_ID) is None


class TestPatchSettings:
    def test_persists_completion(self, client, db_session, mock_auth):
        response = client.patch(
            "/settings", headers=mock_auth, json={"tutorial_completed": True}
        )
        assert response.status_code == 200
        assert response.json() == {"tutorial_completed": True}
        assert db_session.get(UserSettings, USER_ID).tutorial_completed is True
        assert client.get("/settings", headers=mock_auth).json() == response.json()

    def test_updates_existing_settings_without_resetting_omitted_fields(
        self, client, db_session, mock_auth
    ):
        settings = UserSettings(user_id=USER_ID, tutorial_completed=False)
        db_session.add(settings)
        db_session.commit()
        assert settings.tutorial_completed is False

        response = client.patch(
            "/settings", headers=mock_auth, json={"tutorial_completed": True}
        )
        assert response.status_code == 200
        assert response.json() == {"tutorial_completed": True}

        response = client.patch("/settings", headers=mock_auth, json={})
        assert response.status_code == 200
        assert response.json() == {"tutorial_completed": True}

    def test_empty_patch_creates_default_row(self, client, db_session, mock_auth):
        response = client.patch("/settings", headers=mock_auth, json={})
        assert response.status_code == 200
        assert response.json() == {"tutorial_completed": False}
        assert db_session.get(UserSettings, USER_ID).tutorial_completed is False

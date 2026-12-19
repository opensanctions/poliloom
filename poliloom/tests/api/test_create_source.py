"""Tests for POST /politicians/{qid}/sources endpoint."""

from unittest.mock import AsyncMock, patch
from uuid import UUID

from poliloom.models import Source, SourceStatus


class TestCreateSource:
    """Test the POST /politicians/{qid}/sources endpoint."""

    def test_requires_authentication(self, client, sample_politician):
        response = client.post(
            f"/politicians/{sample_politician.wikidata_id}/sources",
            json={"url": "https://example.com"},
        )
        assert response.status_code == 401

    def test_not_found_for_unknown_qid(self, client, mock_auth):
        response = client.post(
            "/politicians/Q999999999/sources",
            json={"url": "https://example.com"},
            headers=mock_auth,
        )
        assert response.status_code == 404

    @patch("poliloom.api.politicians.process_sources", new_callable=AsyncMock)
    def test_creates_links_and_schedules_source(
        self, mock_process, client, mock_auth, db_session, sample_politician
    ):
        url = "https://example.com/article"
        response = client.post(
            f"/politicians/{sample_politician.wikidata_id}/sources",
            json={"url": url},
            headers=mock_auth,
        )
        assert response.status_code == 202
        data = response.json()
        assert data["url"] == url
        assert data["status"] == "processing"

        source = db_session.get(Source, UUID(data["id"]))
        assert source is not None
        assert source.url == url
        assert source.status == SourceStatus.PROCESSING
        assert source.user_id == "12345"  # from mock_auth fixture

        db_session.refresh(sample_politician)
        assert source in sample_politician.wikidata_entity.sources
        mock_process.assert_called_once_with([source.id], sample_politician.wikidata_id)

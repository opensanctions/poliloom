"""Tests for source HTML API endpoints."""

from unittest.mock import patch

import pytest

from poliloom.archiving import extract_source
from poliloom.models import Source

from ..conftest import captured_page


class TestSourcesAPI:
    """Test source API endpoints with transaction-based tests."""

    def test_source_endpoints_require_auth(self, client):
        """Test that source endpoints require authentication."""
        fake_id = "12345678-1234-1234-1234-123456789012"

        # Test .html endpoint without auth
        response = client.get(f"/sources/{fake_id}.html")
        assert response.status_code == 401

    def test_invalid_uuid_format_rejected(self, client, mock_auth):
        """Test that invalid UUID format is rejected."""
        # Test with invalid UUID (.html)
        response = client.get("/sources/invalid-uuid.html", headers=mock_auth)
        assert response.status_code == 400
        assert "Invalid source ID format" in response.json()["detail"]

    def test_nonexistent_source_returns_404(self, client, mock_auth):
        """Test that nonexistent source returns 404."""
        fake_id = "12345678-1234-1234-1234-123456789012"

        response = client.get(f"/sources/{fake_id}.html", headers=mock_auth)
        assert response.status_code == 404
        assert "Source not found" in response.json()["detail"]

    @pytest.mark.parametrize("path", [None, "example.org/missing.html"])
    def test_missing_archive_returns_404(self, client, mock_auth, sample_source, path):
        sample_source.standalone_html = path
        response = client.get(f"/sources/{sample_source.id}.html", headers=mock_auth)
        assert response.status_code == 404

    async def test_changed_page_keeps_both_review_documents(
        self, db_session, sample_politician, client, mock_auth
    ):
        url = "https://example.com/official"
        sources = []
        for name in ("First", "Second"):
            source = Source(url=url)
            db_session.add(source)
            snapshot = await captured_page(url, f"<p>{name}</p><script>hidden</script>")
            with (
                patch("poliloom.archiving.Pravda.capture", return_value=snapshot),
                patch(
                    "poliloom.archiving.extract_evidence", return_value=([], set())
                ) as extract,
            ):
                await extract_source(db_session, source, sample_politician.wikidata_id)
            (segment,) = extract.await_args.args[0]
            assert segment.text == name
            sources.append((source.id, name))

        for source_id, name in sources:
            response = client.get(f"/sources/{source_id}.html", headers=mock_auth)
            assert response.status_code == 200
            assert response.headers["content-type"] == "text/html; charset=utf-8"
            assert f"<p>{name}</p>" in response.text
            assert "<script>" not in response.text

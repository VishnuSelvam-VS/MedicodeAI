"""
Tests for Supabase Integration in MediCodeAI
Verifies:
1. SupabaseManager configuration detection and graceful fallback
2. Health check endpoint structure and database connectivity
3. Storage upload failure handling when unconfigured
4. DocumentDB model storage_path field
5. FastAPI /api/v1/supabase/status endpoint
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from integrations.supabase_client import SupabaseManager, supabase_manager
from db.database import SessionLocal, DocumentDB


def test_supabase_manager_instance():
    """Verify SupabaseManager singleton initializes properly."""
    assert supabase_manager is not None
    assert isinstance(supabase_manager, SupabaseManager)


def test_supabase_health_check_structure():
    """Verify check_health returns the required diagnostic contract."""
    health = supabase_manager.check_health()
    assert "status" in health
    assert "database" in health
    assert "supabase_cloud" in health
    assert "timestamp" in health

    # Database check
    db_info = health["database"]
    assert "configured" in db_info
    assert "engine_dialect" in db_info
    assert "connected" in db_info
    assert db_info["connected"] is True  # SQLite fallback or Postgres must be connected

    # Cloud check
    sb_info = health["supabase_cloud"]
    assert "sdk_installed" in sb_info
    assert sb_info["sdk_installed"] is True
    assert "storage_bucket" in sb_info


def test_supabase_status_endpoint():
    """Verify GET /api/v1/supabase/status returns 200 with diagnostics."""
    client = TestClient(app)
    response = client.get("/api/v1/supabase/status")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("ready", "degraded")
    assert "database" in data
    assert data["database"]["connected"] is True
    assert "supabase_cloud" in data


def test_api_health_includes_supabase():
    """Verify GET /api/health includes database and supabase diagnostic summary."""
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert "database" in data
    assert "supabase" in data
    assert "engine" in data["database"]
    assert "connected" in data["database"]


def test_storage_upload_unconfigured_graceful():
    """Verify that uploading without active credentials fails gracefully without raising exceptions."""
    # Create isolated unconfigured manager
    unconfigured_mgr = SupabaseManager()
    unconfigured_mgr.url = ""
    unconfigured_mgr.active_key = ""
    unconfigured_mgr._client = None

    result = unconfigured_mgr.upload_document(
        file_bytes=b"sample clinical content",
        filename="test.txt",
        document_id="DOC_TEST_01"
    )
    assert result["success"] is False
    assert "not configured" in result["error"].lower()
    assert result["storage_path"] is None


def test_document_db_storage_path_column():
    """Verify DocumentDB supports storing storage_path for Supabase bucket references."""
    db = SessionLocal()
    try:
        test_doc = DocumentDB(
            id="DOC_SUPABASE_TEST_999",
            filename="sample.pdf",
            storage_path="DOC_SUPABASE_TEST_999/sample.pdf",
            ocr_text="Patient presents with hypertension.",
            ocr_confidence=0.98
        )
        db.merge(test_doc)
        db.commit()

        retrieved = db.query(DocumentDB).filter(DocumentDB.id == "DOC_SUPABASE_TEST_999").first()
        assert retrieved is not None
        assert retrieved.storage_path == "DOC_SUPABASE_TEST_999/sample.pdf"

        # Cleanup
        db.delete(retrieved)
        db.commit()
    finally:
        db.close()

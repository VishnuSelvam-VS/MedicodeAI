"""
Supabase Integration Client for MediCodeAI
Provides unified access to:
1. Supabase PostgreSQL via SQLAlchemy (managed in db/database.py)
2. Supabase Storage for secure medical document uploads (PDF, images, text)
3. Supabase Auth & Service diagnostics
4. Health check and connectivity verification
"""

import os
import io
import mimetypes
import datetime
from typing import Optional, Dict, Any, Tuple
from dotenv import load_dotenv

# Ensure .env is loaded
load_dotenv()

try:
    from supabase import create_client, Client
    SUPABASE_SDK_AVAILABLE = True
except ImportError:
    create_client = None
    Client = Any  # type: ignore
    SUPABASE_SDK_AVAILABLE = False


class SupabaseManager:
    """
    Singleton manager for Supabase services:
    - Document storage bucket operations
    - Storage signed URLs for HIPAA/PHI compliance
    - Health & diagnostic reporting
    """

    _instance: Optional["SupabaseManager"] = None
    _client: Optional[Any] = None

    def __init__(self):
        self.url: str = os.environ.get("SUPABASE_URL", "").strip()
        self.service_role_key: str = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        self.anon_key: str = os.environ.get("SUPABASE_ANON_KEY", "").strip()
        self.bucket_name: str = os.environ.get("SUPABASE_STORAGE_BUCKET", "medical-documents").strip()
        
        # Primary key prefers service role for server-side management, falls back to anon
        self.active_key: str = self.service_role_key or self.anon_key or os.environ.get("SUPABASE_KEY", "").strip()
        self._init_client()

    @classmethod
    def get_instance(cls) -> "SupabaseManager":
        if cls._instance is None:
            cls._instance = SupabaseManager()
        return cls._instance

    def _init_client(self):
        """Initializes the supabase-py client if configuration is present."""
        clean_url = self.url.rstrip("/")
        if clean_url.endswith("/rest/v1"):
            clean_url = clean_url[:-8].rstrip("/")

        if not SUPABASE_SDK_AVAILABLE or not clean_url or not self.active_key:
            self._client = None
            return

        try:
            self._client = create_client(clean_url, self.active_key)
        except Exception as e:
            print(f"[Supabase] Warning: Failed to initialize Supabase client: {e}")
            self._client = None

    def reload_config(self):
        """Reload configuration from environment (useful when .env is updated)."""
        load_dotenv(override=True)
        self.url = os.environ.get("SUPABASE_URL", "").strip()
        self.service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        self.anon_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
        self.bucket_name = os.environ.get("SUPABASE_STORAGE_BUCKET", "medical-documents").strip()
        self.active_key = self.service_role_key or self.anon_key or os.environ.get("SUPABASE_KEY", "").strip()
        self._init_client()

    @property
    def is_configured(self) -> bool:
        """Returns True if minimum required Supabase configuration is present."""
        return bool(self.url and self.active_key and SUPABASE_SDK_AVAILABLE)

    @property
    def client(self) -> Optional[Any]:
        if self._client is None and self.is_configured:
            self._init_client()
        return self._client

    def ensure_bucket_exists(self, bucket_name: Optional[str] = None) -> bool:
        """
        Verifies if the designated storage bucket exists.
        Attempts creation if it does not exist (requires service role key).
        """
        if not self.client:
            return False

        target_bucket = bucket_name or self.bucket_name
        try:
            # Check if bucket is in list
            buckets = self.client.storage.list_buckets()
            existing = [b.name for b in buckets if hasattr(b, "name")]
            if target_bucket in existing:
                return True

            # If not existing, try creating a private bucket for secure medical documents
            self.client.storage.create_bucket(
                target_bucket,
                options={"public": False, "file_size_limit": 52428800} # 50MB
            )
            return True
        except Exception as e:
            # Creation may fail if using anon key without admin rights; check if it still responds
            print(f"[Supabase Storage] Notice: bucket check/create info: {e}")
            return False

    def upload_document(
        self,
        file_bytes: bytes,
        filename: str,
        content_type: Optional[str] = None,
        document_id: Optional[str] = None,
        bucket_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Uploads a medical document to Supabase Storage.
        Returns a dict containing upload status, storage path, and signed URL.
        """
        if not self.is_configured or not self.client:
            return {
                "success": False,
                "error": "Supabase client not configured. Set SUPABASE_URL and SUPABASE_KEY in .env.",
                "storage_path": None,
                "signed_url": None
            }

        target_bucket = bucket_name or self.bucket_name
        mime_type = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"

        # Construct path: doc_id/filename or YYYYMMDD/filename
        timestamp = datetime.datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        safe_doc_id = (document_id or f"DOC_{timestamp}").replace("/", "_").replace("\\", "_")
        clean_name = os.path.basename(filename)
        storage_path = f"{safe_doc_id}/{clean_name}"

        try:
            # Upload to Supabase Storage (with upsert=True)
            res = self.client.storage.from_(target_bucket).upload(
                path=storage_path,
                file=file_bytes,
                file_options={"content-type": mime_type, "upsert": "true"}
            )

            # Generate temporary signed URL (valid for 1 hour)
            signed_url = self.get_signed_url(storage_path, expires_in=3600, bucket_name=target_bucket)

            return {
                "success": True,
                "bucket": target_bucket,
                "storage_path": storage_path,
                "content_type": mime_type,
                "file_size": len(file_bytes),
                "signed_url": signed_url,
                "error": None
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "bucket": target_bucket,
                "storage_path": storage_path,
                "signed_url": None
            }

    def get_signed_url(
        self,
        storage_path: str,
        expires_in: int = 3600,
        bucket_name: Optional[str] = None
    ) -> Optional[str]:
        """Generates a secure, temporary signed download URL for PHI documents."""
        if not self.is_configured or not self.client:
            return None

        target_bucket = bucket_name or self.bucket_name
        try:
            result = self.client.storage.from_(target_bucket).create_signed_url(
                path=storage_path,
                expires_in=expires_in
            )
            if isinstance(result, dict) and "signedURL" in result:
                return result["signedURL"]
            elif hasattr(result, "signed_url"):
                return result.signed_url
            elif isinstance(result, dict) and "signedUrl" in result:
                return result["signedUrl"]
            return str(result)
        except Exception as e:
            print(f"[Supabase Storage] Failed to get signed URL for {storage_path}: {e}")
            return None

    def check_health(self) -> Dict[str, Any]:
        """
        Runs comprehensive diagnostic checks on:
        1. PostgreSQL Database connectivity via SQLAlchemy
        2. Supabase Cloud API & SDK connectivity
        3. Storage Bucket availability
        """
        from db.database import engine, DATABASE_URL

        # 1. Database Check
        db_status: Dict[str, Any] = {
            "configured": bool(DATABASE_URL),
            "engine_dialect": engine.dialect.name,
            "connected": False,
            "is_postgres": engine.dialect.name == "postgresql",
            "error": None
        }

        try:
            from sqlalchemy import text
            with engine.connect() as conn:
                res = conn.execute(text("SELECT 1"))
                row = res.fetchone()
                if row and row[0] == 1:
                    db_status["connected"] = True
        except Exception as e:
            db_status["error"] = str(e)

        # 2. Supabase API & Storage Check
        supabase_status: Dict[str, Any] = {
            "sdk_installed": SUPABASE_SDK_AVAILABLE,
            "configured": self.is_configured,
            "url_set": bool(self.url),
            "key_type": "service_role" if self.service_role_key else ("anon" if self.anon_key else "none"),
            "storage_bucket": self.bucket_name,
            "storage_reachable": False,
            "error": None
        }

        if self.is_configured and self.client:
            try:
                buckets = self.client.storage.list_buckets()
                bucket_names = [b.name for b in buckets if hasattr(b, "name")]
                supabase_status["storage_reachable"] = True
                supabase_status["available_buckets"] = bucket_names
                supabase_status["target_bucket_found"] = self.bucket_name in bucket_names
            except Exception as e:
                supabase_status["error"] = str(e)

        # Overall Status
        overall_ready = db_status["connected"] and (
            not self.is_configured or supabase_status["storage_reachable"]
        )

        return {
            "status": "ready" if overall_ready else "degraded",
            "timestamp": datetime.datetime.utcnow().isoformat(),
            "database": db_status,
            "supabase_cloud": supabase_status
        }


# Global accessor
supabase_manager = SupabaseManager.get_instance()

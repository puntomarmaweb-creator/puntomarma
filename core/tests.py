from io import BytesIO
from unittest.mock import patch

from django.test import SimpleTestCase

from config.settings import parse_database_url
from core.storage import CloudinaryMediaStorage


class NeonAndCloudinaryConfigTests(SimpleTestCase):
    def test_parse_neon_database_url_preserves_ssl_and_health_checks(self):
        neon_url = (
            "postgresql://neondb_owner:S3cr3t%21@"
            "ep-calm-lotus-pooler.us-east-2.aws.neon.tech:5432/neondb"
            "?sslmode=require&channel_binding=require"
        )
        cfg = parse_database_url(neon_url)
        self.assertEqual(cfg["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(cfg["NAME"], "neondb")
        self.assertEqual(cfg["USER"], "neondb_owner")
        self.assertEqual(cfg["PASSWORD"], "S3cr3t!")
        self.assertEqual(cfg["HOST"], "ep-calm-lotus-pooler.us-east-2.aws.neon.tech")
        self.assertEqual(cfg["PORT"], "5432")
        self.assertTrue(cfg["CONN_HEALTH_CHECKS"])
        self.assertEqual(
            cfg["OPTIONS"],
            {"sslmode": "require", "channel_binding": "require"},
        )

    @patch("core.storage.cloudinary.utils.cloudinary_url")
    @patch("core.storage.cloudinary.uploader.upload")
    def test_cloudinary_media_storage_uploads_and_builds_https_url(self, mock_upload, mock_url):
        mock_upload.return_value = {
            "public_id": "puntomarma/blog/covers/ayurveda-01_x9k2",
            "format": "jpg",
        }
        mock_url.return_value = (
            "https://res.cloudinary.com/demo/image/upload/puntomarma/blog/covers/ayurveda-01_x9k2.jpg",
            {},
        )

        storage = CloudinaryMediaStorage()
        saved_name = storage._save("blog/covers/ayurveda-01.jpg", BytesIO(b"fake-img"))

        self.assertEqual(saved_name, "puntomarma/blog/covers/ayurveda-01_x9k2.jpg")
        mock_upload.assert_called_once()
        kwargs = mock_upload.call_args.kwargs
        self.assertEqual(kwargs["folder"], "puntomarma/blog/covers")
        self.assertEqual(kwargs["public_id"], "ayurveda-01")

        public_url = storage.url(saved_name)
        self.assertTrue(public_url.startswith("https://res.cloudinary.com/"))

"""
Storage nativo compatible con Django 5.2 (`STORAGES["default"]`) para Cloudinary.

Se activa automáticamente cuando se configura `CLOUDINARY_URL` (o `CLOUDINARY_CLOUD_NAME`,
`CLOUDINARY_API_KEY` y `CLOUDINARY_API_SECRET`) en las variables de entorno.
Sirve tanto para `ImageField` (portadas de blog, productos, servicios) como para
imágenes subidas desde el editor visual del blog (`default_storage.save`).
"""
import os
from pathlib import PurePosixPath

import cloudinary
import cloudinary.uploader
import cloudinary.utils
from django.conf import settings
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class CloudinaryMediaStorage(Storage):
    def __init__(self):
        cloud_name = getattr(settings, "CLOUDINARY_CLOUD_NAME", "") or os.environ.get("CLOUDINARY_CLOUD_NAME", "")
        api_key = getattr(settings, "CLOUDINARY_API_KEY", "") or os.environ.get("CLOUDINARY_API_KEY", "")
        api_secret = getattr(settings, "CLOUDINARY_API_SECRET", "") or os.environ.get("CLOUDINARY_API_SECRET", "")

        if cloud_name and api_key and api_secret:
            cloudinary.config(
                cloud_name=cloud_name,
                api_key=api_key,
                api_secret=api_secret,
                secure=True,
            )
        else:
            # Si se usa CLOUDINARY_URL=cloudinary://key:secret@cloud_name, el SDK la lee automáticamente
            cloudinary.config(secure=True)

        self.base_folder = (
            getattr(settings, "CLOUDINARY_FOLDER", "") or os.environ.get("CLOUDINARY_FOLDER", "puntomarma")
        ).strip("/")

    def _build_public_id_prefix(self, name: str) -> tuple[str, str]:
        posix_path = PurePosixPath(name.replace("\\", "/").lstrip("/"))
        folder_parts = [p for p in [self.base_folder, str(posix_path.parent)] if p and p != "."]
        folder = "/".join(folder_parts)
        stem = posix_path.stem or "imagen"
        return folder, stem

    def _save(self, name: str, content) -> str:
        if hasattr(content, "seek"):
            content.seek(0)
        folder, stem = self._build_public_id_prefix(name)
        upload_kwargs = {
            "public_id": stem,
            "resource_type": "image",
            "unique_filename": True,
            "overwrite": False,
        }
        if folder:
            upload_kwargs["folder"] = folder

        result = cloudinary.uploader.upload(content, **upload_kwargs)
        public_id = result["public_id"]
        fmt = result.get("format")
        return f"{public_id}.{fmt}" if fmt and not public_id.endswith(f".{fmt}") else public_id

    def exists(self, name: str) -> bool:
        return False

    def url(self, name: str) -> str:
        if not name:
            return ""
        if name.startswith(("http://", "https://")):
            return name
        url, _ = cloudinary.utils.cloudinary_url(name, secure=True, resource_type="image")
        return url

    def delete(self, name: str) -> None:
        if not name:
            return
        public_id = str(PurePosixPath(name).with_suffix(""))
        try:
            cloudinary.uploader.destroy(public_id, invalidate=True, resource_type="image")
        except Exception:
            pass

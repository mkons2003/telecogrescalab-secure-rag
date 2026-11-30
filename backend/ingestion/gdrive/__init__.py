"""Google Drive connector: authenticate, discover, and export documents."""

from ingestion.gdrive.auth import authenticated_user, build_drive_service
from ingestion.gdrive.client import FolderNotFoundError, GDriveClient, SkippedFile
from ingestion.gdrive.filters import BLUE_SECTION_FOLDERS
from ingestion.gdrive.models import DownloadedFile, DriveFile, DriveFolder

__all__ = [
    "BLUE_SECTION_FOLDERS",
    "DownloadedFile",
    "DriveFile",
    "DriveFolder",
    "FolderNotFoundError",
    "GDriveClient",
    "SkippedFile",
    "authenticated_user",
    "build_drive_service",
]

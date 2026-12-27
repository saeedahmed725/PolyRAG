"""Document upload, status, retry, and deletion routes."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    enforce_rate_limit,
    get_app_settings,
    get_current_user,
    get_owned_document,
    get_owned_workspace,
    get_session,
)
from app.core.config import Settings
from app.core.helpers import (
    DEFAULT_DOWNLOAD_NAME,
    canonical_extension,
    file_name_from_url,
    is_http_url,
)
from app.ingestion.parsers.errors import (
    BlockedURL,
    FetchError,
    FetchTimeout,
    InvalidURL,
    UnsupportedInputType,
)
from app.ingestion.parsers.guards import validate_url
from app.ingestion.parsers.registry import detect_file_type_for_local
from app.models import Document, DocumentStatus, ProcessingStage, User
from app.schemas import DocumentResponse, DocumentStatusResponse, DocumentUrlCreate

router = APIRouter(prefix="/documents", tags=["documents"])

_READ_CHUNK_SIZE = 1024 * 1024  # 1 MiB


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    request: Request,
    workspace_id: Annotated[uuid.UUID, Form()],
    file: Annotated[UploadFile, File()],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Document:
    await enforce_rate_limit(
        request.app.state.redis,
        key=f"ratelimit:upload:{current_user.id}",
        limit=settings.rate_limit_upload_per_minute,
        enabled=settings.rate_limit_enabled,
    )
    workspace = await get_owned_workspace(workspace_id, current_user, session)

    original_name = Path(file.filename or "upload").name
    try:
        file_type = detect_file_type_for_local(Path(original_name), settings.allowed_extensions)
    except UnsupportedInputType as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_path = upload_dir / f"{uuid.uuid4()}{canonical_extension(file_type)}"

    hasher = hashlib.sha256()
    total_bytes = 0
    try:
        with stored_path.open("wb") as out:
            while chunk := await file.read(_READ_CHUNK_SIZE):
                total_bytes += len(chunk)
                if total_bytes > settings.max_file_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds max allowed size ({settings.max_file_bytes} bytes)",
                    )
                hasher.update(chunk)
                out.write(chunk)
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise

    if total_bytes == 0:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")

    doc = Document(
        workspace_id=workspace.id,
        file_name=original_name,
        file_type=file_type,
        file_path=str(stored_path),
        file_size=total_bytes,
        content_hash=hasher.hexdigest(),
        status=DocumentStatus.PENDING.value,
        processing_stage=ProcessingStage.QUEUED.value,
    )
    session.add(doc)
    await session.commit()
    await session.refresh(doc)

    arq_pool = request.app.state.arq_pool
    if arq_pool is not None:
        await arq_pool.enqueue_job("ingest_document_task", str(doc.id))
    return doc


@router.post("/url", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document_url(
    payload: DocumentUrlCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Document:
    await enforce_rate_limit(
        request.app.state.redis,
        key=f"ratelimit:upload:{current_user.id}",
        limit=settings.rate_limit_upload_per_minute,
        enabled=settings.rate_limit_enabled,
    )
    workspace = await get_owned_workspace(payload.workspace_id, current_user, session)

    clean_url = payload.url.strip()
    try:
        await asyncio.to_thread(validate_url, clean_url, settings)
    except (InvalidURL, BlockedURL, FetchError, FetchTimeout) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    initial_name = file_name_from_url(clean_url)
    if initial_name == DEFAULT_DOWNLOAD_NAME:
        initial_name = urlsplit(clean_url).netloc or clean_url
    initial_name = initial_name[:512]

    doc = Document(
        workspace_id=workspace.id,
        file_name=initial_name,
        file_type="url",
        file_path=clean_url,
        file_size=0,
        content_hash=hashlib.sha256(clean_url.encode("utf-8")).hexdigest(),
        status=DocumentStatus.PENDING.value,
        processing_stage=ProcessingStage.QUEUED.value,
    )
    session.add(doc)
    await session.commit()
    await session.refresh(doc)

    arq_pool = request.app.state.arq_pool
    if arq_pool is not None:
        await arq_pool.enqueue_job("ingest_document_task", str(doc.id))
    return doc


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[Document]:
    workspace = await get_owned_workspace(workspace_id, current_user, session)
    stmt = (
        select(Document)
        .where(Document.workspace_id == workspace.id)
        .order_by(Document.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Document:
    return await get_owned_document(document_id, current_user, session)


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Document:
    return await get_owned_document(document_id, current_user, session)


@router.post("/{document_id}/retry", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def retry_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Document:
    doc = await get_owned_document(document_id, current_user, session)
    if doc.status not in {DocumentStatus.FAILED.value, DocumentStatus.NEEDS_OCR.value}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot retry document with status '{doc.status}'",
        )
    doc.status = DocumentStatus.PENDING.value
    doc.processing_stage = ProcessingStage.QUEUED.value
    doc.error_message = None
    await session.commit()
    await session.refresh(doc)

    arq_pool = request.app.state.arq_pool
    if arq_pool is not None:
        await arq_pool.enqueue_job("ingest_document_task", str(doc.id))
    return doc


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    doc = await get_owned_document(document_id, current_user, session)
    await request.app.state.qdrant_manager.delete_document_chunks(
        str(doc.id),
        workspace_id=str(doc.workspace_id),
    )
    if not is_http_url(doc.file_path):
        Path(doc.file_path).unlink(missing_ok=True)
    await session.delete(doc)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

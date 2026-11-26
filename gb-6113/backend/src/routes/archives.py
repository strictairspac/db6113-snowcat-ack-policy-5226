from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from src.config.resources import engine
from src.controllers.access import identity, operator
from src.controllers.workbench import archive_case as archive_case_controller
from src.models.archives import archives as archives_table
from src.schemas.archives import ArchiveEntry
from src.services import archives

router = APIRouter(tags=["Archives"])


class ArchiveRequest(BaseModel):
    case_id: int | None = None
    id: int | None = None


@router.get("/archives", response_model=list[ArchiveEntry], dependencies=[Depends(identity)])
def list_archives(verify: bool = Query(default=False)):
    with engine.connect() as db:
        return archives.list_entries(db, verify=verify)


@router.post("/archives", response_model=ArchiveEntry)
def create_archive(body: ArchiveRequest, user=Depends(operator)):
    case_id = body.case_id or body.id
    if case_id is None:
        from fastapi import HTTPException
        raise HTTPException(422, "case_id 不能为空")
    return archive_case_controller(case_id, user)


@router.post("/archive", response_model=ArchiveEntry)
def create_singular_archive(body: ArchiveRequest, user=Depends(operator)):
    return create_archive(body, user)


@router.get("/archives/{archive_id}", response_model=ArchiveEntry, dependencies=[Depends(identity)])
def archive_detail(archive_id: int, verify: bool = Query(default=True)):
    with engine.connect() as db:
        row = db.execute(
            archives_table.select().where(archives_table.c.id == archive_id)
        ).mappings().first()
        if row is None:
            from fastapi import HTTPException
            raise HTTPException(404, "归档条目不存在")
        return archives.serialize(row, verify=verify)


@router.post("/archives/cases/{case_id}", response_model=ArchiveEntry)
def archive_by_case_path(case_id: int, user=Depends(operator)):
    return archive_case_controller(case_id, user)


@router.post("/archives/{case_id}", response_model=ArchiveEntry)
def archive_by_id(case_id: int, user=Depends(operator)):
    return archive_case_controller(case_id, user)


@router.get("/archive/{case_id}", response_model=ArchiveEntry, dependencies=[Depends(identity)])
def singular_archive_detail(case_id: int):
    with engine.connect() as db:
        entry = archives.get_for_case(db, case_id)
        if entry is None:
            from fastapi import HTTPException
            raise HTTPException(404, "归档条目不存在")
        return entry


@router.post("/archive/{case_id}", response_model=ArchiveEntry)
def singular_archive_case(case_id: int, user=Depends(operator)):
    return archive_case_controller(case_id, user)

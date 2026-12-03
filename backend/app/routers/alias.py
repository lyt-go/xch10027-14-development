"""站点别名导入与历史水样补登记专用接口。

通用资源路由仍负责两个新模块的列表/登记/动作，本路由补充：
- 别名批量导入（幂等去重、重叠冲突回算）；
- 历史水样归属回执查询（按原始采样时刻匹配有效期）；
- 正式补登记提交（提交前强制校验回执，重复提交沿用原申请）。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services import service_for
from app.services.station_alias import StationAliasService
from app.services.water_sample_archive import WaterSampleArchiveService

router = APIRouter(prefix="/api", tags=["别名与历史水样"])


class AliasImportPayload(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    batch: str | None = None


class ReceiptQuery(BaseModel):
    ship_name: str
    sampled_on: str
    manual_station: str | None = None
    manual_evidence: str | None = None


class ReregisterPayload(BaseModel):
    remark: str | None = None


def alias_service() -> StationAliasService:
    service = service_for("station_alias")
    if service is None:
        raise HTTPException(status_code=404, detail="站点别名模块未注册")
    return service  # type: ignore[return-value]


def archive_service() -> WaterSampleArchiveService:
    service = service_for("water_sample_archive")
    if service is None:
        raise HTTPException(status_code=404, detail="历史水样模块未注册")
    return service  # type: ignore[return-value]


@router.post("/station_alias/import")
def import_aliases(payload: AliasImportPayload) -> dict[str, Any]:
    """批量导入带有效期的船用名别名；同一业务键重复导入不复制归属。"""
    result = alias_service().import_rows(payload.rows, batch=payload.batch)
    result["ok"] = result["invalid"] == 0
    return result


@router.get("/station_alias/export")
def export_aliases() -> StreamingResponse:
    service = alias_service()
    rows = service.list_entries(page=1, size=1_000_000)[0]
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(service.LIST_FIELDS)
    for row in rows:
        writer.writerow([row.get(field, "") for field in service.LIST_FIELDS])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="station_alias.csv"'},
    )


@router.post("/station_alias/resolve")
def resolve_alias(payload: ReceiptQuery) -> dict[str, Any]:
    """不依赖具体水样单，按船用名+原始采样时刻直接试算历史归属回执。"""
    return alias_service().resolve_attribution(
        ship_name=payload.ship_name,
        sampled_on=payload.sampled_on,
        manual_station=payload.manual_station,
        manual_evidence=payload.manual_evidence,
    )


@router.get("/water_sample_archive/{entry_id}/receipt")
def sample_receipt(entry_id: int) -> dict[str, Any]:
    """重新打开历史样本详情页时回查归属回执（原签与导入行理由都在其中）。"""
    service = archive_service()
    receipt = service.attribution_receipt(entry_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"历史水样 {entry_id} 不存在或已归档")
    entry = service.get_entry(entry_id)
    return {"ok": True, "entry": entry, "receipt": receipt}


@router.post("/water_sample_archive/{entry_id}/reregister")
def reregister_sample(entry_id: int, payload: ReregisterPayload) -> dict[str, Any]:
    """正式补登记：提交前校验历史水样归属回执；重复提交沿用原申请不另建水样。"""
    service = archive_service()
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"历史水样 {entry_id} 不存在或已归档")

    already_done = entry.get("status") == "已补登记"
    receipt = entry.get("归属回执") or service.attribution_receipt(entry_id)
    if receipt is None or not receipt.get("生效站号"):
        return {"ok": False, "message": "未取得历史水样归属回执，补登记请求被驳回", "entry": entry}
    if receipt.get("归属冲突"):
        return {
            "ok": False,
            "message": (
                "归属冲突未解除，须先由 "
                f"{'、'.join(receipt.get('待核实站号', []))} 两站核实取样单"
            ),
            "entry": entry, "receipt": receipt,
        }

    updated, message = service.run_action(entry_id, "正式补登记")
    return {
        "ok": updated is not None,
        "message": message,
        "entry": updated,
        "receipt": (updated or {}).get("归属回执", receipt),
        "resumed": already_done,
    }

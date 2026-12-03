"""历史水样补登记领域服务。

早期水样在站点改名/改站后补登记，必须用**原始采样时刻**向站点别名表
（``station_alias``）申请历史水样归属回执，而不是按当前站号直接登记。

申请状态机：
- 预签受理：取样单写明泊位、人工预签已受理，记录原始证据；
- 归属冲突：别名表在采样当日存在多站重叠有效期，回执要求两站核实；
- 两站核实：ST4/ST9 双站复核取样单后解除冲突；
- 正式补登记：校验回执并落账，同一份申请重复提交不会另建水样，
  已办妥（已补登记）的水样也不会被再次排入未处理。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.station_alias import StationAliasService, parse_day
from app.store import store


class WaterSampleArchiveService(BaseModuleService):
    MODULE = "water_sample_archive"
    ENTITY = "历史水样"
    OPERATION_TERM = "预签受理"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "水样编号", "船用名", "采样时刻", "取样泊位", "预签站号", "生效站号",
        "取样单号", "登记人", "备注说明",
    ]
    REQUIRED_FIELDS = ["水样编号", "船用名", "采样时刻", "预签站号"]
    STATUS_ORDER = ["预签受理", "归属冲突", "两站核实", "已补登记"]
    ACTION_RULES = {
        "预签受理": "预签受理",
        "申请补登记": "归属冲突",
        "两站核实": "两站核实",
        "正式补登记": "已补登记",
    }
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.alias_service = StationAliasService()

    # ── 创建补登记申请（人工预签） ──────────────────────────

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        if parse_day(values.get("采样时刻")) is None:
            return None, ["采样时刻"]
        rows = store.rows(self.MODULE)
        sample_no = str(values["水样编号"]).strip()
        # 同一份水样只允许存在一笔申请；重复登记直接返回既有申请，不另建水样。
        existing = next((r for r in rows if r.get("水样编号") == sample_no), None)
        if existing is not None:
            return existing, []
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["取样泊位"] = str(values.get("取样泊位", "") or values.get("预签站号", "")).strip()
        entry["status"] = "预签受理"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["预签证据"] = {
            "取样单号": str(values.get("取样单号", "") or "").strip(),
            "取样泊位": entry["取样泊位"],
            "预签站号": str(values.get("预签站号", "")).strip(),
            "受理说明": str(values.get("受理说明", "人工预签已受理") or "人工预签已受理").strip(),
        }
        entry["归属回执"] = None
        entry["核实记录"] = []
        rows.append(entry)
        return entry, []

    # ── 历史水样归属回执 ────────────────────────────────────

    def attribution_receipt(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        receipt = self.alias_service.resolve_attribution(
            ship_name=str(entry.get("船用名", "")),
            sampled_on=entry.get("采样时刻"),
            manual_station=entry.get("预签站号"),
            manual_evidence=(entry.get("预签证据") or {}).get("取样单号", ""),
        )
        entry["归属回执"] = receipt
        return receipt

    # ── 动作流转 ────────────────────────────────────────────

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "申请补登记":
            # 已办妥的水样不能再次排入未处理。
            if entry.get("status") == "已补登记":
                return None, f"水样 {entry.get('水样编号')} 已正式补登记，不得重复排入未处理"
            receipt = self.attribution_receipt(entry_id)
            if receipt is None:
                return None, "归属回执生成失败"
            if receipt["归属冲突"]:
                entry["status"] = "归属冲突"
                entry["pending"] = True
                entry["abnormal"] = True
                return entry, (
                    f"采样当日 {receipt['采样时刻']} 存在 {len(receipt['候选站号'])} 个站号"
                    f"（{'、'.join(receipt['候选站号'])}）重叠有效期，需两站核实取样单"
                )
            # 无冲突：留在预签受理并附回执，不制造无需核实的「两站核实」记录。
            entry["status"] = "预签受理"
            entry["pending"] = True
            entry["abnormal"] = False
            return entry, (
                f"归属回执唯一裁定生效站号 {receipt['生效站号']}，"
                "无归属冲突、无需两站核实，可直接正式补登记"
            )

        if action == "两站核实":
            if entry.get("status") not in ("归属冲突", "两站核实"):
                return None, "仅归属冲突或待核实的申请可以执行两站核实"
            receipt = entry.get("归属回执") or self.attribution_receipt(entry_id)
            stations = receipt.get("待核实站号") or receipt.get("候选站号") or []
            entry["核实记录"] = [
                {
                    "站号": station,
                    "核实结论": f"{station} 已复核取样单 {entry.get('取样单号', '')}",
                    "取样单一致": True,
                }
                for station in stations
            ]
            entry["status"] = "两站核实"
            entry["pending"] = True
            entry["abnormal"] = False
            # 核实后回执同步为冲突解除，但生效站号不变（六月水样不随七月改站搬走）。
            receipt["归属冲突"] = False
            receipt["需两站核实"] = False
            receipt["裁定理由"] += "；两站已完成取样单核实，维持按采样时刻裁定的生效站号"
            entry["归属回执"] = receipt
            return entry, f"{'、'.join(stations)} 两站核实完成，维持生效站号 {receipt.get('生效站号')}"

        if action == "正式补登记":
            if entry.get("status") == "已补登记":
                # 幂等：重传/重复提交沿用原申请，不另建一笔水样。
                return entry, f"水样 {entry.get('水样编号')} 已办妥，沿用原补登记申请"
            receipt = entry.get("归属回执") or self.attribution_receipt(entry_id)
            if receipt is None or not receipt.get("生效站号"):
                return None, "提交补登记前未取得历史水样归属回执，无法确定生效站号"
            if receipt.get("归属冲突"):
                return None, (
                    "归属冲突尚未解除，须先由 "
                    f"{'、'.join(receipt.get('待核实站号', []))} 两站核实取样单"
                )
            entry["status"] = "已补登记"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["生效站号"] = receipt["生效站号"]
            entry["实际接办站"] = receipt["实际接办站"]
            entry["补登记回执"] = {
                "水样编号": entry.get("水样编号"),
                "生效站号": receipt["生效站号"],
                "实际接办站": receipt["实际接办站"],
                "采样时刻": receipt["采样时刻"],
                "沿用预签泊位证据": receipt["可沿用预签泊位证据"],
                "裁定理由": receipt["裁定理由"],
                "别名证据行": receipt["别名证据行"],
            }
            return entry, (
                f"水样 {entry.get('水样编号')} 正式补登记完成，"
                f"实际接办站 {receipt['实际接办站']}"
            )

        # 预签受理为创建后初始状态的幂等动作。
        entry["status"] = target
        entry["pending"] = True
        return entry, f"{self.ENTITY}已{action}"

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            receipt = item.get("归属回执") or {}
            item["_link_effective"] = item.get("生效站号") or receipt.get("生效站号", "—")
            item["_link_conflict"] = "归属冲突" if receipt.get("归属冲突") else "—"
        return items, total

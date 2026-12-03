"""站点别名（船用名）领域服务。

别名表记录调查船日志里使用的旧名/船用名在某段有效期内实际对应的监测站号。
同一条别名行由业务键 ``船用名 + 站号 + 生效起始 + 生效截止`` 唯一标识，
重复导入同一行只做幂等确认，不会复制出第二段别名归属。

归属解析的核心规则：
- 用**原始采样时刻**落入哪个有效期来决定站号，后导入的新有效期不能改写历史；
- 同一船用名在采样当日存在两段互相重叠的有效期（两个站都有复核资格）时，
  回执标记归属冲突，要求两站核实，但仍只给出一个按规则裁定的生效站号；
- 任何一次解析都把原签材料与导入别名行的理由一并带回，支持回查。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def parse_day(value: Any) -> date | None:
    """宽容解析 YYYY-MM-DD（含时间串），无法解析时返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    head = text[:10]
    try:
        return date.fromisoformat(head)
    except ValueError:
        return None


def alias_key(row: dict[str, Any]) -> tuple:
    """别名行业务键：同一船用名/站号/有效期视为同一行，导入幂等靠它判重。"""
    return (
        str(row.get("船用名", "")).strip(),
        str(row.get("站号", "")).strip(),
        str(row.get("生效起始", "")).strip(),
        str(row.get("生效截止", "")).strip(),
    )


class StationAliasService(BaseModuleService):
    MODULE = "station_alias"
    ENTITY = "站点别名"
    OPERATION_TERM = "导入别名"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "船用名", "站号", "生效起始", "生效截止", "来源材料", "值班站", "导入批次", "备注说明",
    ]
    REQUIRED_FIELDS = ["船用名", "站号", "生效起始", "生效截止"]
    STATUS_ORDER = ["待生效", "生效中", "已失效", "归属冲突"]
    ACTION_RULES = {"确认生效": "生效中", "标记失效": "已失效", "标记冲突": "归属冲突"}
    NEGATIVE_ACTIONS = ["标记冲突"]

    # ── 导入 ────────────────────────────────────────────────

    def import_rows(self, rows: list[dict[str, Any]], *, batch: str | None = None) -> dict[str, Any]:
        """批量导入别名行。

        返回 ``imported / duplicated / invalid / conflicts / total`` 统计与明细。
        重复业务键只计数为 duplicated，不新增记录、不改动既有归属。
        """
        result = {
            "total": len(rows), "imported": 0, "duplicated": 0, "invalid": 0,
            "conflicts": 0, "items": [], "errors": [],
        }
        if not isinstance(rows, list):
            result["errors"].append("导入内容必须是别名行数组")
            return result
        with store.edit(self.MODULE):
            records = store.rows(self.MODULE)
            existing = {alias_key(row) for row in records}
            next_id = max((int(row.get("id", 0)) for row in records), default=0) + 1
            # 本次提交内部也按业务键去重，防止同一批重复行被复制。
            seen: set[tuple] = set()
            for raw in rows:
                values = raw if isinstance(raw, dict) else {}
                missing = [
                    field for field in self.REQUIRED_FIELDS
                    if not str(values.get(field) or "").strip()
                ]
                start = parse_day(values.get("生效起始"))
                end = parse_day(values.get("生效截止"))
                if missing:
                    result["invalid"] += 1
                    result["errors"].append(f"缺少必填字段：{'、'.join(missing)}")
                    continue
                if start is None or end is None:
                    result["invalid"] += 1
                    result["errors"].append(
                        f"别名 {values.get('船用名', '')} 有效期日期格式应为 YYYY-MM-DD"
                    )
                    continue
                if start > end:
                    result["invalid"] += 1
                    result["errors"].append(
                        f"别名 {values.get('船用名', '')} 生效起始晚于生效截止"
                    )
                    continue
                key = alias_key(values)
                if key in existing or key in seen:
                    result["duplicated"] += 1
                    result["items"].append({
                        "船用名": key[0], "站号": key[1], "dedup": True,
                        "message": "同一别名行已存在，重复导入未复制归属",
                    })
                    continue
                seen.add(key)
                entry = {
                    "id": next_id,
                    "船用名": str(values["船用名"]).strip(),
                    "站号": str(values["站号"]).strip(),
                    "生效起始": start.isoformat(),
                    "生效截止": end.isoformat(),
                    "来源材料": str(values.get("来源材料", "") or "").strip(),
                    "值班站": str(values.get("值班站", "") or "").strip(),
                    "导入批次": str(values.get("导入批次", batch or "") or batch or "").strip(),
                    "备注说明": str(values.get("备注说明", "") or "").strip(),
                    "status": "生效中",
                    "pending": False,
                    "abnormal": False,
                }
                records.append(entry)
                existing.add(key)
                next_id += 1
                result["imported"] += 1
                result["items"].append({"id": entry["id"], **{f: entry[f] for f in self.LIST_FIELDS}})
            conflicts = self._refresh_conflicts(records)
            result["conflicts"] = conflicts
        return result

    # ── 有效期重叠冲突 ──────────────────────────────────────

    @staticmethod
    def _overlaps(a: dict, b: dict, *, same_name: bool = True) -> bool:
        if same_name and a.get("船用名") != b.get("船用名"):
            return False
        start_a, end_a = parse_day(a.get("生效起始")), parse_day(a.get("生效截止"))
        start_b, end_b = parse_day(b.get("生效起始")), parse_day(b.get("生效截止"))
        if not all((start_a, end_a, start_b, end_b)):
            return False
        return start_a <= end_b and start_b <= end_a

    def _refresh_conflicts(self, records: list[dict]) -> int:
        """重算每条别名的冲突标记：同船用名、不同站号且有效期重叠即冲突。"""
        conflict_ids: set[int] = set()
        for i, row in enumerate(records):
            for other in records[i + 1:]:
                if row.get("船用名") != other.get("船用名"):
                    continue
                if row.get("站号") == other.get("站号"):
                    continue
                if self._overlaps(row, other):
                    conflict_ids.add(int(row["id"]))
                    conflict_ids.add(int(other["id"]))
        for row in records:
            is_conflict = int(row.get("id", -1)) in conflict_ids
            if is_conflict:
                row["status"] = "归属冲突"
                row["abnormal"] = True
                row["pending"] = True
            elif row.get("status") == "归属冲突":
                # 冲突解除（例如后续导入修正）后恢复为生效中。
                row["status"] = "生效中"
                row["abnormal"] = False
                row["pending"] = False
        return len(conflict_ids)

    def overlapping_aliases(self, ship_name: str) -> list[dict]:
        """同一船用名当前存在的全部互相重叠的别名分组（用于两站核实提示）。"""
        rows = [r for r in store.rows(self.MODULE) if r.get("船用名") == ship_name]
        groups: list[list[dict]] = []
        for row in rows:
            placed = False
            for group in groups:
                if any(self._overlaps(row, other) for other in group):
                    group.append(row)
                    placed = True
                    break
            if not placed:
                groups.append([row])
        return [group for group in groups if len({r.get("站号") for r in group}) > 1]

    # ── 历史水样归属回执 ────────────────────────────────────

    def resolve_attribution(
        self,
        *,
        ship_name: str,
        sampled_on: Any,
        manual_station: str | None = None,
        manual_evidence: str | None = None,
    ) -> dict[str, Any]:
        """按原始采样时刻解析唯一生效站号，生成可回查的历史水样归属回执。

        - ``manual_station`` 是人工预签受理时写明的泊位/站号，属于原签证据；
        - 只选取有效期覆盖采样当日的别名行，七月才生效的站号不能搬走六月水样；
        - 存在多个不同站号时判定归属冲突：两站均具复核资格，
          裁定优先级为「原签站号 → 起始日最早（最贴近历史）的别名」。
        """
        sample_day = parse_day(sampled_on)
        aliases = [
            dict(row) for row in store.rows(self.MODULE)
            if row.get("船用名") == ship_name
        ]
        covering: list[dict] = []
        if sample_day is not None:
            for row in aliases:
                start, end = parse_day(row.get("生效起始")), parse_day(row.get("生效截止"))
                if start and end and start <= sample_day <= end:
                    covering.append(row)

        stations = sorted({row.get("站号", "") for row in covering if row.get("站号")})
        manual_station = (manual_station or "").strip()
        has_conflict = len(stations) > 1

        # 裁定唯一生效站号。
        effective_station = ""
        decide_reason = ""
        if manual_station and manual_station in stations:
            effective_station = manual_station
            decide_reason = "采样当日存在重叠有效期，优先沿用人工预签已受理的泊位站号"
        elif manual_station and not covering:
            effective_station = manual_station
            decide_reason = "无覆盖采样当日的别名行，沿用人工预签站号"
        elif covering:
            earliest = min(
                covering,
                key=lambda r: (parse_day(r.get("生效起始")) or date.max, int(r.get("id", 0))),
            )
            effective_station = earliest.get("站号", "")
            decide_reason = "按原始采样时刻匹配，取生效起始最早且覆盖当日的别名站号"
        elif manual_station:
            effective_station = manual_station
            decide_reason = "无别名证据，沿用人工预签站号"

        competing = [
            {
                "alias_id": row.get("id"),
                "站号": row.get("站号"),
                "生效起始": row.get("生效起始"),
                "生效截止": row.get("生效截止"),
                "来源材料": row.get("来源材料", ""),
                "值班站": row.get("值班站", ""),
                "导入批次": row.get("导入批次", ""),
                "复核资格": True,
                "回查理由": (
                    f"船用名「{ship_name}」在 {row.get('生效起始')} 至 {row.get('生效截止')} "
                    f"归属站号 {row.get('站号')}（来源：{row.get('来源材料') or '未注明'}），"
                    f"有效期覆盖采样日 {sample_day.isoformat() if sample_day else sampled_on}"
                ),
            }
            for row in sorted(covering, key=lambda r: int(r.get("id", 0)))
        ]

        review_stations = sorted(set(stations) | ({manual_station} if manual_station else set()))
        return {
            "船用名": ship_name,
            "采样时刻": sample_day.isoformat() if sample_day else str(sampled_on or ""),
            "生效站号": effective_station,
            "归属冲突": has_conflict,
            "需两站核实": has_conflict,
            "可沿用预签泊位证据": bool(manual_station) and effective_station == manual_station,
            "实际接办站": effective_station,
            "候选站号": stations,
            "待核实站号": review_stations if has_conflict else [],
            "裁定理由": decide_reason,
            "原签证据": {
                "预签站号": manual_station,
                "预签材料": manual_evidence or "",
                "已受理": bool(manual_station),
            },
            "别名证据行": competing,
            "未覆盖别名行": [
                {
                    "alias_id": row.get("id"),
                    "站号": row.get("站号"),
                    "生效起始": row.get("生效起始"),
                    "生效截止": row.get("生效截止"),
                    "回查理由": "有效期不覆盖原始采样时刻，不得据此改站",
                }
                for row in aliases if row not in covering
            ],
        }

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        conflict_groups: dict[str, set] = {}
        for row in store.rows(self.MODULE):
            conflict_groups.setdefault(row.get("船用名", ""), set())
        for name in conflict_groups:
            for group in self.overlapping_aliases(name):
                conflict_groups[name] |= {r.get("站号") for r in group}
        for item in items:
            group = conflict_groups.get(item.get("船用名", ""), set())
            item["_link_conflict_stations"] = "、".join(sorted(s for s in group if s)) or "—"
        return items, total

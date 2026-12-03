"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import alias, resource, analysis, stats

# alias 含 /station_alias/export 等专用路径，须先于通用资源路由注册，
# 否则会被 resource 的 /{module}/export 动态路径抢先匹配。
ROUTERS = [alias, resource, analysis, stats]

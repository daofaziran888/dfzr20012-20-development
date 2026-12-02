"""业务路由汇总：定制领域路由在前，统一资源路由在后按模块 key 分派。"""
from app.routers import party_draft, resource

# party_draft 提供 /api/party/... 定制接口；必须先于 resource 注册，
# 否则 /api/party/drafts 这类两段路径会被 /api/{module}/{entry_id} 抢先匹配。
ROUTERS = [party_draft, resource]

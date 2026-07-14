"""库存通诊断服务层入口。

这个包承接 inventory_agent 的核心业务能力：L1 全局仓网判断、L2 品类根因穿透、
L3 SKU×仓风险定位，以及最终报告信封组装。FastAPI 路由和旧 `app.services.diagnostics`
只负责把请求转进来，不再承载库存通诊断细节，后续迭代 L1-L3 时优先改这里。
"""

from .agent_service import InventoryAgentService
from .analysis_executor import InventoryAnalysisExecutor
from .analysis_planner import InventoryAnalysisPlanner
from .diagnosis_service import InventoryDiagnosisService
from .graph_relation_service import InventoryGraphRelationService
from .l1_global import L1GlobalAnalyzer

__all__ = [
    "InventoryAgentService",
    "InventoryAnalysisExecutor",
    "InventoryAnalysisPlanner",
    "InventoryDiagnosisService",
    "InventoryGraphRelationService",
    "L1GlobalAnalyzer",
]

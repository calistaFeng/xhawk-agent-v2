"""本体规则中心。

该包负责承载规则资产模型、规则源适配器和内存解析中心。业务服务直接通过
`ontology.rules.RuleResolver` 使用规则，不再保留 `app.rule_resolver` 兼容门面。
"""

from .center import RuleResolver
from .models import OntologyRule, RuleMatch
from .sources import GraphRuleSource, JsonRuleSource, RuleSource

__all__ = ["GraphRuleSource", "JsonRuleSource", "OntologyRule", "RuleMatch", "RuleResolver", "RuleSource"]

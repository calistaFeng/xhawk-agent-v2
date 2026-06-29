-- ==================================
-- Xhwak 本体数据库 Schema
-- MVP 阶段：轻量本体 + 沙箱分支机制
-- ================================

-- 启用 UUID 扩展
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ========================================
-- 1. 对象主表（通用）
-- =============================
CREATE TABLE aquilair_object (
    object_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    object_type VARCHAR(64) NOT NULL,          -- OnhandInventory, SKU, Warehouse, etc.
    tenant_id VARCHAR(64) NOT NULL,         -- 租户ID
    pk_biz VARCHAR(128) NOT NULL,         -- 业务主键，如 "P001@WH-SH"
    payload JSONB NOT NULL DEFAULT '{}',       -- 属性数据（灵活存储）
    version INT DEFAULT 1,                   -- 版本号
    is_branch BOOLEAN DEFAULT FALSE,           -- 是否为沙箱分支
    branch_id UUID,                         -- 沙箱分支ID
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- 唯一约束：tenant + type + pk_biz + branch
-- 注意：PostgreSQL 不允许在表级 UNIQUE 约束中使用函数（如 COALESCE），
-- 因此改用表达式唯一索引实现「同一业务主键在主线和各沙箱分支中各自唯一」。
CREATE UNIQUE INDEX uq_object_biz_branch ON aquilair_object (
    tenant_id, object_type, pk_biz,
    COALESCE(branch_id, '00000000-0000-0000-0000-000000000000')
);

-- 索引优化
CREATE INDEX idx_object_tenant_type ON aquilair_object(tenant_id, object_type);
CREATE INDEX idx_object_branch ON aquilair_object(branch_id) WHERE branch_id IS NOT NULL;
CREATE INDEX idx_object_payload ON aquilair_object USING gin(payload);

COMMENT ON TABLE aquilair_object IS '通用对象表：承载所有业务对象（库存、SKU、仓库等）';
COMMENT ON COLUMN aquilair_object.pk_biz IS '业务主键，格式由业务定义，如 SKU@Warehouse';
COMMENT ON COLUMN aquilair_object.payload IS 'JSONB 存储对象属性，支持灵活扩展';
COMMENT ON COLUMN aquilair_object.branch_id IS '沙箱分支ID，用于方案模拟隔离';

-- ===============================
-- 2. 对象关系表（Link）
-- =======================
CREATE TABLE object_link (
    link_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id VARCHAR(64) NOT NULL,
    link_type VARCHAR(64) NOT NULL,            -- BELONGS_TO, HAS, SUPPLIES, etc.
    from_object_id UUID NOT NULL REFERENCES aquilair_object(object_id),
    to_object_id UUID NOT NULL REFERENCES aquilair_object(object_id),
    properties JSONB DEFAULT '{}',             -- 关系属性
    created_at TIMESTAMPTZ DEFAULT now(),

    UNIQUE(tenant_id, link_type, from_object_id, to_object_id)
);

CREATE INDEX idx_link_from ON object_link(from_object_id);
CREATE INDEX idx_link_to ON object_link(to_object_id);
CREATE INDEX idx_link_type ON object_link(tenant_id, link_type);

COMMENT ON TABLE object_link IS '对象关系表：描述对象之间的关联';

-- ================================
-- 3. 风险事件表
-- ========================
CREATE TABLE risk_event (
    event_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id VARCHAR(64) NOT NULL,
    event_type VARCHAR(64) NOT NULL,           -- CAPITAL_OVERRUN, OVERSTOCK, SHORTAGE, etc.
    severity VARCHAR(16) NOT NULL,             -- P0/P1/P2/P3
    status VARCHAR(16) NOT NULL DEFAULT 'OPEN', -- OPEN/IN_PROGRESS/CLOSED/CANCELLED
    title VARCHAR(256) NOT NULL,               -- 事件标题
    description TEXT,              -- 事件描述
    object_refs JSONB DEFAULT '[]',            -- 关联对象列表
    reason_card JSONB,                      -- ReasonCard 快照
    metadata JSONB DEFAULT '{}',               -- 额外元数据
    opened_at TIMESTAMPTZ DEFAULT now(),
    closed_at TIMESTAMPTZ,
    created_by VARCHAR(64),
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_event_tenant_status ON risk_event(tenant_id, status);
CREATE INDEX idx_event_type ON risk_event(event_type);
CREATE INDEX idx_event_opened ON risk_event(opened_at DESC);

COMMENT ON TABLE risk_event IS '风险事件表：记录系统识别的各类风险事件';
COMMENT ON COLUMN risk_event.reason_card IS 'ReasonCard JSON 快照，包含证据链、根因、推荐动作';

-- ====================================
-- 4. 动作推荐表
-- ==============================
CREATE TABLE action_recommendation (
    action_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id VARCHAR(64) NOT NULL,
  event_id UUID REFERENCES risk_event(event_id),
    action_type VARCHAR(64) NOT NULL,          -- REDUCE_PO, TRANSFER, PROMOTION, ADJUST_PARAM, etc.
    action_subtype VARCHAR(64),                -- 细分类型
    priority INT DEFAULT 0,                -- 优先级（数字越大越优先）
    status VARCHAR(16) DEFAULT 'PENDING',    -- PENDING/APPROVED/REJECTED/EXECUTED/FAILED

    -- 动作目标
    target_objects JSONB NOT NULL DEFAULT '[]', -- 目标对象列表
    action_params JSONB NOT NULL DEFAULT '{}',  -- 动作参数

    -- 预期收益
    expected_benefit JSONB DEFAULT '{}',        -- 预期收益指标
    actual_benefit JSONB,                -- 实际收益（执行后回填）

    -- 沙箱相关
    branch_id UUID,                   -- 关联的沙箱分支
    simulation_result JSONB,                    -- 模拟结果

    -- 审批相关
    approved_by VARCHAR(64),
    approved_at TIMESTAMPTZ,
    rejection_reason TEXT,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_action_event ON action_recommendation(event_id);
CREATE INDEX idx_action_status ON action_recommendation(tenant_id, status);
CREATE INDEX idx_action_branch ON action_recommendation(branch_id) WHERE branch_id IS NOT NULL;

COMMENT ON TABLE action_recommendation IS '动作推荐表：记录智能体生成的动作方案';
COMMENT ON COLUMN action_recommendation.branch_id IS '沙箱分支ID，用于方案模拟';

-- =======================
-- 5. 动作执行日志表
-- ==============================
CREATE TABLE action_execution_log (
  log_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id VARCHAR(64) NOT NULL,
    action_id UUID NOT NULL REFERENCES action_recommendation(action_id),
    execution_status VARCHAR(32) NOT NULL,     -- STARTED/SUCCESS/FAILED/ROLLED_BACK

    -- 执行详情
    executor VARCHAR(64),              -- 执行者（系统/用户）
    execution_method VARCHAR(64),            -- ERP_API, WMS_API, MANUAL, etc.
    request_payload JSONB,              -- 请求参数
    response_payload JSONB,                    -- 响应数据
    error_message TEXT,                        -- 错误信息

    -- 时间戳
    started_at TIMESTAMPTZ DEFAULT now(),
    completed_at TIMESTAMPTZ,

    -- 审计
    trace_id UUID,             -- 链路追踪ID
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_execution_action ON action_execution_log(action_id);
CREATE INDEX idx_execution_status ON action_execution_log(execution_status);
CREATE INDEX idx_execution_time ON action_execution_log(started_at DESC);

COMMENT ON TABLE action_execution_log IS '动作执行日志：记录每次动作执行的详细过程';

-- =======================================
-- 6. 沙箱分支表
-- ===================================
CREATE TABLE sandbox_branch (
    branch_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id VARCHAR(64) NOT NULL,
    branch_name VARCHAR(128) NOT NULL,
    description TEXT,

    -- 分支状态
    status VARCHAR(32) DEFAULT 'ACTIVE',       -- ACTIVE/MERGED/DISCARDED
    created_by VARCHAR(64),

    -- 关联信息
    parent_event_id UUID REFERENCES risk_event(event_id),

    -- 时间戳
    created_at TIMESTAMPTZ DEFAULT now(),
    merged_at TIMESTAMPTZ,
    discarded_at TIMESTAMPTZ
);

CREATE INDEX idx_branch_tenant_status ON sandbox_branch(tenant_id, status);

COMMENT ON TABLE sandbox_branch IS '沙箱分支表：管理方案模拟的数据隔离';

-- =========================
-- 7. 审计日志表（可选）
-- ================================
CREATE TABLE audit_log (
    audit_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64),
    action VARCHAR(128) NOT NULL,           -- CREATE_EVENT, APPROVE_ACTION, etc.
    resource_type VARCHAR(64),
    resource_id UUID,
    changes JSONB,                             -- 变更内容
    ip_address INET,
    user_agent TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_audit_tenant_time ON audit_log(tenant_id, created_at DESC);
CREATE INDEX idx_audit_resource ON audit_log(resource_type, resource_id);

COMMENT ON TABLE audit_log IS '审计日志：记录所有关键操作';

-- ======================================
-- 视图：便捷查询
-- ===========================

-- 活跃风险事件视图
CREATE VIEW v_active_risk_events AS
SELECT
    e.event_id,
    e.tenant_id,
    e.event_type,
    e.severity,
    e.title,
    e.opened_at,
    jsonb_array_length(COALESCE(e.object_refs, '[]')) as affected_objects_count,
    COUNT(DISTINCT a.action_id) as pending_actions_count
FROM risk_event e
LEFT JOIN action_recommendation a ON e.event_id = a.event_id AND a.status = 'PENDING'
WHERE e.status IN ('OPEN', 'IN_PROGRESS')
GROUP BY e.event_id;

COMMENT ON VIEW v_active_risk_events IS '活跃风险事件视图：快速查看待处理事件';

-- ==================================
-- 初始化示例数据（可选）
-- =================================

-- 创建默认租户
INSERT INTO aquilair_object (object_type, tenant_id, pk_biz, payload) VALUES
('Tenant', 'T001', 'T001', '{"name": "示例企业", "industry": "快消品"}');

-- 示例 SKU
INSERT INTO aquilair_object (object_type, tenant_id, pk_biz, payload) VALUES
('SKU', 'T001', 'SKU001', '{"sku_code": "SKU001", "name": "可口可乐 330ml", "category": "饮料"}'),
('SKU', 'T001', 'SKU002', '{"sku_code": "SKU002", "name": "农夫山泉 550ml", "category": "饮料"}');

-- 示例仓库
INSERT INTO aquilair_object (object_type, tenant_id, pk_biz, payload) VALUES
('Warehouse', 'T001', 'WH-SH', '{"warehouse_code": "WH-SH", "name": "上海仓", "city": "上海"}'),
('Warehouse', 'T001', 'WH-BJ', '{"warehouse_code": "WH-BJ", "name": "北京仓", "city": "北京"}');

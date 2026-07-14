"""数据库连接与表结构验证脚本

用法:
    python scripts/verify_db.py

验证内容:
    1. 数据库连接是否正常
    2. 核心表是否创建成功
    3. 示例数据是否写入
    4. 沙箱分支机制是否可用
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# 将项目目录加入 path，保持与 uvicorn app.main:app 相同的本地运行入口。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text

from app.core.database import engine

EXPECTED_TABLES = [
    "aquilair_object",
    "object_link",
    "risk_event",
    "action_recommendation",
    "action_execution_log",
    "sandbox_branch",
    "audit_log",
]


async def verify() -> bool:
    """执行数据库验证"""
    print("=" * 50)
    print("Xhwak 数据库验证")
    print("=" * 50)

    ok = True

    async with engine.connect() as conn:
        # 1. 验证连接
        print("\n[1] 验证数据库连接...")
        result = await conn.execute(text("SELECT version()"))
        version = result.scalar()
        print(f"    ✓ 连接成功: {version}")

        # 2. 验证表存在
        print("\n[2] 验证核心表...")
        result = await conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name")
        )
        existing_tables = {row[0] for row in result.fetchall()}

        for table in EXPECTED_TABLES:
            if table in existing_tables:
                print(f"    ✓ {table}")
            else:
                print(f"    ✗ {table} (缺失)")
                ok = False

        # 3. 验证示例数据
        print("\n[3] 验证示例数据...")
        result = await conn.execute(
            text("SELECT object_type, COUNT(*) FROM aquilair_object GROUP BY object_type ORDER BY object_type")
        )
        rows = result.fetchall()
        if rows:
            for object_type, count in rows:
                print(f"    ✓ {object_type}: {count} 条")
        else:
            print("    ! 无示例数据（不影响功能）")

        # 4. 验证 object_link 关系边回填情况（按 link_type 分组统计）
        print("\n[4] 验证 object_link 关系边...")
        result = await conn.execute(
            text("SELECT link_type, COUNT(*) FROM object_link GROUP BY link_type ORDER BY link_type")
        )
        link_rows = result.fetchall()
        if link_rows:
            for link_type, count in link_rows:
                print(f"    ✓ {link_type}: {count} 条")
        else:
            print("    ! 无 object_link 数据（需先运行 scripts/backfill_object_links.py）")

        # 5. 验证沙箱分支唯一约束
        print("\n[5] 验证沙箱分支机制...")
        result = await conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.columns "
                "WHERE table_name = 'aquilair_object' AND column_name IN ('is_branch', 'branch_id')"
            )
        )
        branch_cols = result.scalar()
        if branch_cols == 2:
            print("    ✓ 沙箱分支字段 (is_branch, branch_id) 就绪")
        else:
            print("    ✗ 沙箱分支字段缺失")
            ok = False

    await engine.dispose()

    print("\n" + "=" * 50)
    print("✓ 全部验证通过！" if ok else "✗ 验证失败，请检查上面的错误")
    print("=" * 50)
    return ok


if __name__ == "__main__":
    result = asyncio.run(verify())
    sys.exit(0 if result else 1)

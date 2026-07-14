"""
执行 NebulaGraph DDL 语句,
建立 NebulaGraph Schema.
"""
import os
import subprocess
import sys


def _configure_console() -> None:
    """将 Windows 控制台输出切到 UTF-8，避免中文执行日志乱码。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def execute_ddl(ddl_path: str) -> bool:
    """执行指定 DDL 文件中的 NebulaGraph 语句。"""
    if not os.path.exists(ddl_path):
        print(f"✗ DDL 文件不存在: {ddl_path}")
        return False

    with open(ddl_path, encoding="utf-8") as f:
        content = f.read()

    lines = content.split("\n")
    statements = []
    current_statement = []

    for line in lines:
        stripped = line.strip()

        if not stripped or stripped.startswith("--"):
            continue

        line_no_comment = line.split("--")[0].strip()
        if not line_no_comment:
            continue

        current_statement.append(line_no_comment)

        if line_no_comment.endswith(";"):
            statements.append(" ".join(current_statement))
            current_statement = []

    if current_statement:
        statements.append(" ".join(current_statement))

    print(f"解析到 {len(statements)} 条语句")

    success_count = 0
    fail_count = 0

    for i, stmt in enumerate(statements, 1):
        if stmt.strip().upper().startswith("CREATE SPACE"):
            full_stmt = stmt
        else:
            full_stmt = f"USE xhawk_ontology; {stmt}"

        cmd = [
            "docker",
            "exec",
            "-i",
            "xhawk-nebula-console",
            "nebula-console",
            "-addr",
            "nebula-graphd",
            "-port",
            "9669",
            "-u",
            "root",
            "-p",
            "nebula",
            "-e",
            full_stmt,
        ]

        try:
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            stdout = result.stdout or ""
            stderr = result.stderr or ""
            if "ERROR" in stdout or "ERROR" in stderr:
                fail_count += 1
                print(f"✗ 语句 {i}: 执行失败")
                print(f"  错误: {(stdout or stderr)[:500]}")
            else:
                success_count += 1
                print(f"✓ 语句 {i}: 执行成功")

                if stmt.strip().upper().startswith("CREATE SPACE"):
                    print("  ⏳ 等待空间初始化...")
                    import time

                    time.sleep(15)
        except subprocess.TimeoutExpired:
            fail_count += 1
            print(f"✗ 语句 {i}: 执行超时")
        except Exception as e:
            fail_count += 1
            print(f"✗ 语句 {i}: {str(e)}")

    print("\n==================================================")
    print(f"执行结果: {success_count} 成功, {fail_count} 失败")

    return fail_count == 0


if __name__ == "__main__":
    _configure_console()
    ddl_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "db", "init", "nebula_ontology_schema.ngql")

    if len(sys.argv) > 1:
        ddl_path = sys.argv[1]

    print(f"执行 DDL 文件: {ddl_path}")
    success = execute_ddl(ddl_path)
    sys.exit(0 if success else 1)

"""Execute read-only MySQL statements and return bounded tabular results."""
from contextlib import closing, contextmanager
import re

from development import connect

SAMPLE = "AgentLinux sample"
SAMPLE_SQL = "SELECT * FROM projects ORDER BY id LIMIT 50"


@contextmanager
def connection(source):
    if source == SAMPLE:
        import MySQLdb
        with closing(MySQLdb.connect(host="127.0.0.1", user="agentlinux_demo",
                                     passwd="AgentLinux-demo-2026!", db="agentlinux_sample",
                                     connect_timeout=5, read_timeout=8, charset="utf8mb4")) as client:
            yield client
    else:
        with connect(source) as client:
            import pyodbc
            product = client.getinfo(pyodbc.SQL_DBMS_NAME).lower()
            if not any(name in product for name in ("mysql", "mariadb")):
                raise ValueError("Select a MySQL or MariaDB data source")
            yield client


def query(source, sql):
    if not isinstance(sql, str) or len(sql) > 8192:
        raise ValueError("Enter a SQL statement of up to 8192 characters")
    sql = sql.strip().removesuffix(";")
    if (not re.match(r"(?:SELECT|SHOW|DESCRIBE|DESC)\b", sql, re.I) or
            re.search(r";|--|/\*|#|\b(?:INTO|SLEEP|BENCHMARK|GET_LOCK|RELEASE_LOCK|LOAD_FILE)\b", sql, re.I)):
        raise ValueError("Use a single read-only SELECT, SHOW or DESCRIBE statement")
    with connection(source) as client:
        cursor = client.cursor()
        cursor.execute("SET SESSION TRANSACTION READ ONLY")
        cursor.execute("SET SESSION max_execution_time = 5000")
        cursor.execute(sql)
        rows = cursor.fetchmany(201)
        return {"columns": [column[0] for column in cursor.description],
                "rows": [[cell if isinstance(cell, (int, float, bool, type(None)))
                          else str(cell)[:2048] for cell in row] for row in rows[:200]],
                "truncated": len(rows) > 200}

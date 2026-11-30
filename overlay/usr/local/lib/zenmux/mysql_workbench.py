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


def query(source, sql, database=None):
    if not isinstance(sql, str) or len(sql) > 8192:
        raise ValueError("Enter a SQL statement of up to 8192 characters")
    sql = sql.strip().removesuffix(";")
    if (not re.match(r"(?:SELECT|SHOW|DESCRIBE|DESC)\b", sql, re.I) or
            re.search(r";|--|/\*|#|\b(?:INTO|SLEEP|BENCHMARK|GET_LOCK|RELEASE_LOCK|LOAD_FILE)\b", sql, re.I)):
        raise ValueError("Use a single read-only SELECT, SHOW or DESCRIBE statement")
    return read(source, sql, database)


def read(source, sql, database=None, params=None):
    with connection(source) as client:
        cursor = client.cursor()
        cursor.execute("SELECT VERSION()")
        version = cursor.fetchone()[0]
        cursor.execute("SET SESSION TRANSACTION READ ONLY")
        cursor.execute("SET SESSION max_statement_time = 5" if "MariaDB" in version
                       else "SET SESSION max_execution_time = 5000")
        if database:
            cursor.execute(f"USE {identifier(database)}")
        if params is not None:
            cursor.execute(sql, params)
        else:
            cursor.execute(sql)
        rows = cursor.fetchmany(201)
        return {"columns": [column[0] for column in cursor.description],
                "rows": [[cell if isinstance(cell, (int, float, bool, type(None)))
                          else str(cell)[:2048] for cell in row] for row in rows[:200]],
                "truncated": len(rows) > 200}


def identifier(name):
    if not isinstance(name, str) or not 1 <= len(name) <= 64 or any(ord(c) < 32 for c in name):
        raise ValueError("Enter a valid database or object name")
    return "`" + name.replace("`", "``") + "`"


def databases(source):
    return read(source, "SHOW DATABASES")


def objects(source, database):
    return read(source, f"SHOW FULL TABLES FROM {identifier(database)}")


def describe(source, database, table):
    target = f"{identifier(database)}.{identifier(table)}"
    columns = read(source, f"SHOW FULL COLUMNS FROM {target}")
    try:
        indexes = read(source, f"SHOW INDEX FROM {target}")
    except Exception as error:
        # MySQL returns ER_WRONG_OBJECT for SHOW INDEX on a view.
        if not error.args or (error.args[0] != 1347 and not re.search(r"\(1347\)", str(error))):
            raise
        indexes = {"columns": ["Key_name", "Column_name"], "rows": [], "truncated": False}
    placeholder = "%s" if source == SAMPLE else "?"
    relationships = read(source, f"""SELECT CONSTRAINT_NAME, TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME,
        REFERENCED_TABLE_SCHEMA, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
        FROM information_schema.KEY_COLUMN_USAGE
        WHERE REFERENCED_TABLE_NAME IS NOT NULL AND (
            (TABLE_SCHEMA = {placeholder} AND TABLE_NAME = {placeholder}) OR
            (REFERENCED_TABLE_SCHEMA = {placeholder} AND REFERENCED_TABLE_NAME = {placeholder})
        )
        ORDER BY TABLE_SCHEMA, TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION LIMIT 200""",
                         params=(database, table, database, table))
    return {"columns": columns, "indexes": indexes, "relationships": relationships}

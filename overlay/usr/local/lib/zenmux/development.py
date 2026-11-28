"""Inspect development tools and read configured ODBC data sources."""
import importlib.util
import re
import shutil
import sys
from contextlib import contextmanager


def status():
    tools = ("python3", "gcc", "g++", "make", "git", "pkg-config", "mysql", "odbcinst")
    result = {
        "python": sys.version.split()[0],
        "commands": {name: shutil.which(name) for name in tools},
        "modules": {name: importlib.util.find_spec(name) is not None for name in ("venv", "pip", "pyodbc", "MySQLdb")},
    }
    if result["modules"]["pyodbc"]:
        import pyodbc
        result["odbc_drivers"] = pyodbc.drivers()
        result["odbc_sources"] = dict(pyodbc.dataSources())
    return result


@contextmanager
def connect(dsn):
    if not isinstance(dsn, str) or not re.fullmatch(r"[A-Za-z0-9_. -]{1,64}", dsn):
        raise ValueError("Use the name of an existing local ODBC DSN")
    if importlib.util.find_spec("pyodbc") is None:
        raise ValueError("Python ODBC support is still being installed")
    import pyodbc
    if dsn not in pyodbc.dataSources():
        raise ValueError("The requested ODBC DSN is not configured for this user")
    try:
        connection = pyodbc.connect(f"DSN={{{dsn}}}", readonly=True, timeout=5)
        try:
            connection.timeout = 8
            yield connection
        finally:
            connection.close()
    except pyodbc.Error as error:
        state = str(error.args[0]) if error.args else ""
        raise ValueError(f"ODBC operation failed ({state if re.fullmatch(r'[A-Z0-9]{5}', state) else 'driver error'})") from None


def tables(dsn):
    with connect(dsn) as connection:
        rows = connection.cursor().tables(tableType="TABLE").fetchmany(101)
        return {"tables": [{"catalog": r.table_cat, "schema": r.table_schem, "name": r.table_name}
                           for r in rows[:100]], "truncated": len(rows) > 100}


def read_table(dsn, table, limit):
    if not isinstance(table, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", table):
        raise ValueError("Use a simple table name in the DSN's default database")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Row limit must be an integer between 1 and 50")
    with connect(dsn) as connection:
        import pyodbc
        if not any(name in connection.getinfo(pyodbc.SQL_DBMS_NAME).lower() for name in ("mysql", "mariadb")):
            raise ValueError("Table reads require a MySQL or MariaDB ODBC data source")
        cursor = connection.cursor()
        cursor.execute("SET SESSION TRANSACTION READ ONLY")
        cursor.execute(f"SELECT * FROM `{table}` LIMIT {limit}")
        return {"columns": [column[0] for column in cursor.description],
                "rows": [[cell if isinstance(cell, (int, float, bool, type(None))) else str(cell)[:2048]
                          for cell in row] for row in cursor.fetchmany(limit)]}

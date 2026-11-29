# Development and database support

The development packages are bundled in the ISO. A systemd timer starts offline setup after boot. Check the setup and the installed tools with these commands.

```sh
systemctl status agentlinux-development.service
journalctl -u agentlinux-development.service -b
agentlinux-components system/development
python3 -m venv .venv
odbcinst -q -d
mysql --version
```

MySQL listens on the loopback interface by default. The UnixODBC driver named `MariaDB Unicode` also supports MySQL. Create a database account with only the privileges needed for the task. For Agent read access, grant `SELECT` on the specific tables.

Add a user DSN in `~/.odbc.ini` and set its permissions to `0600`. Use the password for that database account.

```ini
[ProjectDB]
Driver=MariaDB Unicode
Server=127.0.0.1
Port=3306
Database=project
User=project_reader
Password=YOUR_DATABASE_PASSWORD
```

In ZenMux Desktop, enable tools and ask the Agent to inspect development support, list the tables in `ProjectDB`, or read up to 50 rows from a named MySQL table. The confirmation dialog shows the DSN and requested action. Approved tool results are sent to the selected AI provider. The DSN password stays in the driver configuration.

ZenCode can use the installed Python interpreter and build tools in a local workspace. For packages installed with pip, activate the workspace's virtual environment first.

The Start menu's Development group opens ODBC Data Sources, MySQL Administration, and Python and Development. Database Administration in Control Panel also links to the ODBC and MySQL tools. The ODBC panel shows registered drivers and tests a configured DSN. The MySQL panel shows the service and client versions and opens the local client with an interactive password prompt.

Choose **New Data Source** to create a local DSN. The wizard opens with the loopback MySQL sample settings filled in. **Test Connection** reads the first row from `agentlinux_sample.projects`. A successful test enables saving the DSN. The bundled `agentlinux_demo` account has SELECT access to this sample database only. MySQL also provides a **Test Sample Connection** button, which reads the same row without creating a DSN.

The Python and Development launcher opens the installed ZenCode editor. Use its workspace terminal and Agent to run the project's Python interpreter or virtual environment.

From MySQL Administration, choose **Open SQL Workbench** to browse tables and edit queries in a graphical window. The workbench starts with the local example and also lists configured MySQL-compatible ODBC data sources. It displays up to 200 result rows and accepts read-only SELECT, SHOW, and DESCRIBE statements. The desktop Agent can launch the workbench, query the local sample with `mysql_query_sample`, and use `odbc_list_tables` and `odbc_read_table` for configured data sources.

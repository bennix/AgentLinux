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

From MySQL Administration, choose **Open MySQL Workbench**. The workbench starts with the local example and lists configured MySQL and MariaDB ODBC data sources. Select a database, filter its tables and views, and inspect columns, indexes, and foreign keys. Double-click an object for a quick preview. Query tabs keep their own connection and database. Open or save UTF-8 SQL files and export results as CSV.

**Database AI** runs inside the workbench. Configure its API key, model ID, and Base URL in **AI Settings**. The default endpoint is `https://zenmux.ai/api/v1`. The key stays in the local user settings file with mode `0600`.

Before asking the model, the workbench supplies the object list and detailed schema for the selected object, or up to three objects if nothing is selected. It includes foreign keys in both directions and up to three example rows per contextual object by default. Common credential columns are omitted from sample rows. Uncheck the sample option to share schema without rows. The current SQL and extra samples have separate controls.

Choose **Write SQL**, **Explain SQL**, or **Analyze Data**. AI answers and database results appear in separate tabs. Open an SQL draft in the editor to review and change it, or explicitly run it in the AI panel. Queries are read-only, with at most 200 rows displayed locally. Arbitrary model-issued SQL is scoped to the bundled sample. Other connections use schema and bounded previews for model-tool calls.

The desktop Agent can open the workbench and call `mysql_list_databases`, `mysql_list_objects`, `mysql_describe_object`, and `mysql_query_sample`. Configured data sources remain available through the existing `odbc_list_tables` and `odbc_read_table` tools.

## C/C++ Workbench

Open **C/C++ Workbench** from Development. Edit or open a UTF-8 C or C++ file, select **Build Linux**, then **Run Linux**. GCC or G++ compiles the current source to an ELF executable next to the source under `.agentlinux-build/`. Compiler diagnostics and program output appear in the window.

The workbench links to Borland Reborn and accepts a user-supplied executable Linux `bcc`. **Build DOS OBJ** runs that compiler in the source directory. Place compatible headers alongside the source or in the layout required by the upstream compiler. Its output is a DOS object file. The upstream notice does not grant redistribution rights for the recovered compiler, so AgentLinux ships the integration without the compiler binary.

**ZenMux AI** can draft code, revise the active source file, or explain compiler and runtime diagnostics. It uses the provider configured in the system ZenMux settings and the same OpenAI-compatible transport. Sending a request includes the active source and selected attachments. PNG/JPEG attachments show thumbnails, UTF-8 files show cards, and either can be removed before sending. Select **Apply to editor** to review the proposed replacement in the editor and **Save** to write it to disk.

Use **Font** to resize the editor and output from 9 to 32 pt. The workbench remembers the size. For native debugging, select **Build Linux**, then **Debug**. Click a line number to add or remove a red breakpoint marker. Debugging uses those breakpoints, or pauses at `main` if none are set. Step through the code and inspect arguments and local variables. Select source text or a variable in the debugger, then choose **Add to Watch** from the right-click menu. **Run Linux** opens an interactive terminal. The debugger also provides a program terminal below the variables panel. During execution, type directly in the terminal to send input and see standard output and errors as they arrive.

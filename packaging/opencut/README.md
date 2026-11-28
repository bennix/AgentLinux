# OpenCut AI on AgentLinux

The amd64 image can bundle the official OpenCut AI desktop package and its local MCP server. Use the matching OpenCutAI checkout at tag `v0.1.11` with `build-mcp` to produce the standalone Linux executable. Pass the installer and executable to `stage-components.py` with `--opencut-deb` and `--opencut-mcp` alongside the offline development repository.

Open OpenCut AI from the menu, open a project, then enable MCP in AI Settings. Generate a unique token and set the same value in OpenCut and your Agent's MCP server configuration. Keep the token in private user settings. The bridge accepts the packaged editor on loopback port 3008, so use one Agent MCP client at a time.

In ZenCode, add a local stdio MCP server named `opencut` with command `/usr/local/bin/agentlinux-opencut-mcp` and environment variable `OPENCUT_MCP_TOKEN`. The equivalent ZenCode CLI configuration in `~/.zcode/cli/config.json` is shown below. Merge it with existing settings.

```json
{
  "mcp": {
    "servers": {
      "opencut": {
        "type": "stdio",
        "command": "/usr/local/bin/agentlinux-opencut-mcp",
        "env": {"OPENCUT_MCP_TOKEN": "<your local token>"}
      }
    }
  }
}
```

Start by asking the Agent to list the active project or asset library. Edit plans are bound to the project and scene in which they were created. Review the plan before applying it to the timeline. Generation and planning require a configured model and can incur ZenMux charges. Use a disposable project when testing changes or undo.

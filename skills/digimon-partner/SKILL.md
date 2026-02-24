---
name: digimon-partner
description: Python MCP Server for Digimon care (feed, play, heal) and task management (Notion & Google Tasks).
homepage: https://github.com/Ospeto/openclaw
metadata:
  {
    "openclaw": {
      "emoji": "🦖",
      "install": [],
      "requires": {
        "env": ["NOTION_API_KEY"]
      },
      "mcp": {
        "digimon-partner": {
          "command": "uv",
          "args": ["run", "--directory", "$SKILL_DIR/server", "mcp_server.py"],
          "env": {
            "NOTION_API_KEY": ""
          }
        }
      }
    }
  }
---

# Digimon Partner

This skill integrates your OpenClaw assistant with your Digimon partner, Notion MAS Dashboard, and Google Tasks. This runs a local Python MCP server.

## Features
- **Interact**: Feed, heal, and play with your Digimon!
- **Tasks**: Check your pending synced tasks from Notion / Google Tasks.
- **Assignments**: Add new assignments to the MAS Dashboard safely.

## Setup
Ensure you have `uv` installed, as that is used to run the Python server.
The MCP Server will handle the database locally inside `skills/digimon-partner/server`.

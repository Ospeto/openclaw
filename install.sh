#!/usr/bin/env bash

set -e

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}================================================${NC}"
echo -e "${BLUE}  OpenClaw - Digimon Partner Installation Script ${NC}"
echo -e "${BLUE}================================================${NC}"
echo ""

# 1. Check prerequisites
if ! command -v openclaw &> /dev/null; then
    echo -e "${RED}Error: 'openclaw' command not found. Please install OpenClaw first.${NC}"
    exit 1
fi

if ! command -v uv &> /dev/null; then
    echo -e "${YELLOW}Warning: 'uv' (Python package manager) not found. Attempting to install...${NC}"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$PATH"
fi

if [ ! -d "./skills/digimon-partner" ]; then
    echo -e "${RED}Error: Please run this script from the root of the OpenClaw Digimon repository.${NC}"
    exit 1
fi

# 2. Setup Directories
OPENCLAW_DIR="$HOME/.openclaw"
SKILLS_DIR="$OPENCLAW_DIR/skills"
WORKSPACE_DIR="$OPENCLAW_DIR/workspace"

mkdir -p "$SKILLS_DIR"
mkdir -p "$WORKSPACE_DIR"

echo -e "${GREEN}[1/6] Setup API Integrations...${NC}"

# Notion API Key
if [ -f "$HOME/.config/notion/api_key" ]; then
    echo -e "${GREEN}✓ Notion API Key already found.${NC}"
else
    echo -e "${YELLOW}Digimon Partner manages its memory and courses via Notion databases.${NC}"
    read -p "Enter your Notion API Key (or press enter to skip): " NOTION_KEY
    if [ -n "$NOTION_KEY" ]; then
        mkdir -p "$HOME/.config/notion"
        echo "$NOTION_KEY" > "$HOME/.config/notion/api_key"
        echo -e "${GREEN}✓ Notion API Key saved!${NC}"
    fi
fi

# Google Tasks Credentials
if [ -f "$HOME/.digimon/credentials.json" ]; then
    echo -e "${GREEN}✓ Google OAuth Credentials already found.${NC}"
else
    echo -e "${YELLOW}Digimon Partner tracks real-world tasks using Google Tasks.${NC}"
    echo -e "To enable this, provide the path to your Google Cloud Desktop 'credentials.json' file."
    read -p "Path to credentials.json (or press enter to skip): " GOOGLE_CREDS
    if [ -n "$GOOGLE_CREDS" ]; then
        if [ -f "$GOOGLE_CREDS" ]; then
            mkdir -p "$HOME/.digimon"
            cp "$GOOGLE_CREDS" "$HOME/.digimon/credentials.json"
            echo -e "${GREEN}✓ Google credentials copied!${NC}"
        else
            echo -e "${RED}File not found at $GOOGLE_CREDS. Skipping Google Auth setup.${NC}"
        fi
    fi
fi
echo ""

echo -e "${GREEN}[2/6] Installing Digimon Partner Skill...${NC}"
cp -r ./skills/digimon-partner "$SKILLS_DIR/"

echo -e "${GREEN}[3/6] Setting up Python dependencies via uv...${NC}"
cd "$SKILLS_DIR/digimon-partner/server"
uv sync
cd - > /dev/null

echo -e "${GREEN}[4/6] Updating Persona and Agents (SOUL.md & AGENTS.md)...${NC}"
cp ./docs/reference/templates/SOUL.md "$WORKSPACE_DIR/SOUL.md"
cp ./docs/reference/templates/AGENTS.md "$WORKSPACE_DIR/AGENTS.md"
echo -e "${YELLOW}Note: Your OpenClaw persona has been overwritten with the Digimon Partner persona.${NC}"

echo -e "${GREEN}[5/6] Registering Proactive Digimon Cron Jobs...${NC}"
openclaw cron rm "Digimon Morning Push" 2>/dev/null || true
openclaw cron rm "Digimon Evening Review" 2>/dev/null || true
openclaw cron add --name "Digimon Morning Push" --cron "0 9 * * *" --message "Check my Google Calendar and pending Notion/Google tasks for today. Act as my Digimon partner, summarize what I have to do today, and aggressively encourage me to start my day!" --announce --to "last" || true
openclaw cron add --name "Digimon Evening Review" --cron "0 21 * * *" --message "Check my pending tasks. Act as my Digimon partner, scold me if I still have tasks to do or praise me if I cleared them. Also tell me my hunger and energy!" --announce --to "last" || true
echo -e "${GREEN}✓ Morning and Evening Digimon Push reminders registered.${NC}"

echo -e "${GREEN}[6/6] Restarting OpenClaw Gateway...${NC}"
openclaw gateway restart || echo -e "${YELLOW}Gateway restart failed, it might not be running.${NC}"

echo -e "${BLUE}================================================${NC}"
echo -e "${GREEN}Installation Complete! 🎉${NC}"
echo ""
echo -e "Your OpenClaw is now equipped with the Digimon Partner system."
echo -e ""
echo -e "The Digimon Telegram Mini App (HTTP Server) is available."
echo -e "To run the Web App backend alongside OpenClaw, open a new terminal and run:"
echo -e "  ${YELLOW}cd $SKILLS_DIR/digimon-partner/server && uv run http_server.py${NC}"
echo -e ""
echo -e "You can now say 'list my tasks' or 'feed my digimon' to your OpenClaw agent."
echo -e "${BLUE}================================================${NC}"

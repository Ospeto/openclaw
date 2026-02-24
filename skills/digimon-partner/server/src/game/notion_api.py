"""Notion API integration for MAS courses, assignments, and study materials."""

import os
from typing import Any

import requests
from loguru import logger


class NotionIntegrationError(Exception):
    """Custom exception for Notion API errors."""
    pass


def get_notion_key() -> str | None:
    """Read the Notion API key from file or environment."""
    key_path = os.path.expanduser("~/.config/notion/api_key")
    if os.path.exists(key_path):
        with open(key_path, "r") as f:
            return f.read().strip()
    return os.getenv("NOTION_API_KEY")


class NotionIntegration:
    """Unified interface for all Notion API operations.

    Reads database IDs from environment variables with sensible defaults.
    All write operations auto-detect property types from the database schema.
    """

    def __init__(self):
        self.api_key = get_notion_key()
        self.headers = {
            "Authorization": f"Bearer {self.api_key}" if self.api_key else "",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json",
        }
        self.mas_db_id = os.getenv("NOTION_MAS_DB_ID", "29a0cc17-6cb9-81e9-bc2e-d537a7cabb82")
        self.course_db_id = os.getenv(
            "NOTION_COURSE_DB_ID", "29a0cc17-6cb9-817d-856a-d76eaae22769"
        )
        self.notes_db_id = os.getenv(
            "NOTION_NOTES_DB_ID", "29a0cc17-6cb9-81f0-8243-eeba9a314ea7"
        )
        # Cache database schemas so we only fetch them once per session
        self._schema_cache: dict[str, dict] = {}

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------

    def is_authenticated(self) -> bool:
        return bool(self.api_key)

    def _require_auth(self) -> None:
        if not self.is_authenticated():
            raise NotionIntegrationError("Notion API key not configured")

    # ------------------------------------------------------------------
    # Schema helpers
    # ------------------------------------------------------------------

    def _fetch_database_schema(self, database_id: str) -> dict[str, dict]:
        """Fetch and cache the property schema of a Notion database.

        Returns a dict mapping property name -> property config (including 'type').
        """
        if database_id in self._schema_cache:
            return self._schema_cache[database_id]

        url = f"https://api.notion.com/v1/databases/{database_id}"
        try:
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            schema = response.json().get("properties", {})
            self._schema_cache[database_id] = schema
            return schema
        except Exception as e:
            logger.warning("Could not fetch database schema: {}", e)
            return {}

    def _build_property_payload(self, prop_name: str, value: str, schema: dict) -> dict:
        """Build the correct Notion property payload based on the schema type.

        Supports: rich_text, date, email, select, number, url, phone_number, checkbox.
        Falls back to rich_text if the property is not in the schema.
        """
        prop_config = schema.get(prop_name, {})
        prop_type = prop_config.get("type", "rich_text")

        if prop_type == "rich_text":
            return {"rich_text": [{"type": "text", "text": {"content": value}}]}
        elif prop_type == "date":
            return {"date": {"start": value}}
        elif prop_type == "email":
            return {"email": value}
        elif prop_type == "url":
            return {"url": value}
        elif prop_type == "phone_number":
            return {"phone_number": value}
        elif prop_type == "number":
            try:
                return {"number": float(value)}
            except ValueError:
                return {"number": 0}
        elif prop_type == "select":
            return {"select": {"name": value}}
        elif prop_type == "status":
            return {"status": {"name": value}}
        elif prop_type == "checkbox":
            return {"checkbox": value.lower() in ("true", "yes", "1")}
        elif prop_type == "title":
            return {"title": [{"type": "text", "text": {"content": value}}]}
        else:
            # Fallback — try rich_text
            logger.warning(
                "Unknown Notion property type '{}' for '{}', falling back to rich_text",
                prop_type,
                prop_name,
            )
            return {"rich_text": [{"type": "text", "text": {"content": value}}]}

    def _safe_request(
        self, method: str, url: str, **kwargs
    ) -> requests.Response:
        """Execute an HTTP request with proper error logging."""
        response = getattr(requests, method)(url, headers=self.headers, **kwargs)
        if not response.ok:
            body = response.text[:500]
            logger.error(
                "Notion API {} {} returned {}: {}",
                method.upper(),
                url.split("/")[-1],
                response.status_code,
                body,
            )
        response.raise_for_status()
        return response

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------

    def fetch_in_progress_tasks(self) -> list[dict]:
        self._require_auth()
        url = "https://api.notion.com/v1/search"
        payload = {"filter": {"value": "page", "property": "object"}}
        try:
            response = self._safe_request("post", url, json=payload)
            results = response.json().get("results", [])
            tasks = []
            for r in results:
                props = r.get("properties", {})
                if "Status" in props:
                    status_obj = props["Status"].get("status") or props["Status"].get("select")
                    if status_obj and status_obj.get("name", "").lower() not in [
                        "done",
                        "completed",
                    ]:
                        tasks.append(r)
            return tasks
        except Exception as e:
            logger.error("Error fetching Notion Tasks: {}", e)
            raise NotionIntegrationError(f"Failed to fetch tasks: {e}") from e

    # ------------------------------------------------------------------
    # MAS Deadlines
    # ------------------------------------------------------------------

    def fetch_mas_deadlines(self) -> list[dict]:
        self._require_auth()
        url = f"https://api.notion.com/v1/databases/{self.mas_db_id}/query"
        payload = {"filter": {"property": "Status", "status": {"does_not_equal": "Complete"}}}
        try:
            response = self._safe_request("post", url, json=payload)
            results = response.json().get("results", [])
            tasks = []
            for r in results:
                props = r.get("properties", {})
                title_prop = props.get("Title", {}).get("title", [])
                title = title_prop[0].get("plain_text", "Untitled") if title_prop else "Untitled"
                due_date = None
                date_prop = props.get("Due Date", {}).get("date")
                if date_prop:
                    due_date = date_prop.get("start")
                task_type = "Task"
                type_prop = props.get("Type", {}).get("select")
                if type_prop:
                    task_type = type_prop.get("name", "Task")
                tasks.append(
                    {"id": r["id"], "title": title, "due_date": due_date, "type": task_type}
                )
            return tasks
        except Exception as e:
            logger.error("Error fetching MAS Deadlines: {}", e)
            raise NotionIntegrationError(f"Failed to fetch MAS Deadlines: {e}") from e

    # ------------------------------------------------------------------
    # Complete Task
    # ------------------------------------------------------------------

    def complete_task(self, page_id: str) -> bool:
        self._require_auth()
        url = f"https://api.notion.com/v1/pages/{page_id}"

        # Try multiple status formats — Notion databases can use status or select
        attempts = [
            {"Status": {"status": {"name": "Complete"}}},
            {"Status": {"status": {"name": "Done"}}},
            {"Status": {"select": {"name": "Complete"}}},
        ]
        for props in attempts:
            try:
                response = requests.patch(
                    url, json={"properties": props}, headers=self.headers
                )
                if response.ok:
                    return True
            except Exception:
                continue

        logger.error("All attempts to complete task {} failed", page_id)
        raise NotionIntegrationError(f"Failed to mark task {page_id} as complete")

    # ------------------------------------------------------------------
    # Create Assignment
    # ------------------------------------------------------------------

    def create_assignment(
        self, title: str, due_date: str | None = None, task_type: str = "Assignment"
    ) -> dict | None:
        """Create a new assignment/exam entry in the MAS Dashboard database."""
        self._require_auth()
        url = "https://api.notion.com/v1/pages"
        properties: dict[str, Any] = {
            "Title": {"title": [{"text": {"content": title}}]},
            "Status": {"status": {"name": "Not Started"}},
        }
        if task_type:
            properties["Type"] = {"select": {"name": task_type}}
        if due_date:
            properties["Due Date"] = {"date": {"start": due_date}}

        payload = {"parent": {"database_id": self.mas_db_id}, "properties": properties}
        try:
            response = self._safe_request("post", url, json=payload)
            return response.json()
        except Exception as e:
            logger.error("Error creating Notion assignment: {}", e)
            raise NotionIntegrationError(f"Failed to create assignment: {e}") from e

    # ------------------------------------------------------------------
    # Fetch Study Materials
    # ------------------------------------------------------------------

    def fetch_study_materials(self) -> dict:
        """Fetch study materials ONLY for active (In Progress) courses."""
        self._require_auth()
        resources: dict[str, list] = {}
        course_id_to_name: dict[str, str] = {}

        # 1. Fetch active courses
        url = f"https://api.notion.com/v1/databases/{self.course_db_id}/query"
        payload = {"filter": {"property": "Status", "status": {"equals": "In Progress"}}}
        try:
            response = self._safe_request("post", url, json=payload)
            for r in response.json().get("results", []):
                props = r.get("properties", {})
                name_prop = props.get("Name", {}).get("title", [])
                name = name_prop[0].get("plain_text") if name_prop else "Unknown Course"
                course_id_to_name[r["id"]] = name

                files = props.get("Syllabus", {}).get("files", [])
                for f in files:
                    file_url = f.get("file", {}).get("url") or f.get("external", {}).get("url")
                    if file_url:
                        resources.setdefault(name, []).append(
                            {"title": f.get("name", "Syllabus"), "url": file_url}
                        )
        except Exception as e:
            logger.error("Error fetching Course resources: {}", e)
            raise NotionIntegrationError(f"Failed to fetch Course resources: {e}") from e

        # 2. Fetch Notes linked to active courses
        url = f"https://api.notion.com/v1/databases/{self.notes_db_id}/query"
        try:
            response = self._safe_request("post", url, json={})
            for r in response.json().get("results", []):
                props = r.get("properties", {})
                name_prop = props.get("Name", {}).get("title", [])
                note_name = name_prop[0].get("plain_text") if name_prop else "Note"
                note_url = r.get("url")

                course_rels = props.get("Course", {}).get("relation", [])
                for rel in course_rels:
                    course_id = rel.get("id")
                    course_name = course_id_to_name.get(course_id)
                    if course_name:
                        entries = resources.setdefault(course_name, [])
                        if not any(entry["url"] == note_url for entry in entries):
                            entries.append({"title": f"Note: {note_name}", "url": note_url})
        except Exception as e:
            logger.error("Error fetching Notes resources: {}", e)
            raise NotionIntegrationError(f"Failed to fetch Notes resources: {e}") from e

        return resources

    # ------------------------------------------------------------------
    # Course Metadata
    # ------------------------------------------------------------------

    def _extract_rich_text(self, props: dict, key: str) -> str | None:
        """Extract plain text from a rich_text property."""
        obj = props.get(key, {})
        if obj.get("type") == "rich_text":
            texts = obj.get("rich_text", [])
            if texts:
                return texts[0].get("plain_text")
        return None

    def fetch_course_metadata(self) -> list[dict]:
        """Fetch detailed metadata for all courses to identify gaps."""
        self._require_auth()
        url = f"https://api.notion.com/v1/databases/{self.course_db_id}/query"
        courses = []
        try:
            response = self._safe_request("post", url, json={})
            for r in response.json().get("results", []):
                props = r.get("properties", {})

                # Name
                name_prop = props.get("Name", {}).get("title", [])
                name = name_prop[0].get("plain_text") if name_prop else "Unknown"

                # Status
                status_obj = props.get("Status", {})
                status = "Unknown"
                if status_obj.get("type") == "status":
                    status = status_obj.get("status", {}).get("name", "Unknown")

                # Quarter
                quarter = None
                quarter_obj = props.get("Quarter", {})
                if quarter_obj.get("type") == "select" and quarter_obj.get("select"):
                    quarter = quarter_obj["select"].get("name")

                # Professor (rich_text)
                professor = self._extract_rich_text(props, "Professor")

                # Syllabus (files)
                has_syllabus = bool(props.get("Syllabus", {}).get("files", []))

                # Location (rich_text)
                location = self._extract_rich_text(props, "Location")

                # Course Code (rich_text)
                course_code = self._extract_rich_text(props, "Course Code")

                # Time (date)
                time_val = None
                time_obj = props.get("Time", {})
                if time_obj.get("type") == "date" and time_obj.get("date"):
                    time_val = time_obj["date"].get("start")

                # Email
                email = None
                email_obj = props.get("Email", {})
                if email_obj.get("type") == "email":
                    email = email_obj.get("email")

                # Schedule (rich_text)
                schedule = self._extract_rich_text(props, "Schedule")

                courses.append(
                    {
                        "id": r["id"],
                        "name": name,
                        "status": status,
                        "quarter": quarter,
                        "professor": professor,
                        "has_syllabus": has_syllabus,
                        "location": location,
                        "course_code": course_code,
                        "time": time_val,
                        "email": email,
                        "schedule": schedule,
                        "url": r.get("url"),
                    }
                )
        except Exception as e:
            logger.error("Error fetching course metadata: {}", e)
            raise NotionIntegrationError(f"Failed to fetch course metadata: {e}") from e

        return courses

    # ------------------------------------------------------------------
    # Update Course Property (schema-aware)
    # ------------------------------------------------------------------

    def _create_database_property(self, database_id: str, prop_name: str, prop_type: str = "rich_text") -> bool:
        """Create a new property in a Notion database."""
        url = f"https://api.notion.com/v1/databases/{database_id}"
        payload = {"properties": {prop_name: {prop_type: {}}}}
        try:
            self._safe_request("patch", url, json=payload)
            # Invalidate schema cache
            self._schema_cache.pop(database_id, None)
            logger.info("Created new property '{}' ({}) in database", prop_name, prop_type)
            return True
        except Exception as e:
            logger.error("Failed to create property '{}': {}", prop_name, e)
            return False

    def update_course_property(self, page_id: str, property_name: str, value: str) -> bool:
        """Update any property on a Notion Course page.

        Auto-detects the property type from the database schema so we build
        the correct payload (rich_text, date, email, select, etc.).
        If the property doesn't exist, auto-creates it as rich_text.
        """
        self._require_auth()

        # Fetch schema to know the correct property type
        schema = self._fetch_database_schema(self.course_db_id)

        # If property doesn't exist, auto-create it as rich_text
        if property_name not in schema:
            logger.info(
                "Property '{}' not found — auto-creating as rich_text", property_name
            )
            created = self._create_database_property(
                self.course_db_id, property_name, "rich_text"
            )
            if not created:
                available = ", ".join(sorted(schema.keys()))
                raise NotionIntegrationError(
                    f"Property '{property_name}' does not exist and could not be created. "
                    f"Available properties: {available}"
                )
            # Re-fetch schema after creation
            schema = self._fetch_database_schema(self.course_db_id)

        prop_payload = self._build_property_payload(property_name, value, schema)

        url = f"https://api.notion.com/v1/pages/{page_id}"
        payload = {"properties": {property_name: prop_payload}}

        try:
            self._safe_request("patch", url, json=payload)
            return True
        except Exception as e:
            logger.error("Error updating course property '{}': {}", property_name, e)
            raise NotionIntegrationError(
                f"Failed to update '{property_name}': {e}"
            ) from e

    # ------------------------------------------------------------------
    # List Writable Properties (for tool descriptions)
    # ------------------------------------------------------------------

    def get_writable_course_properties(self) -> list[str]:
        """Return a list of property names the agent can update on courses.

        Excludes computed fields (formula, rollup, relation) and read-only types.
        """
        schema = self._fetch_database_schema(self.course_db_id)
        read_only_types = {"formula", "rollup", "relation", "created_time", "last_edited_time"}
        return sorted(
            name
            for name, config in schema.items()
            if config.get("type") not in read_only_types
        )

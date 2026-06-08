from __future__ import annotations

import json
import re
from datetime import date, datetime, time
from abc import ABC, abstractmethod
from dataclasses import asdict
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from .contracts import SchemaMetadata, TableMetadata
from .settings import AppSettings


class QueryPlanner(ABC):
    @abstractmethod
    def build_sql(self, prompt: str, schema_metadata: SchemaMetadata) -> str:
        raise NotImplementedError


class HeuristicQueryPlanner(QueryPlanner):
    def build_sql(self, prompt: str, schema_metadata: SchemaMetadata) -> str:
        print(f"HeuristicQueryPlanner: Building SQL for prompt='{prompt}' with schema database_id='{schema_metadata.database_id}'")
        prompt_text = prompt.strip().lower()
        table = self._select_table(prompt_text, schema_metadata)
        columns = self._select_columns(prompt_text, table)
        limit = self._select_limit(prompt_text)

        if self._is_count_request(prompt_text):
            return self._build_count_sql(table, schema_metadata.dialect, limit)

        return self._build_select_sql(table, columns, schema_metadata.dialect, limit)

    def _select_table(self, prompt_text: str, schema_metadata: SchemaMetadata) -> TableMetadata:
        if not schema_metadata.tables:
            return TableMetadata(name="dual")

        for table in schema_metadata.tables:
            if table.name.lower() in prompt_text:
                return table

        for table in schema_metadata.tables:
            if any(column.name.lower() in prompt_text for column in table.columns):
                return table

        return schema_metadata.tables[0]

    def _select_columns(self, prompt_text: str, table: TableMetadata) -> list[str]:
        mentioned = [column.name for column in table.columns if column.name.lower() in prompt_text]
        return mentioned or ["*"]

    def _select_limit(self, prompt_text: str) -> int:
        match = re.search(r"(?:top|limit)\s+(\d+)", prompt_text)
        if match:
            return max(1, int(match.group(1)))
        return 10

    def _is_count_request(self, prompt_text: str) -> bool:
        count_keywords = ("count", "how many", "cuantos", "cuántos", "total", "number of")
        return any(keyword in prompt_text for keyword in count_keywords)

    def _build_count_sql(self, table: TableMetadata, dialect: str, limit: int) -> str:
        if dialect.lower() == "sqlserver":
            return f"SELECT TOP {limit} COUNT(*) AS total_rows FROM {table.name}"
        return f"SELECT COUNT(*) AS total_rows FROM {table.name} LIMIT {limit}"

    def _build_select_sql(self, table: TableMetadata, columns: list[str], dialect: str, limit: int) -> str:
        column_list = ", ".join(columns)
        if dialect.lower() == "sqlserver":
            return f"SELECT TOP {limit} {column_list} FROM {table.name}"
        return f"SELECT {column_list} FROM {table.name} LIMIT {limit}"


class OllamaQueryPlanner(QueryPlanner):
    def __init__(self, settings: AppSettings, fallback_planner: QueryPlanner | None = None) -> None:
        self._settings = settings
        self._fallback_planner = fallback_planner or HeuristicQueryPlanner()

    def build_sql(self, prompt: str, schema_metadata: SchemaMetadata) -> str:
        print(f"OllamaQueryPlanner: Building SQL for prompt='{prompt}' with schema database_id='{schema_metadata.database_id}'")
        if not self._settings.ollama_base_url:
            return self._fallback_planner.build_sql(prompt, schema_metadata)

        try:
            response = self._call_ollama(prompt, schema_metadata)
            sql = self._extract_sql(response)
            if sql:
                return sql
        except (URLError, TimeoutError, ValueError, json.JSONDecodeError):
            if not self._settings.ollama_allow_fallback:
                raise

        return self._fallback_planner.build_sql(prompt, schema_metadata)

    def _call_ollama(self, prompt: str, schema_metadata: SchemaMetadata) -> str:
        schema = asdict(schema_metadata)
        payload = json.dumps(
            {
                "model": self._settings.ollama_model,
                "prompt": (
                    "You are a SQL generator. Return only one SQL statement, without markdown or explanation. "
                    f"Dialect: {schema_metadata.dialect}.\n"
                    f"User request: {prompt}\n"
                    f"Schema: {json.dumps(schema, ensure_ascii=False, default=self._json_default)}"
                ),
                "stream": False,
            }
        ).encode("utf-8")
        request = Request(
            f"{self._settings.ollama_base_url.rstrip('/')}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self._settings.ollama_timeout_seconds) as response:
            body = response.read().decode("utf-8")
        parsed = json.loads(body)
        return str(parsed.get("response", "")).strip()

    def _extract_sql(self, response_text: str) -> str:
        cleaned = response_text.strip()
        fenced = re.search(r"```(?:sql)?\s*(.*?)```", cleaned, flags=re.IGNORECASE | re.DOTALL)
        if fenced:
            cleaned = fenced.group(1).strip()
        cleaned = cleaned.rstrip(";").strip()
        first_line = cleaned.splitlines()[0].strip() if cleaned else ""
        if not first_line.lower().startswith(("select", "with")):
            return ""
        return f"{cleaned};"

    def _json_default(self, value: object) -> object:
        if isinstance(value, (datetime, date, time)):
            return value.isoformat()
        return str(value)

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from .contracts import AgentRequest, DatabaseHandle, QueryResult, SchemaMetadata
from .mcp_client import MCPServerClient
from .schema_cache import SchemaCache
from .schema_inspector import SchemaInspector
from .validator import QueryValidator, ValidationResult


class QueryPlanner(Protocol):
    def build_sql(self, prompt: str, schema_metadata: SchemaMetadata) -> str:
        raise NotImplementedError


class ResultFormatter(Protocol):
    def format(self, result: QueryResult) -> dict[str, object]:
        raise NotImplementedError


class AuditLogger(Protocol):
    def log_request(self, request: AgentRequest) -> None:
        raise NotImplementedError

    def log_progress(self, message: str) -> None:
        raise NotImplementedError

    def log_schema_hit(self, database_id: str) -> None:
        raise NotImplementedError

    def log_schema_miss(self, database_id: str) -> None:
        raise NotImplementedError

    def log_query(self, sql: str) -> None:
        raise NotImplementedError

    def log_result(self, metadata: dict[str, object]) -> None:
        raise NotImplementedError


@dataclass(slots=True)
class OrchestrationResult:
    request_id: str
    database_id: str
    sql: str
    validation: ValidationResult
    result: QueryResult | None
    formatted_result: dict[str, object] | None
    progress: list[str] = field(default_factory=list)


class DatabaseOrchestrator:
    def __init__(
        self,
        mcp_client: MCPServerClient,
        schema_cache: SchemaCache,
        schema_inspector: SchemaInspector,
        query_planner: QueryPlanner,
        query_validator: QueryValidator,
        result_formatter: ResultFormatter,
        audit_logger: AuditLogger,
    ) -> None:
        self._mcp_client = mcp_client
        self._schema_cache = schema_cache
        self._schema_inspector = schema_inspector
        self._query_planner = query_planner
        self._query_validator = query_validator
        self._result_formatter = result_formatter
        self._audit_logger = audit_logger

    def execute(
        self,
        request: AgentRequest,
        progress_callback: Callable[[str], None] | None = None,
    ) -> OrchestrationResult:
        progress_messages: list[str] = []

        def emit(message: str) -> None:
            progress_messages.append(message)
            self._audit_logger.log_progress(message)
            if progress_callback is not None:
                progress_callback(message)

        emit("Recibido pedido")
        self._audit_logger.log_request(request)
        emit("Instanciando base de datos")
        database_handle = self._mcp_client.instantiate_database(request.database_id)
        try:
            schema_metadata = self._schema_cache.get(request.database_id)
            if schema_metadata is None:
                print(f"Orchestrator: Cache miss for database_id='{request.database_id}'")
                self._audit_logger.log_schema_miss(request.database_id)
                emit("Leyendo esquema desde MCP")
                print(database_handle)
                print("--------------------------------------------------------------")
                schema_metadata = self._schema_inspector.load_schema(database_handle)
                print(schema_metadata)
                print("--------------------------------------------------------------")
                print(type(self._mcp_client))
                self._schema_cache.put(request.database_id, schema_metadata)
            else:
                print(f"Orchestrator: Cache hit for database_id='{request.database_id}'")
                self._audit_logger.log_schema_hit(request.database_id)
                emit("Usando esquema en caché")

            emit("Generando consulta SQL")
            print(f"Orchestrator: Building SQL for prompt='{request.prompt}' with schema database_id='{schema_metadata.database_id}'")
            sql = self._query_planner.build_sql(request.prompt, schema_metadata)
            emit("Validando consulta SQL")
            validation = self._query_validator.validate(sql, schema_metadata, request.allow_write)
            if not validation.is_valid:
                return OrchestrationResult(
                    request_id=request.request_id,
                    database_id=request.database_id,
                    sql=sql,
                    validation=validation,
                    result=None,
                    formatted_result={"errors": validation.reasons},
                    progress=progress_messages,
                )

            emit("Ejecutando consulta")
            self._audit_logger.log_query(sql)
            rows = self._mcp_client.send_query(database_handle, sql)
            max_rows = request.max_rows if isinstance(request.max_rows, int) else 100
            result = QueryResult(rows=rows, row_count=len(rows), truncated=len(rows) > max_rows)
            emit("Formateando resultado")
            formatted_result = self._result_formatter.format(result)
            self._audit_logger.log_result({"row_count": result.row_count, "truncated": result.truncated})
            emit("Listo")
            return OrchestrationResult(
                request_id=request.request_id,
                database_id=request.database_id,
                sql=sql,
                validation=validation,
                result=result,
                formatted_result=formatted_result,
                progress=progress_messages,
            )
        finally:
            self._mcp_client.release_database(database_handle)

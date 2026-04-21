from __future__ import annotations

import json
import subprocess
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Literal, TypeVar, cast

from fastapi import FastAPI, Header, HTTPException, Query, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from codemesh import __version__
from codemesh.api.schemas import (
    ApprovalDetailResponse,
    ApprovalListResponse,
    ApprovalStatus,
    ArtifactDetailResponse,
    ArtifactDiffResponse,
    ArtifactExportResponse,
    ArtifactLibraryResponse,
    ArtifactPayloadResponse,
    ArtifactVersionsResponse,
    GateDecisionRequest,
    MissionCreateRequest,
    MissionExecutionSummaryResponse,
    MissionIntegrityResponse,
    MissionListResponse,
    MissionResponse,
    MissionReviewsResponse,
    MissionStagesResponse,
    MissionTimelineResponse,
    ProposalDecisionRequest,
    PublicApiResponse,
    StrategicValidationResponse,
    TaskInterventionRequest,
    WorkspaceRecoveryRequest,
)
from codemesh.api.services import (
    MissionApiService,
    MissionRuntime,
    MissionServiceUnavailableError,
    invoke_task_intervention,
    invoke_workspace_recovery,
)
from codemesh.api.services import (
    MissionControlError as ApiMissionControlError,
)
from codemesh.api.services import (
    MissionNotFoundError as ApiMissionNotFoundError,
)
from codemesh.app import CodeMeshRuntime, build_runtime
from codemesh.gates import GateDecision, GateName
from codemesh.missions import MissionControlError as RuntimeMissionControlError
from codemesh.missions import MissionNotFoundError as RuntimeMissionNotFoundError
from codemesh.observability import OperationStatus

T = TypeVar("T")
ObservationSurface = Literal[
    "stages",
    "artifact-library",
    "execution",
    "reviews",
    "integrity",
]


PUBLIC_API = (
    "build_runtime",
    "MissionControlService",
    "DecisionService",
    "OrganizationService",
    "PlanningService",
    "ExecutionService",
    "QAService",
    "GovernanceService",
    "create_app",
    "main",
)


def create_app(
    *,
    runtime: CodeMeshRuntime | MissionRuntime | None = None,
) -> FastAPI:
    active_runtime = runtime or build_runtime()
    app = FastAPI(title="CodeMesh", version=__version__)
    app.state.runtime = active_runtime

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/meta/public-api", response_model=PublicApiResponse)
    def public_api() -> PublicApiResponse:
        return PublicApiResponse(version=__version__, public_api=PUBLIC_API)

    @app.get("/meta/organization-blueprint", response_model=ArtifactPayloadResponse)
    def get_organization_blueprint(request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id="organization-blueprint",
            payload=_coerce_payload(_invoke(service.get_organization_blueprint)),
        )

    @app.post(
        "/api/v1/missions",
        response_model=MissionResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def create_mission(payload: MissionCreateRequest, request: Request) -> MissionResponse:
        service = _get_mission_service(request)
        created = _invoke(
            lambda: service.create_mission(
                payload.requirement,
                payload.module,
                payload.modules,
                payload.plan_template,
            )
        )
        return _coerce_mission_response(created)

    @app.get("/api/v1/missions", response_model=MissionListResponse)
    def list_missions(request: Request) -> MissionListResponse:
        service = _get_mission_service(request)
        missions = tuple(_coerce_mission_response(item) for item in _invoke(service.list_missions))
        return MissionListResponse(missions=missions)

    @app.get("/api/v1/missions/{mission_id}", response_model=MissionResponse)
    def get_mission(mission_id: str, request: Request) -> MissionResponse:
        service = _get_mission_service(request)
        return _coerce_mission_response(_invoke(lambda: service.get_mission(mission_id)))

    @app.get(
        "/api/v1/missions/{mission_id}/stages",
        response_model=MissionStagesResponse,
    )
    def get_stage_statuses(
        mission_id: str,
        request: Request,
    ) -> MissionStagesResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_stage_statuses(mission_id)))
        return MissionStagesResponse.model_validate(payload)

    @app.get("/api/v1/missions/{mission_id}/stages/stream")
    async def stream_stage_statuses(
        mission_id: str,
        request: Request,
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        service = _get_mission_service(request)
        return _build_observation_stream_response(
            service=service,
            mission_id=mission_id,
            request=request,
            surface="stages",
            once=once,
        )

    @app.get("/api/v1/approvals", response_model=ApprovalListResponse)
    def list_approvals(
        request: Request,
        status: ApprovalStatus | None = None,
        mission_id: str | None = None,
    ) -> ApprovalListResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(
            _invoke(
                lambda: service.list_approvals(
                    status=status.value if status is not None else None,
                    mission_id=mission_id,
                )
            )
        )
        return ApprovalListResponse.model_validate(payload)

    @app.get("/api/v1/approvals/{approval_id}", response_model=ApprovalDetailResponse)
    def get_approval(
        approval_id: str,
        request: Request,
    ) -> ApprovalDetailResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_approval(approval_id)))
        return ApprovalDetailResponse.model_validate(payload)

    @app.get(
        "/api/v1/missions/{mission_id}/artifact-library",
        response_model=ArtifactLibraryResponse,
    )
    def get_artifact_library(
        mission_id: str,
        request: Request,
        artifact_type: str | None = None,
    ) -> ArtifactLibraryResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(
            _invoke(
                lambda: service.list_artifact_library(
                    mission_id,
                    artifact_type=artifact_type,
                )
            )
        )
        return ArtifactLibraryResponse.model_validate(payload)

    @app.get("/api/v1/missions/{mission_id}/artifact-library/stream")
    async def stream_artifact_library(
        mission_id: str,
        request: Request,
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        service = _get_mission_service(request)
        return _build_observation_stream_response(
            service=service,
            mission_id=mission_id,
            request=request,
            surface="artifact-library",
            once=once,
        )

    @app.get("/api/v1/artifacts/{artifact_id}", response_model=ArtifactDetailResponse)
    def get_artifact_detail(
        artifact_id: str,
        request: Request,
    ) -> ArtifactDetailResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_artifact_detail(artifact_id)))
        return ArtifactDetailResponse.model_validate(payload)

    @app.get(
        "/api/v1/artifacts/{artifact_id}/versions",
        response_model=ArtifactVersionsResponse,
    )
    def get_artifact_versions(
        artifact_id: str,
        request: Request,
    ) -> ArtifactVersionsResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_artifact_versions(artifact_id)))
        return ArtifactVersionsResponse.model_validate(payload)

    @app.get(
        "/api/v1/artifacts/{artifact_id}/export",
        response_model=ArtifactExportResponse,
    )
    def export_artifact(
        artifact_id: str,
        request: Request,
        format: Literal["json", "markdown"] = Query(default="json"),
    ) -> ArtifactExportResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(
            _invoke(lambda: service.export_artifact(artifact_id, format=format))
        )
        return ArtifactExportResponse.model_validate(payload)

    @app.get(
        "/api/v1/artifacts/{artifact_id}/diff",
        response_model=ArtifactDiffResponse,
    )
    def get_artifact_diff(
        artifact_id: str,
        request: Request,
        from_version: int | None = None,
        to_version: int | None = None,
    ) -> ArtifactDiffResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(
            _invoke(
                lambda: service.get_artifact_diff(
                    artifact_id,
                    from_version=from_version,
                    to_version=to_version,
                )
            )
        )
        return ArtifactDiffResponse.model_validate(payload)

    @app.delete("/api/v1/missions/{mission_id}", response_model=ArtifactPayloadResponse)
    def delete_mission(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.delete_mission(mission_id)))
        return ArtifactPayloadResponse(mission_id=mission_id, payload=payload)

    @app.get(
        "/api/v1/missions/{mission_id}/gates/{gate_name}",
        response_model=ArtifactPayloadResponse,
    )
    def get_gate_packet(
        mission_id: str,
        gate_name: GateName,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_gate_packet(mission_id, gate_name))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/gates/{gate_name}/markdown",
        response_model=ArtifactPayloadResponse,
    )
    def get_gate_markdown(
        mission_id: str,
        gate_name: GateName,
        request: Request,
        view: Literal["human", "audit"] = Query(default="human"),
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        if view == "audit":
            markdown = _invoke(
                lambda: service.get_gate_markdown_audit(mission_id, gate_name)
            )
        else:
            markdown = _invoke(lambda: service.get_gate_markdown(mission_id, gate_name))
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload={
                "gate": gate_name.value,
                "view": view,
                "markdown": _coerce_payload(markdown),
            },
        )

    @app.get("/api/v1/missions/{mission_id}/gates", response_model=ArtifactPayloadResponse)
    def list_gate_packets(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        
        def load_gate_packet(current_gate: GateName) -> Any:
            return _invoke(lambda: service.get_gate_packet(mission_id, current_gate))

        payload = tuple(
            _coerce_payload(load_gate_packet(gate_name))
            for gate_name in GateName
        )
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=payload,
        )

    @app.get("/api/v1/missions/{mission_id}/snapshot", response_model=ArtifactPayloadResponse)
    def get_mission_snapshot(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_mission(mission_id))),
        )

    @app.post(
        "/api/v1/missions/{mission_id}/gates/{gate_name}/decision",
        response_model=MissionResponse,
    )
    def decide_gate(
        mission_id: str,
        gate_name: GateName,
        payload: GateDecisionRequest,
        request: Request,
    ) -> MissionResponse:
        service = _get_mission_service(request)
        updated = _invoke(
            lambda: service.decide_gate(
                mission_id,
                GateDecision(
                    gate=gate_name,
                    action=payload.action,
                    comments=payload.comments,
                    decided_by=payload.decided_by,
                ),
            )
        )
        return _coerce_mission_response(updated)

    @app.get("/api/v1/missions/{mission_id}/brief", response_model=ArtifactPayloadResponse)
    def get_mission_brief(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_brief(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/goal-brief", response_model=ArtifactPayloadResponse)
    def get_goal_brief(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_goal_brief(mission_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/product-document",
        response_model=ArtifactPayloadResponse,
    )
    def get_product_document(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_product_document(mission_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/architecture-document",
        response_model=ArtifactPayloadResponse,
    )
    def get_architecture_document(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_architecture_document(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/product-execution-mapping",
        response_model=ArtifactPayloadResponse,
    )
    def get_product_execution_mapping(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_product_execution_mapping(mission_id))
            ),
        )

    @app.get("/api/v1/missions/{mission_id}/cards", response_model=ArtifactPayloadResponse)
    def get_mission_cards(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_cards(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/option-memo", response_model=ArtifactPayloadResponse)
    def get_option_memo(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_option_memo(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/acceptance", response_model=ArtifactPayloadResponse)
    def get_acceptance(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_acceptance(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/governance", response_model=ArtifactPayloadResponse)
    def get_governance(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_governance(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/decision-log", response_model=ArtifactPayloadResponse)
    def get_decision_log(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_decision_log(mission_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/failure-registry",
        response_model=ArtifactPayloadResponse,
    )
    def get_failure_registry(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_failure_registry(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/proposals", response_model=ArtifactPayloadResponse)
    def get_proposals(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_proposals(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/artifacts", response_model=ArtifactPayloadResponse)
    def get_artifact_refs(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_artifact_refs(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/task-tree", response_model=ArtifactPayloadResponse)
    def get_task_tree(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_task_tree(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/task-contracts", response_model=ArtifactPayloadResponse)
    def get_task_contracts(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_task_contracts(mission_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/tasks/{task_id}",
        response_model=ArtifactPayloadResponse,
    )
    def get_task_details(
        mission_id: str,
        task_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        task_tree_payload = _coerce_payload(_invoke(lambda: service.get_task_tree(mission_id)))
        contracts_payload = _coerce_payload(
            _invoke(lambda: service.get_task_contracts(mission_id))
        )
        execution_reports_payload = _coerce_payload(
            _invoke(lambda: service.get_execution_reports(mission_id))
        )
        qa_reports_payload = _coerce_payload(_invoke(lambda: service.get_qa_reports(mission_id)))
        branch_reports_payload = _coerce_payload(
            _invoke(lambda: service.get_branch_acceptance_reports(mission_id))
        )
        module_bundles_payload = _coerce_payload(
            _invoke(lambda: service.get_module_delivery_bundles(mission_id))
        )
        interventions_payload = _coerce_payload(
            _invoke(lambda: service.get_task_interventions(mission_id))
        )
        workspace_payload = _read_optional_payload(
            lambda: service.get_task_workspace(mission_id, task_id)
        )
        patch_payload = _read_optional_payload(lambda: service.get_patch(mission_id, task_id))

        node_payload = _extract_task_node(task_tree_payload, task_id)
        contract_payload = _find_in_collection(contracts_payload, key="task_id", value=task_id)
        execution_payload = _find_in_collection(
            execution_reports_payload,
            key="task_id",
            value=task_id,
        )
        qa_payload = _find_in_collection(qa_reports_payload, key="task_id", value=task_id)
        branch_payload = _find_in_collection(
            branch_reports_payload,
            key="branch_task_id",
            value=task_id,
        )
        module_bundle_payload = _find_in_collection(
            module_bundles_payload,
            key="branch_task_id",
            value=task_id,
        )
        intervention_items = [
            item
            for item in _coerce_sequence(interventions_payload)
            if (
                item.get("task_id") == task_id
                or item.get("branch_task_id") == task_id
                or task_id in _coerce_str_sequence(item.get("waived_task_ids"))
                or task_id in _coerce_str_sequence(item.get("blocked_task_ids"))
            )
        ]

        if (
            node_payload is None
            and contract_payload is None
            and execution_payload is None
            and qa_payload is None
            and workspace_payload is None
            and patch_payload is None
            and branch_payload is None
            and module_bundle_payload is None
            and not intervention_items
        ):
            raise _not_found(
                RuntimeMissionNotFoundError(
                    f"task {task_id!r} not found in mission {mission_id!r}"
                )
            )

        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload={
                "mission_id": mission_id,
                "task_id": task_id,
                "node": node_payload,
                "task_contract": contract_payload,
                "execution_report": execution_payload,
                "qa_report": qa_payload,
                "branch_acceptance_report": branch_payload,
                "module_delivery_bundle": module_bundle_payload,
                "task_interventions": intervention_items,
                "workspace": workspace_payload,
                "patch": patch_payload,
            },
        )

    @app.get(
        "/api/v1/missions/{mission_id}/execution-reports",
        response_model=ArtifactPayloadResponse,
    )
    def get_execution_reports(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_execution_reports(mission_id))),
        )

    @app.get("/api/v1/missions/{mission_id}/qa-reports", response_model=ArtifactPayloadResponse)
    def get_qa_reports(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_qa_reports(mission_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/branch-acceptance-reports",
        response_model=ArtifactPayloadResponse,
    )
    def get_branch_acceptance_reports(mission_id: str, request: Request) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_branch_acceptance_reports(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/module-delivery-bundles",
        response_model=ArtifactPayloadResponse,
    )
    def get_module_delivery_bundles(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_module_delivery_bundles(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/repository-qa-report",
        response_model=ArtifactPayloadResponse,
    )
    def get_repository_qa_report(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_repository_qa_report(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/task-interventions",
        response_model=ArtifactPayloadResponse,
    )
    def get_task_interventions(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_task_interventions(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/upward-review-chain",
        response_model=ArtifactPayloadResponse,
    )
    def get_upward_review_chain(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_upward_review_chain(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/runtime-health",
        response_model=ArtifactPayloadResponse,
    )
    def get_runtime_health(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_runtime_health(mission_id))
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/execution",
        response_model=MissionExecutionSummaryResponse,
    )
    def get_execution_summary(
        mission_id: str,
        request: Request,
    ) -> MissionExecutionSummaryResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_execution_summary(mission_id)))
        return MissionExecutionSummaryResponse.model_validate(payload)

    @app.get("/api/v1/missions/{mission_id}/execution/stream")
    async def stream_execution_summary(
        mission_id: str,
        request: Request,
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        service = _get_mission_service(request)
        return _build_observation_stream_response(
            service=service,
            mission_id=mission_id,
            request=request,
            surface="execution",
            once=once,
        )

    @app.get(
        "/api/v1/missions/{mission_id}/integrity",
        response_model=MissionIntegrityResponse,
    )
    def get_integrity_summary(
        mission_id: str,
        request: Request,
    ) -> MissionIntegrityResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_integrity_summary(mission_id)))
        return MissionIntegrityResponse.model_validate(payload)

    @app.get("/api/v1/missions/{mission_id}/integrity/stream")
    async def stream_integrity_summary(
        mission_id: str,
        request: Request,
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        service = _get_mission_service(request)
        return _build_observation_stream_response(
            service=service,
            mission_id=mission_id,
            request=request,
            surface="integrity",
            once=once,
        )

    @app.get(
        "/api/v1/missions/{mission_id}/reviews",
        response_model=MissionReviewsResponse,
    )
    def get_reviews_summary(
        mission_id: str,
        request: Request,
    ) -> MissionReviewsResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(_invoke(lambda: service.get_reviews_summary(mission_id)))
        return MissionReviewsResponse.model_validate(payload)

    @app.get("/api/v1/missions/{mission_id}/reviews/stream")
    async def stream_reviews_summary(
        mission_id: str,
        request: Request,
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        service = _get_mission_service(request)
        return _build_observation_stream_response(
            service=service,
            mission_id=mission_id,
            request=request,
            surface="reviews",
            once=once,
        )

    @app.get(
        "/api/v1/missions/{mission_id}/strategic-validation",
        response_model=StrategicValidationResponse,
    )
    def get_strategic_validation(
        mission_id: str,
        request: Request,
    ) -> StrategicValidationResponse:
        service = _get_mission_service(request)
        payload = _coerce_payload(
            _invoke(lambda: service.get_strategic_validation(mission_id))
        )
        return StrategicValidationResponse.model_validate(payload)

    @app.get(
        "/api/v1/missions/{mission_id}/runtime-layout",
        response_model=ArtifactPayloadResponse,
    )
    def get_runtime_layout(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_runtime_layout(mission_id))
            ),
        )

    @app.get("/api/v1/missions/{mission_id}/operations", response_model=ArtifactPayloadResponse)
    def get_operations(
        mission_id: str,
        request: Request,
        task_id: str | None = None,
        status_filter: OperationStatus | None = None,
        module: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(
                    lambda: service.get_operations(
                        mission_id,
                        task_id=task_id,
                        status=status_filter,
                        module=module,
                        trace_id=trace_id,
                        span_id=span_id,
                        parent_span_id=parent_span_id,
                    )
                )
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/operations/summary",
        response_model=ArtifactPayloadResponse,
    )
    def get_operations_summary(
        mission_id: str,
        request: Request,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(
                    lambda: service.get_operations_summary(
                        mission_id,
                        task_id=task_id,
                        module=module,
                        trace_id=trace_id,
                    )
                )
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/operations/diagnosis",
        response_model=ArtifactPayloadResponse,
    )
    def get_operations_diagnosis(
        mission_id: str,
        request: Request,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_read_operations_diagnosis(
                service,
                mission_id=mission_id,
                task_id=task_id,
                module=module,
                trace_id=trace_id,
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/operations/traces",
        response_model=ArtifactPayloadResponse,
    )
    def get_operation_traces(
        mission_id: str,
        request: Request,
        task_id: str | None = None,
        module: str | None = None,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(
                    lambda: service.get_operation_traces(
                        mission_id,
                        task_id=task_id,
                        module=module,
                    )
                )
            ),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/operations/traces/{trace_id}",
        response_model=ArtifactPayloadResponse,
    )
    def get_operation_trace_tree(
        mission_id: str,
        trace_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_operation_trace_tree(mission_id, trace_id))
            ),
        )

    @app.get("/api/v1/missions/{mission_id}/workspaces", response_model=ArtifactPayloadResponse)
    def list_task_workspaces(
        mission_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.list_task_workspaces(mission_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/workspaces/{task_id}",
        response_model=ArtifactPayloadResponse,
    )
    def get_task_workspace(
        mission_id: str,
        task_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(lambda: service.get_task_workspace(mission_id, task_id))
            ),
        )

    @app.post(
        "/api/v1/missions/{mission_id}/workspaces/{task_id}/recover",
        response_model=ArtifactPayloadResponse,
    )
    def recover_task_workspace(
        mission_id: str,
        task_id: str,
        payload: WorkspaceRecoveryRequest,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(
                _invoke(
                    lambda: invoke_workspace_recovery(
                        service,
                        mission_id,
                        task_id,
                        action=payload.action,
                        comments=payload.comments,
                        decided_by=payload.decided_by,
                    )
                )
            ),
        )

    @app.post(
        "/api/v1/missions/{mission_id}/tasks/{task_id}/intervene",
        response_model=ArtifactPayloadResponse,
    )
    def intervene_task(
        mission_id: str,
        task_id: str,
        payload: TaskInterventionRequest,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        intervention_payload = _coerce_payload(
            _invoke(
                lambda: invoke_task_intervention(
                    service,
                    mission_id,
                    task_id,
                    action=payload.action,
                    guidance=payload.guidance,
                    patch_content=payload.patch_content,
                    decided_by=payload.decided_by,
                    project_root=_get_project_root(request),
                )
            )
        )
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=intervention_payload,
        )

    @app.get(
        "/api/v1/missions/{mission_id}/patches/{task_id}",
        response_model=ArtifactPayloadResponse,
    )
    def get_patch(
        mission_id: str,
        task_id: str,
        request: Request,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload=_coerce_payload(_invoke(lambda: service.get_patch(mission_id, task_id))),
        )

    @app.get(
        "/api/v1/missions/{mission_id}/codebase",
        response_model=ArtifactPayloadResponse,
    )
    def get_codebase_view(
        mission_id: str,
        request: Request,
        path: str = ".",
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        _invoke(lambda: service.get_mission(mission_id))
        project_root = _get_project_root(request)
        target_path = _resolve_project_path(project_root, path)

        if target_path.is_file():
            content = target_path.read_text(encoding="utf-8", errors="replace")
            file_payload: dict[str, Any] = {
                "project_root": str(project_root),
                "path": str(target_path.relative_to(project_root)),
                "kind": "file",
                "content": content,
            }
            return ArtifactPayloadResponse(mission_id=mission_id, payload=file_payload)

        entries = tuple(
            {
                "name": item.name,
                "kind": "directory" if item.is_dir() else "file",
            }
            for item in sorted(target_path.iterdir(), key=lambda entry: entry.name.lower())
        )
        directory_payload: dict[str, Any] = {
            "project_root": str(project_root),
            "path": str(target_path.relative_to(project_root)),
            "kind": "directory",
            "entries": entries,
        }
        return ArtifactPayloadResponse(mission_id=mission_id, payload=directory_payload)

    @app.get(
        "/api/v1/missions/{mission_id}/diff",
        response_model=ArtifactPayloadResponse,
    )
    def get_diff_view(
        mission_id: str,
        request: Request,
        task_id: str | None = None,
    ) -> ArtifactPayloadResponse:
        service = _get_mission_service(request)
        _invoke(lambda: service.get_mission(mission_id))
        if task_id is not None:
            return ArtifactPayloadResponse(
                mission_id=mission_id,
                payload=_coerce_payload(_invoke(lambda: service.get_patch(mission_id, task_id))),
            )

        project_root = _get_project_root(request)
        if not (project_root / ".git").exists():
            return ArtifactPayloadResponse(
                mission_id=mission_id,
                payload={
                    "kind": "unavailable",
                    "reason": "project_root is not a git repository",
                    "project_root": str(project_root),
                },
            )
        completed = subprocess.run(
            ("git", "-C", str(project_root), "diff", "--no-color"),
            check=False,
            capture_output=True,
            text=True,
        )
        return ArtifactPayloadResponse(
            mission_id=mission_id,
            payload={
                "kind": "git_diff",
                "project_root": str(project_root),
                "exit_code": completed.returncode,
                "content": completed.stdout,
                "stderr": completed.stderr,
            },
        )

    @app.get("/api/v1/missions/{mission_id}/timeline", response_model=MissionTimelineResponse)
    def get_timeline(mission_id: str, request: Request) -> MissionTimelineResponse:
        service = _get_mission_service(request)
        events = _invoke(lambda: service.get_timeline(mission_id))
        return MissionTimelineResponse(
            mission_id=mission_id,
            events=tuple(_coerce_payload(event) for event in events),
        )

    @app.get("/api/v1/missions/{mission_id}/events")
    async def stream_events(
        mission_id: str,
        request: Request,
        last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
        once: bool = Query(default=False),
    ) -> StreamingResponse:
        service = _get_mission_service(request)
        return StreamingResponse(
            _stream_sse_messages(
                service=service,
                mission_id=mission_id,
                request=request,
                last_event_id=last_event_id,
                once=once,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post(
        "/api/v1/missions/{mission_id}/proposals/{proposal_id}/decision",
        response_model=MissionResponse,
    )
    def decide_proposal(
        mission_id: str,
        proposal_id: str,
        payload: ProposalDecisionRequest,
        request: Request,
    ) -> MissionResponse:
        service = _get_mission_service(request)
        updated = _invoke(
            lambda: service.decide_proposal(
                mission_id,
                proposal_id,
                action=payload.action,
                comments=payload.comments,
                decided_by=payload.decided_by,
            )
        )
        return _coerce_mission_response(updated)

    return app


def _get_mission_service(request: Request) -> MissionApiService:
    runtime = getattr(request.app.state, "runtime", None)
    service = getattr(runtime, "mission_control_service", None)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="runtime.mission_control_service is not configured",
        )
    return cast(MissionApiService, service)


def _get_project_root(request: Request) -> Path:
    runtime = getattr(request.app.state, "runtime", None)
    project_root = getattr(runtime, "project_root", None)
    if project_root is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="runtime.project_root is not configured",
        )
    return Path(project_root).expanduser().resolve()


def _resolve_project_path(project_root: Path, path: str) -> Path:
    normalized_path = path.strip() or "."
    candidate = (project_root / normalized_path).expanduser().resolve()
    if not candidate.is_relative_to(project_root):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="requested path escapes project_root",
        )
    if not candidate.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"path {normalized_path!r} not found under project_root",
        )
    return candidate


def _coerce_mission_response(payload: Any) -> MissionResponse:
    normalized = _coerce_payload(payload)
    if isinstance(normalized, dict):
        snapshot = normalized.get("mission_snapshot")
        if isinstance(snapshot, dict):
            normalized = snapshot
        normalized = {
            key: value
            for key, value in normalized.items()
            if key in MissionResponse.model_fields
        }
    return MissionResponse.model_validate(normalized)


def _coerce_payload(payload: Any) -> Any:
    try:
        if hasattr(payload, "model_dump"):
            return payload.model_dump(mode="python")
        if isinstance(payload, tuple):
            return [_coerce_payload(item) for item in payload]
        if isinstance(payload, list):
            return [_coerce_payload(item) for item in payload]
        if isinstance(payload, dict):
            return {key: _coerce_payload(value) for key, value in payload.items()}
        return payload
    except (ApiMissionNotFoundError, RuntimeMissionNotFoundError) as exc:
        raise _not_found(exc) from exc
    except MissionServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (ApiMissionControlError, RuntimeMissionControlError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


def _extract_operations_diagnosis_payload(summary_payload: Any) -> dict[str, Any]:
    if isinstance(summary_payload, dict):
        diagnosis = summary_payload.get("diagnosis")
        if isinstance(diagnosis, dict):
            return diagnosis
        mission_id = summary_payload.get("mission_id")
        mission_value = mission_id if isinstance(mission_id, str) else "unknown"
        return {
            "mission_id": mission_value,
            "severity": "info",
            "recommended_surface": "timeline",
            "reason": "operations summary does not expose diagnosis metadata",
            "latest_failure_event": None,
            "latest_trace_id": None,
            "latest_task_id": None,
            "primary_inspect_selector": "operations-summary",
            "suggested_inspect_selectors": (
                "operations-summary",
                "operations-traces",
                "timeline",
            ),
            "suggested_queries": (
                "inspect operations-summary",
                "inspect operations-traces",
                "inspect timeline",
            ),
        }
    return {
        "mission_id": "unknown",
        "severity": "info",
        "recommended_surface": "timeline",
        "reason": "operations summary payload is not a structured object",
        "latest_failure_event": None,
        "latest_trace_id": None,
        "latest_task_id": None,
        "primary_inspect_selector": "operations-summary",
        "suggested_inspect_selectors": (
            "operations-summary",
            "operations-traces",
            "timeline",
        ),
        "suggested_queries": (
            "inspect operations-summary",
            "inspect operations-traces",
            "inspect timeline",
        ),
    }


def _read_operations_diagnosis(
    service: MissionApiService,
    *,
    mission_id: str,
    task_id: str | None = None,
    module: str | None = None,
    trace_id: str | None = None,
) -> dict[str, Any]:
    diagnosis_reader = getattr(service, "get_operations_diagnosis", None)
    if callable(diagnosis_reader):
        diagnosis_payload = _coerce_payload(
            _invoke(
                lambda: diagnosis_reader(
                    mission_id,
                    task_id=task_id,
                    module=module,
                    trace_id=trace_id,
                )
            )
        )
        if isinstance(diagnosis_payload, dict):
            return diagnosis_payload
    summary_payload = _coerce_payload(
        _invoke(
            lambda: service.get_operations_summary(
                mission_id,
                task_id=task_id,
                module=module,
                trace_id=trace_id,
            )
        )
    )
    return _extract_operations_diagnosis_payload(summary_payload)


def _read_optional_payload(loader: Callable[[], Any]) -> Any | None:
    try:
        return _coerce_payload(_invoke(loader))
    except HTTPException as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            return None
        raise


def _extract_task_node(task_tree_payload: Any, task_id: str) -> dict[str, Any] | None:
    if not isinstance(task_tree_payload, dict):
        return None
    nodes = task_tree_payload.get("nodes")
    return _find_in_collection(nodes, key="task_id", value=task_id)


def _find_in_collection(values: Any, *, key: str, value: str) -> dict[str, Any] | None:
    if not isinstance(values, list | tuple):
        return None
    for item in values:
        if isinstance(item, dict) and item.get(key) == value:
            return item
    return None


def _coerce_sequence(values: Any) -> list[dict[str, Any]]:
    if not isinstance(values, list | tuple):
        return []
    return [item for item in values if isinstance(item, dict)]


def _coerce_str_sequence(values: Any) -> tuple[str, ...]:
    if not isinstance(values, list | tuple):
        return ()
    return tuple(item for item in values if isinstance(item, str))


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


def _invoke(operation: Callable[[], T]) -> T:
    try:
        return operation()
    except (ApiMissionNotFoundError, RuntimeMissionNotFoundError) as exc:
        raise _not_found(exc) from exc
    except MissionServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (ApiMissionControlError, RuntimeMissionControlError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


def _build_sse_messages(
    *,
    service: MissionApiService,
    mission_id: str,
    timeline: tuple[Any, ...] | list[Any],
    last_event_id: str | None,
) -> tuple[str, ...]:
    messages, _ = _resolve_sse_replay(
        service=service,
        mission_id=mission_id,
        timeline=timeline,
        last_event_id=last_event_id,
    )
    return messages


def _build_observation_stream_response(
    *,
    service: MissionApiService,
    mission_id: str,
    request: Request,
    surface: ObservationSurface,
    once: bool,
) -> StreamingResponse:
    return StreamingResponse(
        _stream_observation_messages(
            service=service,
            mission_id=mission_id,
            request=request,
            surface=surface,
            once=once,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _read_observation_snapshot(
    *,
    service: MissionApiService,
    mission_id: str,
    surface: ObservationSurface,
) -> Any:
    if surface == "stages":
        return _coerce_payload(_invoke(lambda: service.get_stage_statuses(mission_id)))
    if surface == "artifact-library":
        return _coerce_payload(_invoke(lambda: service.list_artifact_library(mission_id)))
    if surface == "execution":
        return _coerce_payload(_invoke(lambda: service.get_execution_summary(mission_id)))
    if surface == "reviews":
        return _coerce_payload(_invoke(lambda: service.get_reviews_summary(mission_id)))
    return _coerce_payload(_invoke(lambda: service.get_integrity_summary(mission_id)))


def _resolve_sse_replay(
    *,
    service: MissionApiService,
    mission_id: str,
    timeline: tuple[Any, ...] | list[Any],
    last_event_id: str | None,
) -> tuple[tuple[str, ...], int]:
    normalized_timeline = tuple(timeline)
    latest_event_id = 0
    if normalized_timeline:
        latest_event_id = int(getattr(normalized_timeline[-1], "event_id", 0))

    if last_event_id is None:
        return tuple(_encode_sse_event(event) for event in normalized_timeline), latest_event_id

    try:
        cursor = int(last_event_id)
    except ValueError:
        return (_encode_snapshot_event(service, mission_id, normalized_timeline),), latest_event_id

    if cursor < 0 or cursor > latest_event_id:
        return (_encode_snapshot_event(service, mission_id, normalized_timeline),), latest_event_id

    return (
        tuple(
            _encode_sse_event(event)
            for event in normalized_timeline
            if int(getattr(event, "event_id", 0)) > cursor
        ),
        latest_event_id,
    )


async def _stream_observation_messages(
    *,
    service: MissionApiService,
    mission_id: str,
    request: Request,
    surface: ObservationSurface,
    once: bool = False,
) -> AsyncIterator[str]:
    timeline = _invoke(lambda: service.get_timeline(mission_id))
    latest_event_id = int(getattr(timeline[-1], "event_id", 0)) if timeline else 0
    yield _encode_sse_frame(
        event_id=latest_event_id,
        event_type=f"observation:{surface}",
        payload={
            "surface": surface,
            "source_event_id": latest_event_id,
            "snapshot": _read_observation_snapshot(
                service=service,
                mission_id=mission_id,
                surface=surface,
            ),
        },
    )
    if once:
        return

    subscription = _invoke(lambda: service.subscribe_events(mission_id))
    try:
        while True:
            if await request.is_disconnected():
                break
            try:
                event = await subscription.receive(timeout=0.25)
            except TimeoutError:
                continue
            source_event_id = int(getattr(event, "event_id", 0))
            yield _encode_sse_frame(
                event_id=source_event_id,
                event_type=f"observation:{surface}",
                payload={
                    "surface": surface,
                    "source_event_id": source_event_id,
                    "source_event_type": getattr(event, "event_type", "unknown"),
                    "snapshot": _read_observation_snapshot(
                        service=service,
                        mission_id=mission_id,
                        surface=surface,
                    ),
                },
            )
    finally:
        subscription.close()


async def _stream_sse_messages(
    *,
    service: MissionApiService,
    mission_id: str,
    request: Request,
    last_event_id: str | None,
    once: bool = False,
) -> AsyncIterator[str]:
    timeline = _invoke(lambda: service.get_timeline(mission_id))
    replay_messages, last_seen_event_id = _resolve_sse_replay(
        service=service,
        mission_id=mission_id,
        timeline=timeline,
        last_event_id=last_event_id,
    )
    for message in replay_messages:
        yield message
    if once:
        return

    subscription = _invoke(lambda: service.subscribe_events(mission_id))
    try:
        while True:
            if await request.is_disconnected():
                break
            try:
                event = await subscription.receive(timeout=0.25)
            except TimeoutError:
                continue
            event_id = int(getattr(event, "event_id", 0))
            if event_id <= last_seen_event_id:
                continue
            last_seen_event_id = event_id
            yield _encode_sse_event(event)
    finally:
        subscription.close()


def _encode_snapshot_event(
    service: MissionApiService,
    mission_id: str,
    timeline: tuple[Any, ...],
) -> str:
    latest_event_id = 0
    if timeline:
        latest_event_id = int(getattr(timeline[-1], "event_id", 0))
    return _encode_sse_frame(
        event_id=latest_event_id + 1,
        event_type="mission:snapshot",
        payload={
            "mission": _coerce_payload(_invoke(lambda: service.get_mission(mission_id))),
            "reason": "gap_too_large",
        },
    )


def _encode_sse_event(event: Any) -> str:
    return _encode_sse_frame(
        event_id=int(event.event_id),
        event_type=str(event.event_type),
        payload=_coerce_payload(event.payload),
    )


def _encode_sse_frame(
    *,
    event_id: int,
    event_type: str,
    payload: Any,
) -> str:
    serialized = json.dumps(jsonable_encoder(payload), ensure_ascii=False)
    return f"id: {event_id}\nevent: {event_type}\ndata: {serialized}\n\n"

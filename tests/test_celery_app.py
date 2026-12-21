from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import delete

from operations_automation_hub.celery_app import run_job_decisions_task
from operations_automation_hub.database import SessionLocal
from operations_automation_hub.models.job import JobModel
from operations_automation_hub.models.request import RequestModel
from operations_automation_hub.repositories.job_repository import JobRepository
from operations_automation_hub.repositories.request_repository import RequestRepository
from operations_automation_hub.schemas.job import JobStatus
from operations_automation_hub.schemas.request import RequestStatus
from operations_automation_hub.services.request_decision import DecisionReason, ScoringStatus


def test_run_job_decisions_task_restores_payload_types():
    job_id = uuid4()
    request_id = uuid4()
    with patch("operations_automation_hub.celery_app.run_job_decisions") as runner:
        run_job_decisions_task.run(
            job_id=str(job_id),
            checks_by_request_id={
                str(request_id): {
                    "inn_is_valid": True,
                    "risk_score": 85,
                    "scoring_status": ScoringStatus.DECLINED.value,
                }
            },
        )
        runner.assert_called_once()

        args = runner.call_args.kwargs
        assert args["job_id"] == job_id

        checks = args["checks_by_request_id"][request_id]
        assert checks["scoring_status"] is ScoringStatus.DECLINED
        assert checks["inn_is_valid"] is True
        assert checks["risk_score"] == 85


@pytest.mark.parametrize(
    "job_id,checks_by_request_id",
    [
        (
            "not-a-uuid",
            {},
        ),
        (
            str(uuid4()),
            {
                "not-a-uuid": {
                    "inn_is_valid": True,
                    "risk_score": 85,
                    "scoring_status": ScoringStatus.DECLINED.value,
                },
            },
        ),
        (
            str(uuid4()),
            {
                str(uuid4()): {
                    "inn_is_valid": True,
                    "risk_score": 85,
                    "scoring_status": "UNKNOWN_STATUS",
                },
            },
        ),
    ],
)
def test_run_job_decisions_task_rejects_invalid_payload(
    job_id,
    checks_by_request_id,
):
    with patch("operations_automation_hub.celery_app.run_job_decisions") as runner:
        with pytest.raises(ValueError):
            run_job_decisions_task.run(
                job_id=job_id,
                checks_by_request_id=checks_by_request_id,
            )

        runner.assert_not_called()


def test_run_job_decisions_task_passes_all_requests_to_runner():
    job_id = uuid4()
    request_id_one = uuid4()
    request_id_two = uuid4()

    with patch("operations_automation_hub.celery_app.run_job_decisions") as runner:
        run_job_decisions_task.run(
            job_id=str(job_id),
            checks_by_request_id={
                str(request_id_one): {
                    "inn_is_valid": True,
                    "risk_score": 85,
                    "scoring_status": ScoringStatus.DECLINED.value,
                },
                str(request_id_two): {
                    "inn_is_valid": True,
                    "risk_score": 20,
                    "scoring_status": ScoringStatus.DECLINED.value,
                },
            },
        )

        runner.assert_called_once()

        args = runner.call_args.kwargs["checks_by_request_id"]

        assert set(args) == {request_id_one, request_id_two}
        assert args[request_id_one]["risk_score"] == 85
        assert args[request_id_two]["risk_score"] == 20


def make_request(external_request_id: str) -> RequestModel:
    return RequestModel(
        request_id=uuid4(),
        external_request_id=external_request_id,
        client_name="Тест Тестович",
        phone="+79001234567",
        email="mail@mail.com",
        inn="841827179762",
        product_type="тест_тип_продукта",
        amount=Decimal("125000.50"),
        created_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        status=RequestStatus.NEW,
    )


@pytest.mark.integration
def test_run_job_decisions():
    job_id = uuid4()
    request = make_request(f"TEST-{uuid4()}")
    request_id = request.request_id
    request.job_id = job_id

    try:
        with SessionLocal.begin() as session:
            job = JobModel(
                job_id=job_id,
                status=JobStatus.PENDING,
                created_at=datetime(2026, 9, 12, 10, 30, tzinfo=timezone.utc),
            )
            JobRepository(session).create(job)
            RequestRepository(session).create(request)

        run_job_decisions_task.run(
            job_id=str(job_id),
            checks_by_request_id={
                str(request_id): {
                    "inn_is_valid": True,
                    "risk_score": 85,
                    "scoring_status": ScoringStatus.DECLINED.value,
                }
            },
        )

        with SessionLocal() as session:
            found = RequestRepository(session).get_by_id(request_id)

            assert found is not None
            assert found.status == RequestStatus.MANUAL_REVIEW
            assert found.decision_reason == DecisionReason.HIGH_RISK_SCORE
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(RequestModel).where(RequestModel.request_id == request_id))
            session.execute(delete(JobModel).where(JobModel.job_id == job_id))

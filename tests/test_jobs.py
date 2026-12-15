from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from operations_automation_hub.database import SessionLocal
from operations_automation_hub.main import app
from operations_automation_hub.models import RequestModel
from operations_automation_hub.models.job import JobModel
from operations_automation_hub.repositories.job_repository import JobRepository
from operations_automation_hub.repositories.request_repository import RequestRepository
from operations_automation_hub.schemas.job import JobStatus
from operations_automation_hub.schemas.request import RequestStatus
from operations_automation_hub.services.request_decision import ScoringStatus

pytestmark = pytest.mark.integration

client = TestClient(app)


@pytest.fixture()
def saved_job():
    job_id = uuid4()
    job = JobModel(
        job_id=job_id,
        status=JobStatus.PENDING,
        created_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
    )
    try:
        with SessionLocal.begin() as session:
            JobRepository(session).create(job)
        yield job
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(JobModel).where(JobModel.job_id == job_id))


@pytest.fixture()
def saved_request(saved_job):
    request_id = uuid4()
    request = RequestModel(
        request_id=request_id,
        external_request_id=f"TEST-{request_id}",
        client_name="Тест Тестович",
        phone="+79001234567",
        email="mail@mail.com",
        inn="841827179762",
        product_type="тест_тип_продукта",
        amount=Decimal("125000.50"),
        created_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        status=RequestStatus.NEW,
    )
    request.job_id = saved_job.job_id
    with SessionLocal.begin() as session:
        RequestRepository(session).create(request)
    try:
        yield request_id
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(RequestModel).where(RequestModel.request_id == request_id))


def test_get_job_returns_saved_job(saved_job):
    job_id = saved_job.job_id
    response = client.get(f"/jobs/{job_id}")
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"job_id", "status", "created_at"}
    assert data["job_id"] == str(job_id)
    assert data["status"] == "PENDING"
    parsed = datetime.fromisoformat(data["created_at"].replace("Z", "+00:00"))
    assert parsed == saved_job.created_at


def test_get_job_not_found():
    job_id = uuid4()
    response = client.get(f"/jobs/{job_id}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Job not found"}


def test_get_job_invalid_id():
    response = client.get("/jobs/not-a-uuid")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any(item["loc"] == ["path", "job_id"] for item in detail)


def test_process_job_returns_accepted(saved_job, saved_request, monkeypatch):
    job_id = saved_job.job_id
    request_id = saved_request

    # def fake_enqueue_job_decisions(*args, **kwargs):
    #     return "test-task-id"

    calls = []

    def fake_enqueue_job_decisions(job_id, checks_by_request_id):
        calls.append((job_id, checks_by_request_id))
        return "test-task-id"

    monkeypatch.setattr(
        "operations_automation_hub.main.enqueue_job_decisions",
        fake_enqueue_job_decisions,
    )

    response = client.post(
        f"/jobs/{job_id}/process",
        params={"request_id": str(request_id)},
    )
    assert response.status_code == 202, response.text
    assert response.json() == {"task_id": "test-task-id"}
    assert len(calls) == 1
    assert calls[0][0] == job_id
    assert calls[0][1] == {
        request_id: {
            "inn_is_valid": True,
            "risk_score": 85,
            "scoring_status": ScoringStatus.DECLINED,
        }
    }

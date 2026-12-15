from unittest.mock import patch
from uuid import uuid4

from operations_automation_hub.celery_app import (
    enqueue_job_decisions,
    run_job_decisions_task,
)
from operations_automation_hub.services.request_decision import ScoringStatus


def test_enqueue_job_decisions_task():
    job_id = uuid4()
    request_id_one = uuid4()
    request_id_two = uuid4()
    checks_by_request_id = {
        request_id_one: {
            "inn_is_valid": True,
            "risk_score": 85,
            "scoring_status": ScoringStatus.DECLINED,
        },
        request_id_two: {
            "inn_is_valid": True,
            "risk_score": 25,
            "scoring_status": ScoringStatus.DECLINED,
        },
    }

    with patch.object(run_job_decisions_task, "delay") as delay_mock:
        delay_mock.return_value.id = "celery-task-test-001"
        task_id = enqueue_job_decisions(job_id, checks_by_request_id)
        assert task_id == "celery-task-test-001"
        delay_mock.assert_called_once_with(
            job_id=str(job_id),
            checks_by_request_id={
                str(request_id_one): {
                    "inn_is_valid": True,
                    "risk_score": 85,
                    "scoring_status": ScoringStatus.DECLINED.value,
                },
                str(request_id_two): {
                    "inn_is_valid": True,
                    "risk_score": 25,
                    "scoring_status": ScoringStatus.DECLINED.value,
                },
            },
        )

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from operations_automation_hub.database import SessionLocal
from operations_automation_hub.models import JobModel, RequestModel
from operations_automation_hub.repositories.job_repository import JobRepository
from operations_automation_hub.repositories.request_repository import RequestRepository
from operations_automation_hub.schemas.job import JobStatus
from operations_automation_hub.schemas.request import RequestStatus

job_id = uuid4()
request_id = uuid4()

job = JobModel(
    job_id=job_id,
    status=JobStatus.PENDING,
    created_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
)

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
    job_id=job_id,
)

with SessionLocal.begin() as session:
    JobRepository(session).create(job)
    RequestRepository(session).create(request)

print(f"JOB_UUID={job_id}")
print(f"REQUEST_UUID={request_id}")

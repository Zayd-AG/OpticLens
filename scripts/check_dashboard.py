"""Read-only live API smoke against local Compose, no hosted inference."""
import os
from fastapi.testclient import TestClient
from seed_dashboard import env

env()
os.environ.setdefault("OPTITRACE_API_TOKEN","phase5-local-smoke")
from services.api.app import app

client=TestClient(app)
headers={"Authorization":"Bearer phase5-local-smoke"}
paths=["/dashboard/factories","/dashboard/overview?start=2025-12-01T00:00:00Z&end=2025-12-28T00:00:00Z",
       "/dashboard/instruments","/dashboard/ingestion","/dashboard/investigations","/dashboard/maintenance","/dashboard/technicians","/dashboard/audit"]
for path in paths:
    response=client.get(path,headers=headers)
    print(path,response.status_code,str(response.json())[:180])
    assert response.status_code==200
item=client.get('/dashboard/instruments',headers=headers).json()['items'][0]
id=item['id']
for path in [f'/dashboard/instruments/{id}',f'/dashboard/instruments/{id}/measurements?metric_code=optical_transmission&start=2025-12-01T00:00:00Z&end=2025-12-28T00:00:00Z',f'/dashboard/instruments/{id}/statistics?metric_code=optical_transmission&start=2025-12-01T00:00:00Z&end=2025-12-28T00:00:00Z',f'/dashboard/instruments/{id}/references?metric_code=optical_transmission&start=2025-12-01T00:00:00Z&end=2025-12-28T00:00:00Z',f'/dashboard/instruments/{id}/gauge?metric_code=optical_transmission&start=2025-12-01T00:00:00Z&end=2025-12-28T00:00:00Z']:
    response=client.get(path,headers=headers)
    print(path.split('?')[0],response.status_code,str(response.json())[:250])
    assert response.status_code==200

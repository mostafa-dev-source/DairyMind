
import os
import shutil

os.environ.setdefault("OMP_NUM_THREADS", "2")

import pytest
from fastapi.testclient import TestClient

from dairymind.api import create_app
from dairymind.dataset import initialize
from dairymind.forecast import Forecasts

@pytest.fixture(scope="session")
def training_fixture(tmp_path_factory):
    path = tmp_path_factory.mktemp("training") / "db.sqlite3"
    initialize(path)
    Forecasts(path)
    return path

@pytest.fixture
def db(tmp_path, training_fixture):
    path = tmp_path / "simulation.sqlite3"
    shutil.copyfile(training_fixture, path)
    shutil.copytree(training_fixture.parent / "models", tmp_path / "models")
    return path

@pytest.fixture
def client(db):
    with TestClient(create_app(db)) as test:
        yield test

def login(client, company="hayat", role="supervisor"):
    return client.post("/api/login", json={"company": company, "role": role, "password": "dairy-demo"})

def post(client, path, **body):
    response = client.post(path, json=body)
    assert response.is_success, response.text
    return response.json()

def snapshot(client):
    response = client.get("/api/snapshot")
    assert response.is_success, response.text
    return response.json()

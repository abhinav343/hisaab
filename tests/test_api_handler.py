"""The upload route end to end, with S3 and DynamoDB replaced by in-memory stand-ins."""
import json
import os
import shutil
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Dummy credentials: these tests must never reach a real account.
os.environ.update(AWS_DEFAULT_REGION="ap-south-1", AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test")
sys.path.insert(0, str(ROOT / "lambda"))

from handlers import api, common  # noqa: E402

PDF = ROOT / "web" / "demo-statement.pdf"


class FakeS3:
    def __init__(self):
        self.files = {}

    def download_file(self, _bucket, key, path):
        shutil.copy(self.files[key], path)

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.files.pop(Key)


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, Item):  # noqa: N803
        self.items[Item["id"]] = Item

    def get_item(self, Key):  # noqa: N803
        return {"Item": self.items[Key["id"]]} if Key["id"] in self.items else {}


@pytest.fixture
def cloud(monkeypatch, tmp_path):
    s3, table = FakeS3(), FakeTable()
    monkeypatch.setattr(api, "s3", s3)
    monkeypatch.setattr(api, "TMP", str(tmp_path))
    monkeypatch.setattr(common, "TABLE", table)
    return s3, table


def post(body):
    out = api.handler({"routeKey": "POST /api/analyse", "body": json.dumps(body)}, None)
    return out["statusCode"], json.loads(out["body"])


def test_real_pdf_upload_gives_a_report_and_deletes_the_pdf(cloud, tmp_path):
    s3, table = cloud
    key = f"uploads/{uuid.uuid4()}.pdf"
    s3.files[key] = PDF
    status, out = post({"key": key, "password": "hisaab2026"})
    assert status == 200
    assert round(out["report"]["summary"]["value"]) == 3394957
    assert s3.files == {} and list(tmp_path.iterdir()) == []
    saved = table.items[out["id"]]
    assert "SAMPLE" not in saved["report"] and "@" not in saved["report"]
    again = api.handler({"routeKey": "GET /api/report/{id}", "pathParameters": {"id": out["id"]}}, None)
    assert again["statusCode"] == 200


def test_wrong_password_is_a_friendly_error_and_still_deletes_the_pdf(cloud, tmp_path):
    s3, table = cloud
    key = f"uploads/{uuid.uuid4()}.pdf"
    s3.files[key] = PDF
    status, out = post({"key": key, "password": "nope"})
    assert status == 422 and "password" in out["error"].lower()
    assert s3.files == {} and table.items == {} and list(tmp_path.iterdir()) == []


def test_upload_keys_outside_the_uploads_folder_are_rejected(cloud):
    assert post({"key": "nav/120716.json"})[0] == 400

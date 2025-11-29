"""
Quick script to exercise /v1/review/snippet locally via TestClient.
Usage:
  python scripts/test_api.py
"""

import sys
sys.path.insert(0, ".")
from fastapi.testclient import TestClient
from model.service.main import app


def main():
    client = TestClient(app, raise_server_exceptions=True)
    payload = {
        "lang": "javascript",
        "code": "function findIndex(arr){ for(let i=0;i<=arr.length;i++){ if(i==arr.length) return i; } return -1; }",
        "mode": "BEGINNER",
    }
    resp = client.post("/v1/review/snippet", json=payload)
    print("status", resp.status_code)
    print(resp.text)


if __name__ == "__main__":
    main()

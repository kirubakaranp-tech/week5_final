import os

import httpx

API_URL = os.getenv("API_URL", "http://localhost:8000")
QUESTIONS = [
    ("asha", "How many days of unused earned leave can be carried forward to the next year?"),
    ("asha", "How long must a password be and how often must it be changed?"),
    ("asha", "What is the notice period for an employee in grade G4 after probation?"),
    ("ravi", "How many earned leave days does employee E017 have left?"),
    ("meena", "What total salary increase does an employee rated Outstanding get if they are also promoted?"),
]


def login(username):
    response = httpx.post(f"{API_URL}/login", data={"username": username, "password": username + "@123"})
    response.raise_for_status()
    return response.json()["access_token"]


def main():
    print("GET /health ->", httpx.get(f"{API_URL}/health").json())
    number = 0
    for username, question in QUESTIONS:
        number = number + 1
        headers = {"Authorization": f"Bearer {login(username)}"}
        response = httpx.post(f"{API_URL}/ask", json={"question": question}, headers=headers, timeout=120)
        result = response.json()
        print(f"\n{number}. [{username}, {result.get('role')}] {question}")
        print(f"   Status: {response.status_code} | Route: {result.get('route')}")
        print(f"   Answer: {result.get('answer', result.get('detail'))}")
        print(f"   Sources: {', '.join(result.get('sources', [])) or 'none'}")


if __name__ == "__main__":
    main()

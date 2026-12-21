# Usage: start the API with the load-test data (python -m app.seed.load_test), then: python ops/perf/denomination_dashboard.py [repeats]
import time, statistics, sys, httpx
B = "http://localhost:8000"
c = httpx.Client(base_url=B, timeout=600)
tok = c.post("/api/auth/login", json={"email": "load.admin@demo.sanctumsure.example", "password": "Demo-Password-2026!"}).json()["access_token"]
h = {"Authorization": f"Bearer {tok}"}
me = c.get("/api/auth/me", headers=h).json()
did = next(m["organisation_id"] for m in me["memberships"] if m["organisation_type"] == "denomination")
def t(path, n=3, **kw):
    xs = []
    for _ in range(n):
        s = time.perf_counter(); r = c.get(path, headers=h, **kw); xs.append(time.perf_counter() - s)
    print(f"{path:55s} {r.status_code} median {statistics.median(xs)*1000:7.0f} ms  max {max(xs)*1000:7.0f} ms  bytes {len(r.content)}")
    return r
r = t(f"/api/denominations/{did}/dashboard", n=int(sys.argv[1]) if len(sys.argv) > 1 else 3)
print("churches:", r.json().get("totals", {}) if r.status_code == 200 else r.text[:200])
t(f"/api/denominations/{did}/report.csv", n=1)
t(f"/api/denominations/{did}/report.xlsx", n=1)
t("/api/auth/me")

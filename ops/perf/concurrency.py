# Usage: with the demo data seeded and the API running: python ops/perf/concurrency.py
import time, statistics, httpx
from concurrent.futures import ThreadPoolExecutor
B = "http://localhost:8000"
tok = httpx.post(B + "/api/auth/login", json={"email": "church.admin@demo.sanctumsure.example", "password": "Demo-Password-2026!"}).json()["access_token"]
h = {"Authorization": f"Bearer {tok}"}
cid = next(m["organisation_id"] for m in httpx.get(B + "/api/auth/me", headers=h).json()["memberships"] if m["organisation_type"] == "church")
paths = [f"/api/churches/{cid}/dashboard", f"/api/churches/{cid}/documents", f"/api/churches/{cid}/trustees", "/api/me/notifications"]
def hit(i):
    s = time.perf_counter(); r = httpx.get(B + paths[i % len(paths)], headers=h, timeout=60); return r.status_code, time.perf_counter() - s
t0 = time.perf_counter()
with ThreadPoolExecutor(20) as ex:
    res = list(ex.map(hit, range(400)))
el = time.perf_counter() - t0
lat = sorted(x for _, x in res)
print(f"400 requests, 20 concurrent, 2 workers: {400/el:.0f} req/s, p50 {lat[200]*1000:.0f} ms, p95 {lat[380]*1000:.0f} ms, errors {sum(1 for c,_ in res if c >= 400)}")

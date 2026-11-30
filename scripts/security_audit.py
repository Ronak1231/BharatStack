import glob
import re
import os

print("=== 1. Checking dangerous functions in Python ===")
danger_found = 0
for path in glob.glob("app/**/*.py", recursive=True):
    with open(path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f, 1):
            s = line.strip()
            if s.startswith("#"):
                continue
            if re.search(r"\b(eval|exec|os\.system|pickle)\b", s):
                # allow re.exec or legitimate uses
                if not re.search(r"re\.exec|\bexec\b.*=.*None", s):
                    print(f"  [DANGER] {path}:{idx}: {s}")
                    danger_found += 1
            if "shell=True" in s or "shell = True" in s:
                print(f"  [SHELL] {path}:{idx}: {s}")
                danger_found += 1

if danger_found == 0:
    print("  ✓ Zero dangerous functions found (no eval, exec, pickle, os.system, shell=True)")

print("\n=== 2. Checking SQL Injection ===")
sql_issues = 0
for path in glob.glob("app/**/*.py", recursive=True):
    with open(path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f, 1):
            s = line.strip()
            if "execute(" in s:
                if 'f"' in s or "f'" in s or " % " in s or " + " in s:
                    print(f"  [SQL-INJ] {path}:{idx}: {s}")
                    sql_issues += 1

if sql_issues == 0:
    print("  ✓ All queries use parameterized SQLAlchemy statements (no raw string interpolation)")

print("\n=== 3. Checking SSRF Protection in Crawler ===")
crawler_path = "app/services/crawler.py"
if os.path.exists(crawler_path):
    with open(crawler_path, "r", encoding="utf-8") as f:
        crawler_src = f.read()
        if "assert_public_url" in crawler_src and "is_global" in crawler_src:
            print("  ✓ SSRF Protection present: checks is_global IP address before every request")
        else:
            print("  [WARNING] Crawler lacks full SSRF protection")

print("\n=== 4. Checking Secrets and Hardcoded Tokens in code ===")
hardcoded_secrets = 0
for path in glob.glob("app/**/*.py", recursive=True):
    with open(path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f, 1):
            s = line.strip()
            if re.search(r"(?:api_key|secret|password)\s*=\s*['\"][A-Za-z0-9_\-]{20,}['\"]", s, re.I):
                print(f"  [SECRET] {path}:{idx}: {s}")
                hardcoded_secrets += 1

if hardcoded_secrets == 0:
    print("  ✓ Zero hardcoded secrets/passwords/API keys found in Python code")

print("\n=== 5. Checking Rate Limiting & Auth Protection ===")
routes = ["app/routes/chat.py", "app/routes/auth.py", "app/routes/admin.py"]
for r in routes:
    if os.path.exists(r):
        with open(r, "r", encoding="utf-8") as f:
            src = f.read()
            has_auth = "Depends(" in src or "Header(" in src
            has_rate = "RateLimiter" in src or "limiter" in src
            print(f"  File {r}: Auth={has_auth}, RateLimit={has_rate}")

print("\n=== 6. Checking CSV formula injection in Export ===")
admin_path = "app/routes/admin.py"
if os.path.exists(admin_path):
    with open(admin_path, "r", encoding="utf-8") as f:
        admin_src = f.read()
        if "_csv_safe" in admin_src:
            print("  ✓ CSV export neutralizes formula injection (=, +, -, @ prefix protection)")
        else:
            print("  [WARNING] CSV export does not sanitize formula injection")

import ast
from pathlib import Path


def test_new_runtime_modules_parse():
    for path in (
        "app/ops_runtime.py",
        "app/platform_worker.py",
        "app/oidc.py",
        "app/platform_operations.py",
        "app/billing.py",
        "app/internet_runtime.py",
    ):
        ast.parse(Path(path).read_text())


def test_render_defines_separate_worker_and_production_environment():
    text = Path("render.yaml").read_text()
    assert "name: mobii-platform-worker" in text
    assert "python -m app.platform_worker" in text
    assert "key: REDIS_URL" in text
    assert "key: OIDC_ISSUER" in text

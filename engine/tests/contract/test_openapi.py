"""The published contract must not drift from the schemas, and the real application must fulfill it."""

import importlib.util
import json

import pytest

from voicegui.api import contract


def operations(spec: dict) -> dict:
    """(method, path) -> shape of the operation, with $ref expanded and without cosmetic names."""

    def expand(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return expand(spec["components"]["schemas"][node["$ref"].rsplit("/", 1)[-1]])
            return {k: expand(v) for k, v in node.items() if k not in ("title", "description")}
        if isinstance(node, list):
            return [expand(v) for v in node]
        return node

    out = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            params = sorted(
                (p["name"], p["in"], p.get("required", False))
                for p in op.get("parameters", [])
                if p["in"] in ("path", "query") and p["name"] != "token"
            )
            body = {k: expand(v["schema"]) for k, v in op.get("requestBody", {}).get("content", {}).items()}
            success = {
                code: {k: expand(v.get("schema", {})) for k, v in r.get("content", {}).items()}
                for code, r in op["responses"].items()
                if code.startswith("2")
            }
            out[(method, path)] = {"params": params, "body": body, "success": success}
    return out


def test_published_contract_is_current():
    assert contract.OUTPUT.read_text(encoding="utf-8") == contract.render(), "rode: make contracts"


@pytest.mark.skipif(
    importlib.util.find_spec("voicegui.api.app") is None, reason="voicegui.api.app does not exist yet"
)
def test_application_implements_the_contract():
    import tempfile
    from pathlib import Path

    from voicegui.api.app import create_app
    from voicegui.composition import build_container
    from voicegui.settings import Settings

    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(data_dir=Path(tmp), token="t", fake=True)
        real = operations(create_app(build_container(settings), settings).openapi())
    expected = operations(json.loads(contract.OUTPUT.read_text(encoding="utf-8")))
    assert set(expected) - set(real) == set(), "missing operations"
    assert {k for k in real if k[1].startswith("/api")} - set(expected) == set(), "operations outside the contract"
    for key, shape in expected.items():
        assert real[key] == shape, key

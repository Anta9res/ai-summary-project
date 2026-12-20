"""ConfigManager public behavior tests."""

import yaml

from config.config_manager import ConfigManager


def test_display_redacts_api_key(tmp_path, capsys):
    config = ConfigManager(str(tmp_path / "missing-config.yaml"))
    config.config["model"]["api_key"] = "super-secret-api-key"

    config.display()

    output = capsys.readouterr().out
    assert "super-secret-api-key" not in output
    assert "api_key: '***'" in output
    assert "name: kimi-k2.6" in output


def test_provider_selects_its_own_environment_key(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENCODE_API_KEY", "opencode-key")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dashscope-key")
    monkeypatch.setenv("API_KEY", "generic-key")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "model:\n  provider: dashscope\n  name: qwen-long\n  base_url: ''\n",
        encoding="utf-8",
    )

    config = ConfigManager(str(config_path))

    assert config.get("model.provider") == "dashscope"
    assert config.get("model.api_key") == "dashscope-key"


def test_opencode_does_not_implicitly_fallback_to_dashscope(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dashscope-key")
    monkeypatch.delenv("API_KEY", raising=False)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "model:\n  provider: opencode\n  name: kimi-k2.6\n"
        "  base_url: https://opencode.ai/zen/go/v1\n",
        encoding="utf-8",
    )

    config = ConfigManager(str(config_path))

    assert config.get("model.provider") == "opencode"
    assert config.get("model.name") == "kimi-k2.6"
    assert config.get("model.api_key") == ""


def test_empty_endpoint_override_selects_dashscope_and_its_key(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("OPENCODE_API_KEY", "opencode-key")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dashscope-key")
    config = ConfigManager(str(tmp_path / "missing.yaml"))

    config.apply_model_overrides(model="qwen-long", endpoint="")

    assert config.get("model.provider") == "dashscope"
    assert config.get("model.base_url") == ""
    assert config.get("model.api_key") == "dashscope-key"


def test_save_and_display_recursively_redact_secrets(tmp_path, capsys):
    config = ConfigManager(str(tmp_path / "missing.yaml"))
    config.config["model"]["api_key"] = "model-secret"
    config.config["paddle"] = {
        "access_token": "paddle-secret",
        "nested": {"password": "nested-secret", "region": "cn"},
    }
    saved_path = tmp_path / "saved.yaml"

    assert config.save(str(saved_path)) is True
    config.display()

    saved_text = saved_path.read_text(encoding="utf-8")
    displayed = capsys.readouterr().out
    for secret in ("model-secret", "paddle-secret", "nested-secret"):
        assert secret not in saved_text
        assert secret not in displayed
    saved = yaml.safe_load(saved_text)
    assert saved["model"]["api_key"] == ""
    assert saved["paddle"]["access_token"] == ""
    assert saved["paddle"]["nested"]["password"] == ""
    assert saved["paddle"]["nested"]["region"] == "cn"


def test_legacy_config_without_provider_infers_dashscope_from_empty_endpoint(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dashscope-key")
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    config_path = tmp_path / "legacy.yaml"
    config_path.write_text(
        "model:\n  name: qwen-long\n  base_url: ''\n",
        encoding="utf-8",
    )

    config = ConfigManager(str(config_path))

    assert config.get("model.provider") == "dashscope"
    assert config.get("model.api_key") == "dashscope-key"


def test_provider_switch_never_reuses_key_from_previous_provider(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "model:\n  provider: opencode\n  api_key: opencode-file-key\n"
        "  name: kimi-k2.6\n  base_url: https://opencode.ai/zen/go/v1\n",
        encoding="utf-8",
    )
    config = ConfigManager(str(config_path))

    config.apply_model_overrides(provider="dashscope", model="qwen-long")

    assert config.get("model.base_url") == ""
    assert config.get("model.api_key") == ""


def test_openai_provider_alias_is_normalized_for_legacy_example(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("API_KEY", "compatible-key")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "model:\n  provider: openai\n  name: custom\n"
        "  base_url: https://example.invalid/v1\n",
        encoding="utf-8",
    )

    config = ConfigManager(str(config_path))

    assert config.get("model.provider") == "openai_compatible"
    assert config.get("model.api_key") == "compatible-key"


def test_additional_common_secret_key_names_are_redacted(tmp_path, capsys):
    config = ConfigManager(str(tmp_path / "missing.yaml"))
    config.config["credentials"] = {
        "apiKey": "camel-secret",
        "private-key": "private-secret",
        "client_key": "client-secret",
        "cookie": "cookie-secret",
    }

    config.display()
    output = capsys.readouterr().out

    for secret in (
        "camel-secret", "private-secret", "client-secret", "cookie-secret"
    ):
        assert secret not in output


def test_yaml_parse_error_does_not_echo_secret_source_line(tmp_path, capsys):
    config_path = tmp_path / "broken.yaml"
    config_path.write_text(
        "model:\n  api_key: [yaml-line-secret\n",
        encoding="utf-8",
    )

    ConfigManager(str(config_path))

    output = capsys.readouterr().out
    assert "yaml-line-secret" not in output
    assert "加载配置文件失败" in output


def test_explicit_provider_uses_its_defaults_only_when_fields_are_omitted(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash-key")
    dash_config = tmp_path / "dash.yaml"
    dash_config.write_text("model:\n  provider: dashscope\n", encoding="utf-8")

    dash = ConfigManager(str(dash_config))

    assert dash.get("model.name") == "qwen-long"
    assert dash.get("model.base_url") == ""

    compatible_config = tmp_path / "compatible.yaml"
    compatible_config.write_text(
        "model:\n  provider: openai_compatible\n  name: custom\n",
        encoding="utf-8",
    )
    compatible = ConfigManager(str(compatible_config))
    is_valid, errors = compatible.validate()

    assert compatible.get("model.base_url") == ""
    assert is_valid is False
    assert any("base_url" in error for error in errors)


def test_cli_provider_switch_applies_provider_default_model(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash-key")
    config = ConfigManager(str(tmp_path / "missing.yaml"))

    config.apply_model_overrides(provider="dashscope")

    assert config.get("model.name") == "qwen-long"
    assert config.get("model.base_url") == ""


def test_kg_llm_and_embedding_routes_use_independent_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("KG_LLM_API_KEY", "kg-llm-key")
    monkeypatch.setenv("KG_EMBEDDING_API_KEY", "kg-embedding-key")
    monkeypatch.setenv("OPENCODE_API_KEY", "core-key")
    config = ConfigManager(str(tmp_path / "missing.yaml"))

    runtime = config.get_knowledge_graph_runtime()

    assert runtime["llm"]["api_key"] == "kg-llm-key"
    assert runtime["embedding"]["api_key"] == "kg-embedding-key"
    assert runtime["llm"]["base_url"]
    assert runtime["embedding"]["base_url"]
    assert runtime["llm"]["api_key"] != config.get("model.api_key")


def test_kg_route_validation_rejects_missing_embedding_key(tmp_path, monkeypatch):
    monkeypatch.setenv("KG_LLM_API_KEY", "kg-llm-key")
    monkeypatch.delenv("KG_EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    config = ConfigManager(str(tmp_path / "missing.yaml"))

    valid, errors = config.validate_knowledge_graph()

    assert valid is False
    assert any("knowledge_graph.embedding.api_key" in error for error in errors)


def test_kg_llm_cli_override_never_changes_embedding_route(tmp_path, monkeypatch):
    monkeypatch.setenv("KG_LLM_API_KEY", "llm-key")
    monkeypatch.setenv("KG_EMBEDDING_API_KEY", "embedding-key")
    config = ConfigManager(str(tmp_path / "missing.yaml"))
    before = config.get_knowledge_graph_runtime()["embedding"].copy()

    config.apply_kg_llm_overrides(
        provider="openai_compatible",
        model="custom-chat",
        endpoint="https://chat.example/v1",
    )
    runtime = config.get_knowledge_graph_runtime()

    assert runtime["llm"]["name"] == "custom-chat"
    assert runtime["llm"]["base_url"] == "https://chat.example/v1"
    assert runtime["embedding"] == before


def test_kg_routes_do_not_borrow_core_provider_key(tmp_path, monkeypatch):
    monkeypatch.delenv("KG_LLM_API_KEY", raising=False)
    monkeypatch.delenv("KG_EMBEDDING_API_KEY", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "core-dashscope-key")
    config = ConfigManager(str(tmp_path / "missing.yaml"))

    runtime = config.get_knowledge_graph_runtime()

    assert runtime["llm"]["api_key"] == ""
    assert runtime["embedding"]["api_key"] == ""


def test_kg_endpoint_only_override_infers_compatible_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("KG_LLM_API_KEY", "route-key")
    monkeypatch.setenv("KG_EMBEDDING_API_KEY", "embedding-key")
    config = ConfigManager(str(tmp_path / "missing.yaml"))

    config.apply_kg_llm_overrides(endpoint="https://custom.example/v1")

    assert config.get("knowledge_graph.llm.provider") == "openai_compatible"
    assert config.get("knowledge_graph.llm.api_key") == "route-key"


def test_embedding_provider_defaults_never_use_chat_models(tmp_path, monkeypatch):
    monkeypatch.setenv("KG_LLM_API_KEY", "llm-key")
    monkeypatch.setenv("KG_EMBEDDING_API_KEY", "embedding-key")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "knowledge_graph:\n  embedding:\n    provider: dashscope\n",
        encoding="utf-8",
    )

    config = ConfigManager(str(config_path))

    assert config.get("knowledge_graph.embedding.name") == "text-embedding-v3"
    assert config.get("knowledge_graph.embedding.name") != "qwen-plus"

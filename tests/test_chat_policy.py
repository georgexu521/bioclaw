from bioclaw_app.core.chat_policy import default_chat_policy_payload, validate_chat_policy


def test_default_chat_policy_is_valid() -> None:
    errors = validate_chat_policy(default_chat_policy_payload())
    assert errors == []


def test_chat_policy_invalid_mode() -> None:
    policy = default_chat_policy_payload()
    policy["sandbox_mode"] = "non-main"
    errors = validate_chat_policy(policy)
    assert any("sandbox_mode" in item for item in errors)

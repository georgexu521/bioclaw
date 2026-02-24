from bioclaw_app.core.chat_agent import (
    _anthropic_messages_url,
    _resolve_provider_profile,
    _openai_messages_to_anthropic,
    _openai_tools_to_anthropic,
)


def test_resolve_provider_profile() -> None:
    p1 = _resolve_provider_profile("claude-opus-4-6", "https://api.anthropic.com/v1")
    assert p1["protocol"] == "anthropic"
    assert p1["auth"] == "x-api-key"
    p2 = _resolve_provider_profile("MiniMax-M2.5", "https://api.minimax.io/anthropic")
    assert p2["protocol"] == "anthropic"
    assert p2["auth"] == "bearer"
    p3 = _resolve_provider_profile("MiniMax-M2.5", "https://api.some-gateway.com/openai/v1")
    assert p3["protocol"] == "openai"
    p4 = _resolve_provider_profile("gpt-5.1", "https://api.openai.com/v1")
    assert p4["protocol"] == "openai"


def test_anthropic_messages_url() -> None:
    assert _anthropic_messages_url("https://api.anthropic.com/v1") == "https://api.anthropic.com/v1/messages"
    assert _anthropic_messages_url("https://api.minimax.io/anthropic") == "https://api.minimax.io/anthropic/v1/messages"
    assert _anthropic_messages_url("https://api.minimax.io/anthropic/v1") == "https://api.minimax.io/anthropic/v1/messages"


def test_openai_tools_to_anthropic() -> None:
    tools = [
        {
            "type": "function",
            "function": {
                "name": "exec_command",
                "description": "run shell",
                "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}},
            },
        }
    ]
    converted = _openai_tools_to_anthropic(tools)
    assert converted[0]["name"] == "exec_command"
    assert converted[0]["description"] == "run shell"
    assert converted[0]["input_schema"]["type"] == "object"


def test_openai_messages_to_anthropic() -> None:
    messages = [
        {"role": "system", "content": "s1"},
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "exec_command", "arguments": "{\"cmd\":\"ls\"}"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "content": "{\"ok\":true}"},
    ]
    system_text, out = _openai_messages_to_anthropic(messages)
    assert system_text == "s1"
    assert out[0]["role"] == "user"
    assert out[1]["role"] == "assistant"
    assert out[1]["content"][0]["type"] == "tool_use"
    assert out[2]["content"][0]["type"] == "tool_result"

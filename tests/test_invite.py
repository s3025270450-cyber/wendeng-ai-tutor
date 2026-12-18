import json
from io import StringIO
from types import SimpleNamespace

import httpx
import pytest

import invite


def relay_log(*lines):
    return SimpleNamespace(stdout=StringIO("\n".join(lines)))


def test_report_real_limit_without_raw_logs():
    p = relay_log(
        "Requesting new quick Tunnel...", "quick tunnel provisioning failed with status 429"
    )
    with pytest.raises(invite.LinkError, match="429"):
        invite.read_url(p)
    with pytest.raises(invite.LinkError, match="主机身份"):
        invite.read_url(relay_log("Host key verification failed."), invite.ALTERNATE)
    with pytest.raises(invite.LinkError) as info:
        invite.read_url(relay_log("unexpected private terminal output"))
    assert "private terminal" not in str(info.value)


def test_no_untrusted_addresses_or_welcome_links():
    def registered(subject):
        return json.dumps({"subject": subject, "type": "run.localhost.tunnel.registered"})

    for invalid in [
        "admin.localhost.run",
        "a.lhr.life.example",
        "a.lhr.life/abc",
        "a.lhr.life:123",
    ]:
        assert invite.registered_host(registered(invalid), invite.ALTERNATE) is None
    fake_cloud = "https://not-real.trycloudflare.com.other.com"
    assert invite.registered_host(fake_cloud, invite.CLOUDFLARE) is None
    host = "test-123.app.lhr.life"
    assert (
        invite.read_url(
            relay_log("https://admin.localhost.run", "{}", registered(host)), invite.ALTERNATE
        )
        == host
    )


@pytest.mark.parametrize(
    "inputs, expected",
    [
        (["quit"], []),
        ([""], [invite.CLOUDFLARE]),
        (["2"], [invite.ALTERNATE]),
        (["1", ""], [invite.CLOUDFLARE]),
        (["", "2"], [invite.CLOUDFLARE, invite.ALTERNATE]),
    ],
)
def test_explicit_choice_before_switching(monkeypatch, inputs, expected):
    plan = iter(inputs)
    calls = []

    def fake(provider):
        calls.append(provider)
        if len(inputs) == 2 and provider == invite.CLOUDFLARE:
            raise invite.LinkError("429")

    monkeypatch.setattr("builtins.input", lambda _: next(plan))
    monkeypatch.setattr(invite.llm, "settings", lambda: ("mock", "example"))
    monkeypatch.setattr(invite, "launch", fake)
    invite.main()
    assert calls == expected


def test_readiness_requires_real_signed_out_response(monkeypatch):
    host = "test.app.lhr.life"
    results = iter(
        [
            httpx.Response(200, json={"me": "teacher"}),
            httpx.Response(401, text="gateway error"),
            httpx.Response(302),
            httpx.Response(401, json={"detail": "请输入体验码"}),
        ]
    )

    def request(url, **kwargs):
        assert url == "https://" + host + "/api/home"
        assert not kwargs["follow_redirects"]
        return next(results)

    monkeypatch.setattr(invite.httpx, "get", request)
    assert [invite.gate_ready(host) for _ in range(4)] == [False, False, False, True]


def test_relay_lifecycle_uses_ephemeral_loopback_only(monkeypatch):
    exited = []
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-placeholder")
    monkeypatch.setenv("WENDENG_DATABASE_URL", "sqlite:///not-used")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/unused")
    monkeypatch.setattr(invite, "relay_command", lambda _, port: ["relay", port])

    def spawn(cmd, **kwargs):
        assert (
            not {"DEEPSEEK_API_KEY", "WENDENG_DATABASE_URL", "SSH_AUTH_SOCK"} & kwargs["env"].keys()
        )
        assert cmd[1] and cmd[1] != 8765
        return SimpleNamespace(
            stdout=StringIO("https://classroom.trycloudflare.com\n"),
            poll=lambda: None,
            terminate=lambda: exited.append(True),
            wait=lambda timeout: None,
        )

    def serve(sock, _, host):
        assert sock.getsockname()[0] == "127.0.0.1"
        assert host == "classroom.trycloudflare.com"
        raise KeyboardInterrupt

    monkeypatch.setattr(invite.subprocess, "Popen", spawn)
    monkeypatch.setattr(invite, "serve", serve)
    with pytest.raises(KeyboardInterrupt):
        invite.launch(invite.CLOUDFLARE)
    assert exited == [True]

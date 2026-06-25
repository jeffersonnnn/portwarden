import pytest

from portwarden.scanners.compose import (
    PortSpecError,
    PublishedPort,
    interpolate,
    parse_port_spec,
)


def hosts(spec, env=None):
    return [p.host_port for p in parse_port_spec(spec, env or {})]


def test_simple_mapping():
    assert parse_port_spec("8080:80", {}) == [PublishedPort(8080, 80)]


def test_container_only_ports_are_ignored():
    assert parse_port_spec("80", {}) == []
    assert parse_port_spec(3000, {}) == []
    assert parse_port_spec("127.0.0.1::80", {}) == []


def test_ipv4_binding_is_preserved():
    (port,) = parse_port_spec("127.0.0.1:5432:5432", {})
    assert port.host_port == 5432
    assert port.host_ip == "127.0.0.1"


def test_ipv6_binding_requires_brackets():
    (port,) = parse_port_spec("[::1]:6379:6379", {})
    assert port.host_ip == "::1"
    assert port.host_port == 6379
    with pytest.raises(PortSpecError):
        parse_port_spec("::1:6379:6379", {})


def test_protocol_suffix():
    (port,) = parse_port_spec("5353:53/udp", {})
    assert port.protocol == "udp"
    assert port.host_port == 5353


def test_port_ranges_expand():
    assert hosts("8000-8002:8000-8002") == [8000, 8001, 8002]
    ports = parse_port_spec("9090-9091:80", {})
    assert [p.container_port for p in ports] == [80, 80]


def test_mismatched_ranges_rejected():
    with pytest.raises(PortSpecError):
        parse_port_spec("8000-8002:9000-9001", {})


def test_interpolation_with_defaults():
    assert hosts("${WEB_PORT:-8080}:80") == [8080]
    assert hosts("${WEB_PORT:-8080}:80", {"WEB_PORT": "9000"}) == [9000]
    assert hosts("$API_PORT:80", {"API_PORT": "7000"}) == [7000]


def test_required_variable_missing():
    with pytest.raises(PortSpecError):
        interpolate("${DB_PORT:?must be set}", {})


def test_long_syntax():
    spec = {"target": 80, "published": "8443", "host_ip": "0.0.0.0", "protocol": "tcp"}
    (port,) = parse_port_spec(spec, {})
    assert port == PublishedPort(8443, 80, "tcp", "0.0.0.0")


def test_long_syntax_without_published_is_ignored():
    assert parse_port_spec({"target": 80}, {}) == []


def test_out_of_range_port_rejected():
    with pytest.raises(PortSpecError):
        parse_port_spec("70000:80", {})

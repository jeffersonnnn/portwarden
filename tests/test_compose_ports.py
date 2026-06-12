import pytest

from portwarden.scanners.compose import PortBinding, interpolate, parse_port_spec


def ports(bindings):
    return [b.host_port for b in bindings]


def test_container_only_port_is_not_published():
    assert parse_port_spec("80", env={}) == []
    assert parse_port_spec(80, env={}) == []


def test_simple_mapping():
    assert parse_port_spec("8080:80", env={}) == [PortBinding(8080, "tcp", None, 80)]


def test_protocol_suffix():
    (binding,) = parse_port_spec("5353:53/udp", env={})
    assert binding.protocol == "udp"
    assert binding.host_port == 5353


def test_ipv4_bind_address():
    (binding,) = parse_port_spec("127.0.0.1:5432:5432", env={})
    assert binding.host_ip == "127.0.0.1"
    assert binding.host_port == 5432


def test_ipv6_bind_address():
    (binding,) = parse_port_spec("[::1]:6379:6379", env={})
    assert binding.host_ip == "::1"
    assert binding.host_port == 6379


def test_range_expands_every_port():
    assert ports(parse_port_spec("9000-9002:9000-9002", env={})) == [9000, 9001, 9002]


def test_range_to_single_container_port():
    bindings = parse_port_spec("9000-9001:80", env={})
    assert [b.container_port for b in bindings] == [80, 80]


def test_mismatched_ranges_rejected():
    with pytest.raises(ValueError):
        parse_port_spec("9000-9002:80-81", env={})


def test_interpolation_with_default():
    assert ports(parse_port_spec("${WEB_PORT:-3000}:3000", env={})) == [3000]
    assert ports(parse_port_spec("${WEB_PORT:-3000}:3000", env={"WEB_PORT": "3100"})) == [3100]


def test_interpolation_escaped_dollar():
    assert interpolate("$$HOME", {}) == "$HOME"


def test_long_syntax():
    spec = {"target": 80, "published": "8081", "protocol": "tcp", "host_ip": "0.0.0.0"}
    assert parse_port_spec(spec, env={}) == [PortBinding(8081, "tcp", "0.0.0.0", 80)]


def test_long_syntax_without_published():
    assert parse_port_spec({"target": 80}, env={}) == []

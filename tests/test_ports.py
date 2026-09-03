import pytest

from portwarden.ports import (
    PortMapping,
    PortSpecError,
    is_valid_port,
    parse_port_spec,
    published_host_ports,
)


def test_simple_mapping():
    assert parse_port_spec("8080:80") == [PortMapping(8080, 80)]


def test_bare_container_port_is_not_published():
    mappings = parse_port_spec("80")
    assert mappings == [PortMapping(None, 80)]
    assert not mappings[0].published
    assert parse_port_spec(3000) == [PortMapping(None, 3000)]


def test_protocol_suffix():
    assert parse_port_spec("5353:53/udp") == [PortMapping(5353, 53, "udp")]
    assert parse_port_spec("53/UDP") == [PortMapping(None, 53, "udp")]


def test_unknown_protocol_rejected():
    with pytest.raises(PortSpecError):
        parse_port_spec("8080:80/icmp")


def test_ipv4_host_ip():
    assert parse_port_spec("127.0.0.1:5432:5432") == [
        PortMapping(5432, 5432, "tcp", "127.0.0.1")
    ]


def test_bracketed_ipv6_host_ip():
    assert parse_port_spec("[::1]:8080:80/tcp") == [
        PortMapping(8080, 80, "tcp", "::1")
    ]


def test_unbracketed_ipv6_rejected():
    with pytest.raises(PortSpecError):
        parse_port_spec("::1:8080:80")


def test_ephemeral_host_port():
    assert parse_port_spec("127.0.0.1::80") == [
        PortMapping(None, 80, "tcp", "127.0.0.1")
    ]
    assert published_host_ports("127.0.0.1::80") == []


def test_matching_ranges():
    assert published_host_ports("9000-9002:3000-3002") == [9000, 9001, 9002]


def test_host_range_to_single_container_port_reserves_range():
    assert published_host_ports("9000-9001:80") == [9000, 9001]


def test_mismatched_ranges_rejected():
    with pytest.raises(PortSpecError):
        parse_port_spec("9000-9001:80-82")


def test_long_syntax():
    spec = {"target": 80, "published": "8081", "protocol": "tcp", "host_ip": "0.0.0.0"}
    assert parse_port_spec(spec) == [PortMapping(8081, 80, "tcp", "0.0.0.0")]
    assert parse_port_spec({"target": 80}) == [PortMapping(None, 80)]


@pytest.mark.parametrize("bad", ["", "abc", "0:80", "70000:80", "80:", True, None])
def test_invalid_specs(bad):
    with pytest.raises(PortSpecError):
        parse_port_spec(bad)


def test_is_valid_port():
    assert is_valid_port(1)
    assert is_valid_port(65535)
    assert not is_valid_port(0)
    assert not is_valid_port(True)
    assert not is_valid_port("80")

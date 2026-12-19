"""Checks that need the running GNS3 lab. Run with: pytest tests/test_live.py --live"""
import pytest
from netmiko import ConnectHandler

from netauto.render import load_intent

pytestmark = pytest.mark.live

INTENT = load_intent()


def _connect(name):
    d = INTENT["devices"][name]
    return ConnectHandler(
        device_type=d.get("platform", "cisco_ios"),
        host=d["mgmt"].split("/")[0],
        username=INTENT["lab"]["admin_user"],
        password=INTENT["lab"]["admin_secret"],
        conn_timeout=15,
    )


@pytest.mark.parametrize("name", list(INTENT["devices"]))
def test_ssh_reachable(name):
    conn = _connect(name)
    try:
        assert conn.find_prompt().strip("#>") == INTENT["devices"][name]["hostname"]
    finally:
        conn.disconnect()


def test_ospf_neighbour_is_full():
    conn = _connect("R1")
    try:
        out = conn.send_command("show ip ospf neighbor")
    finally:
        conn.disconnect()
    assert "FULL" in out, f"OSPF adjacency is not up:\n{out}"


def test_default_route_on_edge_router():
    conn = _connect("R2")
    try:
        out = conn.send_command("show ip route 0.0.0.0")
    finally:
        conn.disconnect()
    assert "172.16.0.2" in out, out


def test_switch_vlan_table():
    conn = _connect("SW1")
    try:
        out = conn.send_command("show vlan brief")
    finally:
        conn.disconnect()
    for vlan in ("10", "30"):
        assert f"{vlan} " in out
    assert "USERS" in out and "SERVERS" in out


def test_acl_blocks_users_to_servers():
    """Negative test: the policy must actually block, not just exist in the config."""
    conn = _connect("R1")
    try:
        out = conn.send_command("ping 192.168.30.10 source GigabitEthernet0/1.10 repeat 5", read_timeout=40)
    finally:
        conn.disconnect()
    assert "100 percent" not in out, f"ACL did not block users -> servers:\n{out}"


def test_users_can_reach_the_internet():
    """Needs a permissive policy on FGT1 (see README)."""
    r2 = _connect("R2")
    try:
        out = r2.send_command("ping 172.16.0.2 repeat 3", read_timeout=40)
    finally:
        r2.disconnect()
    if "100 percent" not in out:
        pytest.skip("FGT1 is not reachable yet, so the internet path is not built")
    conn = _connect("R1")
    try:
        out = conn.send_command("ping 203.0.113.1 source GigabitEthernet0/1.10 repeat 5", read_timeout=40)
    finally:
        conn.disconnect()
    assert "100 percent" in out, f"users cannot reach the internet side:\n{out}"

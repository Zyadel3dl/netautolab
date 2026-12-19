"""Offline checks on the generated configuration. These run in CI, no devices needed."""
import re

import pytest

from netauto.render import load_intent, render_all


@pytest.fixture(scope="module")
def cfgs(tmp_path_factory):
    outdir = tmp_path_factory.mktemp("build")
    return render_all(load_intent(), outdir)


def test_every_device_has_ssh(cfgs):
    for name, cfg in cfgs.items():
        assert "ip ssh version 2" in cfg, name
        assert "transport input ssh" in cfg, name
        # SSH keys are generated once during bootstrap, not on every deploy.
        assert "crypto key generate rsa" not in cfg, name


def test_vlan_gateways_on_router(cfgs):
    r1 = cfgs["R1"]
    assert "interface GigabitEthernet0/1.10" in r1
    assert "encapsulation dot1Q 10" in r1
    assert "ip address 192.168.10.1 255.255.255.0" in r1
    assert "ip address 192.168.30.1 255.255.255.0" in r1


def test_router_has_no_switchport_commands(cfgs):
    for name in ("R1", "R2"):
        assert "switchport" not in cfgs[name], f"{name} is a router"


def test_ospf_uses_wildcard_masks(cfgs):
    r1 = cfgs["R1"]
    assert "network 10.0.0.0 0.0.0.3 area 0" in r1
    assert "network 192.168.10.0 0.0.0.255 area 0" in r1
    assert "/30" not in r1


def test_default_route_and_originate(cfgs):
    r2 = cfgs["R2"]
    assert "ip route 0.0.0.0 0.0.0.0 172.16.0.2" in r2
    assert "default-information originate" in r2


def test_acl_uses_cisco_wildcards(cfgs):
    r1 = cfgs["R1"]
    assert "deny ip 192.168.10.0 0.0.0.255 192.168.30.0 0.0.0.255 log" in r1
    assert "permit ip any any" in r1
    assert "ip access-group USERS_OUT in" in r1


def test_switch_vlans_and_ports(cfgs):
    sw = cfgs["SW1"]
    assert "vlan 10" in sw and "vlan 30" in sw
    assert "switchport access vlan 10" in sw
    assert "switchport access vlan 30" in sw
    assert "switchport trunk allowed vlan 10,30" in sw


def test_no_duplicate_interfaces(cfgs):
    for name, cfg in cfgs.items():
        names = re.findall(r"^interface (\S+)$", cfg, flags=re.M)
        assert len(names) == len(set(names)), f"{name} declares an interface twice"

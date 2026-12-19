# NetAutoLab — intent-driven configs with automated assurance

Hand-typing device configuration does not scale and cannot be tested. This lab defines the
whole network once in a single YAML file, renders every device config from it with Jinja2,
pushes the result over SSH with Netmiko, and then **proves the network actually behaves**
(OSPF adjacency, VLAN table, ACL enforcement) with a pytest suite.

CI re-renders and validates every push, so a bad change to the intent fails the build before
it ever reaches a device.

```
intent/lab.yml  ──Jinja2──►  build/R1.cfg, R2.cfg, SW1.cfg  ──Netmiko──►  GNS3 devices
                                                                              │
                                                     pytest (assertions on the live devices)
```

## Topology

```mermaid
graph LR
    INET[PC-INET<br/>203.0.113.1] --- FGT1[FGT1<br/>FortiGate 7.0.13]
    FGT1 ---|172.16.0.0/30| R2[R2<br/>IOSv]
    R2 ---|10.0.0.0/30<br/>OSPF area 0| R1[R1<br/>IOSv]
    R1 ---|trunk| SW1[SW1<br/>IOSvL2]
    SW1 ---|VLAN 10| PC1[PC1<br/>192.168.10.10]
    SW1 ---|VLAN 30| PC2[PC2<br/>192.168.30.10]
```

| Link | A side | B side | Subnet |
|---|---|---|---|
| Core | R1 Gi0/0 | R2 Gi0/0 | 10.0.0.0/30 |
| Edge | R2 Gi0/1 | FGT1 port1 | 172.16.0.0/30 |
| WAN | FGT1 port2 | PC-INET | 203.0.113.0/24 |
| Access | R1 Gi0/1 | SW1 Gi0/1 | 802.1Q trunk, VLAN 10 and 30 |
| Hosts | SW1 Gi0/2 | PC1 | VLAN 10, 192.168.10.0/24 |
| Hosts | SW1 Gi0/3 | PC2 | VLAN 30, 192.168.30.0/24 |

Router-on-a-stick on R1 terminates both VLANs (`Gi0/1.10`, `Gi0/1.30`), R1 and R2 form an
OSPF area 0 adjacency, and R2 originates the default route towards the firewall.

**Out-of-band management:** every device has an extra interface on a GNS3 *Cloud* node bridged
to a host-only adapter, addressed `192.168.33.11/12/13`. That is the address the automation
connects to; it is deliberately not managed by the tooling.

## Repository layout

```
intent/lab.yml          single source of truth: VLANs, interfaces, OSPF, ACLs
templates/*.j2          Jinja2 templates, one concern per file
netauto/render.py       intent -> build/<device>.cfg  (also validates the YAML)
netauto/deploy.py       build/<device>.cfg -> device over SSH (supports --dry-run)
tests/test_render.py    offline checks, run in CI, no devices needed
tests/test_live.py      behavioural checks against the running lab (--live)
.github/workflows/ci.yml  render + validate on every push, uploads the rendered configs
```

## Quick start

1. **Build the topology** in GNS3 exactly as in the table above and start the devices.
2. **Bootstrap each device once** (the automation needs SSH before it can automate anything):

   ```
   conf t
   hostname R1
   username netadmin privilege 15 secret NetAuto2026!
   crypto key generate rsa modulus 1024
   ip ssh version 2
   line vty 0 4
    login local
    transport input ssh
   interface GigabitEthernet0/2          ! the Cloud-facing management port
    ip address 192.168.33.11 255.255.255.0
    no shutdown
   end
   write memory
   ```

   Repeat with the matching hostname and `192.168.33.12` / `.13`.

### Old IOS images and modern SSH

IOSv only offers SHA-1 key exchange, CBC ciphers and `hmac-sha1` MACs. Paramiko 5 removed SHA-1
completely, so a plain `pip install netmiko` produces a connection that fails with
`Incompatible ssh peer (no acceptable kex algorithm)`. That is why `requirements.txt` pins
`netmiko[par4]`, which keeps Paramiko on the 4.x line, and why `netauto/deploy.py` calls
`_enable_legacy_ssh()` before its first connection: those algorithms are still known to Paramiko
4, they are just no longer preferred.

3. **Render and inspect** the generated configuration before touching a device:

   ```bash
   pip install -r requirements.txt
   python -m netauto.render
   cat build/R1.cfg
   ```

4. **Deploy** (dry run first, it prints what it would send):

   ```bash
   python -m netauto.deploy all --dry-run
   python -m netauto.deploy all
   ```

5. **Prove the network works:**

   ```bash
   pytest tests/test_live.py --live -v
   ```

## What the intent file controls

| Intent key | Becomes |
|---|---|
| `vlans[]` | `vlan 10 / name USERS` on the switch, plus the matching `Gi0/1.10` subinterface and gateway on R1 |
| `devices[].interfaces[]` | physical port config, access port or 802.1Q trunk, `no switchport` only on L3 switches |
| `devices[].ospf` | `router ospf`, `network ... area 0` with correctly computed wildcard masks, `default-information originate` |
| `devices[].static_routes` | `ip route` |
| `devices[].acls` | `ip access-list extended`, Cisco wildcard masks, and the `ip access-group` applied on the right interface and direction |

Change a VLAN name or add a VLAN in `lab.yml`, re-render, redeploy: no device is touched by hand.

## Assurance tests

| Test | What it proves |
|---|---|
| `test_ssh_reachable` | every device answers on its management address |
| `test_ospf_neighbour_is_full` | the R1–R2 adjacency reached FULL |
| `test_default_route_on_edge_router` | R2 still points at the firewall |
| `test_switch_vlan_table` | VLANs 10 and 30 exist with the right names |
| `test_acl_blocks_users_to_servers` | **negative test**: the policy really blocks, it is not just present in the config |
| `test_users_can_reach_the_internet` | the path through the firewall works |

The negative test is the point of the whole exercise: a config that *contains* an ACL is not
the same as a network that *enforces* it.

## Firewall note

FGT1 is configured by hand in this version. These are the commands verified against FortiOS 7.0
in GNS3. Note that `port1` ships as `mode dhcp`, so a `set ip` on it is silently ignored until
the mode is changed to static:

```
config system interface
    edit "port1"
        set mode static
        set ip 172.16.0.2 255.255.255.252
        set allowaccess ping ssh
    next
    edit "port2"
        set ip 203.0.113.254 255.255.255.0
        set allowaccess ping
    next
end

config router static
    edit 1
        set dst 192.168.0.0 255.255.0.0
        set gateway 172.16.0.1
        set device "port1"
    next
end

config firewall policy
    edit 1
        set name "lan-to-inet"
        set srcintf "port1"
        set dstintf "port2"
        set srcaddr "all"
        set dstaddr "all"
        set action accept
        set schedule "always"
        set service "ALL"
        set nat enable
    next
end
```

`PC-INET` then takes `ip 203.0.113.1/24 203.0.113.254` in its VPCS console, which gives the
outside world an address and a way back through the firewall.

## Roadmap

- [ ] Put FGT1 under the same intent file (`fortinet.fortios`)
- [ ] SNMP polling into Prometheus + Grafana Cloud for interface and CPU dashboards
- [ ] Batfish pre-change analysis: diff the running config against the rendered one and fail on policy drift
- [ ] Second switch with a redundant trunk to exercise STP and LACP from intent

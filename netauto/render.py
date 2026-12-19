"""Render device configurations from a single YAML intent file."""
from __future__ import annotations

import ipaddress
import pathlib

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
INTENT = ROOT / "intent" / "lab.yml"
BUILD = ROOT / "build"


def _ipaddr(value: str) -> str:
    """'10.0.0.1/30' -> '10.0.0.1 255.255.255.252'"""
    iface = ipaddress.ip_interface(value)
    return f"{iface.ip} {iface.netmask}"


def _wildcard(value: str) -> str:
    net = ipaddress.ip_network(value, strict=False)
    return str(net.hostmask)


def _netaddr(value: str) -> str:
    return str(ipaddress.ip_network(value, strict=False).network_address)


def _acladdr(value: str) -> str:
    if value == "any":
        return "any"
    net = ipaddress.ip_network(value, strict=False)
    return f"{net.network_address} {net.hostmask}"


def _netmask(value: str) -> str:
    net = ipaddress.ip_network(value, strict=False)
    return str(net.netmask)


def acl_applications(device: dict) -> dict[str, list[tuple[str, str]]]:
    """{interface: [(acl_name, direction), ...]} so the ACL is applied where the interface is defined."""
    applied: dict[str, list[tuple[str, str]]] = {}
    for acl in device.get("acls", []):
        spec = acl["apply"]
        applied.setdefault(spec["interface"], []).append((acl["name"], spec["direction"]))
    return applied


def load_intent(path: pathlib.Path | None = None) -> dict:
    with open(path or INTENT, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def build_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    env.filters["ipaddr"] = _ipaddr
    env.filters["wildcard"] = _wildcard
    env.filters["netaddr"] = _netaddr
    env.filters["acladdr"] = _acladdr
    env.filters["netmask"] = _netmask
    return env


def render_all(intent: dict | None = None, outdir: pathlib.Path | None = None) -> dict[str, str]:
    intent = intent or load_intent()
    outdir = outdir or BUILD
    outdir.mkdir(parents=True, exist_ok=True)
    env = build_env()
    template = env.get_template("device.j2")
    rendered: dict[str, str] = {}
    for name, device in intent["devices"].items():
        cfg = template.render(lab=intent["lab"], vlans=intent["vlans"], d=device,
                             aclm=acl_applications(device))
        cfg = "\n".join(line.rstrip() for line in cfg.splitlines()).strip() + "\n"
        rendered[name] = cfg
        (outdir / f"{name}.cfg").write_text(cfg, encoding="utf-8")
    return rendered


if __name__ == "__main__":
    for name, cfg in render_all().items():
        print(f"--- {name}: {len(cfg.splitlines())} lines")

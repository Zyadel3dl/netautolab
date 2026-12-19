"""Push rendered configs to the live GNS3 devices over SSH."""
from __future__ import annotations

import argparse
import pathlib
import sys

from netmiko import ConnectHandler

from .render import BUILD, load_intent, render_all

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _enable_legacy_ssh() -> list[str]:
    """Old IOS images only offer sha1 KEX, CBC ciphers and hmac-sha1 MACs.

    Modern Paramiko still knows these algorithms but no longer prefers them, so
    they have to be appended to the preferred lists before the first connection.
    """
    try:
        from paramiko import Transport
    except ImportError:
        return []
    wanted = (
        ("_preferred_kex", "_kex_info",
         ("diffie-hellman-group14-sha1", "diffie-hellman-group-exchange-sha1",
          "diffie-hellman-group1-sha1")),
        ("_preferred_ciphers", "_cipher_info",
         ("aes128-cbc", "aes192-cbc", "aes256-cbc", "3des-cbc")),
        ("_preferred_macs", "_mac_info", ("hmac-sha1", "hmac-sha1-96")),
        ("_preferred_keys", "_key_info", ("ssh-rsa",)),
    )
    added: list[str] = []
    for pref_attr, info_attr, algs in wanted:
        pref = tuple(getattr(Transport, pref_attr, ()))
        known = getattr(Transport, info_attr, {})
        for alg in algs:
            if alg in known and alg not in pref:
                pref += (alg,)
                added.append(alg)
        setattr(Transport, pref_attr, pref)
    return added


def _host(device: dict) -> str:
    return device["mgmt"].split("/")[0]


def push(name: str, device: dict, lab: dict, dry_run: bool = False) -> None:
    cfg_file = BUILD / f"{name}.cfg"
    if not cfg_file.exists():
        raise SystemExit(f"missing {cfg_file}, run: python -m netauto.render")
    lines = [l for l in cfg_file.read_text(encoding="utf-8").splitlines() if l.strip() and l.strip() != "!"]
    print(f"[{name}] {len(lines)} config lines -> {_host(device)}")
    if dry_run:
        return
    conn = ConnectHandler(
        device_type=device.get("platform", "cisco_ios"),
        host=_host(device),
        username=lab["admin_user"],
        password=lab["admin_secret"],
        fast_cli=False,
        conn_timeout=20,
    )
    try:
        out = conn.send_config_set(lines, cmd_verify=False)
        print(out[-1500:])
        conn.save_config()
        print(f"[{name}] deployed and saved")
    finally:
        conn.disconnect()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("device", nargs="?", help="device name from intent, or 'all'")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--render", action="store_true", help="re-render before pushing")
    args = ap.parse_args(argv)

    if not args.dry_run:
        added = _enable_legacy_ssh()
        if added:
            print(f"enabled legacy ssh algorithms: {', '.join(added)}")

    intent = load_intent()
    if args.render:
        render_all(intent)
    target = args.device or "all"
    names = list(intent["devices"]) if target == "all" else [target]
    for name in names:
        if name not in intent["devices"]:
            print(f"unknown device {name}", file=sys.stderr)
            return 2
        push(name, intent["devices"][name], intent["lab"], args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

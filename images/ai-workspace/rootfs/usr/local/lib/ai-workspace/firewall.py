"""Outbound rules: the internet is allowed, every private network is not.

The rules live in the container's own network namespace. init.py loads them before anything else
runs and then gives up NET_ADMIN for good, so no process in the container can change them.
"""

import ipaddress
import re
import subprocess

# Private, shared (Tailscale uses 100.64.0.0/10), link-local (cloud metadata), and translation ranges.
BLOCKED = """
0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.168.0.0/16 198.18.0.0/15
224.0.0.0/4 240.0.0.0/4 ::ffff:0:0/96 64:ff9b::/96 64:ff9b:1::/48 2002::/16 fc00::/7 fe80::/10 fec0::/10 ff00::/8
""".split()

WEB_PORTS = "22, 80, 443"


def networks(text):
    """Parses "10.0.0.5:5432, 192.168.1.0/24, [fd00::1]:443" into (network, port or None)."""
    result = []
    for item in re.split(r"[\s,]+", text.strip()):
        if not item:
            continue
        match = re.fullmatch(r"\[([0-9a-fA-F:]+(?:/\d+)?)\](?::(\d+))?|([\d.]+(?:/\d+)?)(?::(\d+))?|([0-9a-fA-F:]+(?:/\d+)?)", item)
        if not match:
            raise ValueError(f"not an address: {item}")
        address = match[1] or match[3] or match[5]
        port = match[2] or match[4]
        if port and not 0 < int(port) < 65536:
            raise ValueError(f"not a port: {item}")
        result.append((ipaddress.ip_network(address, strict=False), int(port) if port else None))
    return result


def resolvers(resolv_conf):
    """DNS servers that are asked from inside this network namespace.

    On a user-defined network Docker answers on 127.0.0.11 and forwards from here to the servers
    it lists as ExtServers, except for the ones marked host(...), which it asks from the host.
    """
    found = re.findall(r"^nameserver\s+(\S+)", resolv_conf, re.M)
    for line in re.findall(r"^#\s*ExtServers:\s*\[(.*)\]", resolv_conf, re.M):
        found += [server for server in line.split() if not server.startswith("host(")]
    result = []
    for server in found:
        try:
            address = ipaddress.ip_address(server.split("%")[0])
        except ValueError:
            continue
        if not address.is_loopback and address not in result:
            result.append(address)
    return result


def family(network):
    return "ip" if network.version == 4 else "ip6"


def ruleset(mode, allow, block, dns):
    """mode: "internet" allows every public address, "web" only SSH, HTTP and HTTPS to them."""
    if mode not in ("internet", "web"):
        raise ValueError(f"unknown outbound mode: {mode}")
    rules = ['oifname "lo" accept', "ct state established,related accept"]
    for server in dns:
        rules += [f"{family(server)} daddr {server} {protocol} dport 53 accept" for protocol in ("udp", "tcp")]
    # IPv6 needs neighbour discovery to work at all.
    rules.append("icmpv6 type { nd-neighbor-solicit, nd-neighbor-advert, nd-router-solicit } accept")
    for network, port in allow:
        rules.append(f"{family(network)} daddr {network}" + (f" tcp dport {port}" if port else "") + " accept")
    blocked = [(ipaddress.ip_network(item), None) for item in BLOCKED] + block
    for network, port in blocked:
        rules.append(f"{family(network)} daddr {network}" + (f" tcp dport {port}" if port else "") + " counter goto refuse")
    if mode == "web":
        rules += [f"tcp dport {{ {WEB_PORTS} }} accept", "udp dport 443 accept", "counter goto refuse"]
    body = "\n".join(f"    {rule}" for rule in rules)
    return f"""table inet ai_workspace
delete table inet ai_workspace
table inet ai_workspace {{
  chain refuse {{
    meta l4proto tcp reject with tcp reset
    reject with icmpx admin-prohibited
  }}
  chain output {{
    type filter hook output priority filter; policy accept;
{body}
  }}
  chain forward {{
    type filter hook forward priority filter; policy drop;
  }}
}}
"""


def apply(mode, allow, block):
    with open("/etc/resolv.conf") as file:
        dns = resolvers(file.read())
    rules = ruleset(mode, networks(allow), networks(block), dns)
    subprocess.run(["nft", "-f", "-"], input=rules, text=True, check=True)

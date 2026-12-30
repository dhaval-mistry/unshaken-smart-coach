"""Check on a temporary server that apps can't reach its SSH or AWS sign-in."""

import subprocess
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SERVER_IMAGE, APP_IMAGE = "docker:29-dind", "alpine:3.22"
AWS, OTHER = "169.254.169.254", "169.254.169.253"
LISTEN = "nc -lk -p 80 -e true & nc -lk -p 22 -e true & wait"


def docker(*args, data=None, check=True):
    """Run Docker and return what it printed."""
    run = subprocess.run(["docker", *args], input=data, capture_output=True, timeout=180, check=check)
    return run.stdout.strip() if args[0] == "save" else run.stdout.decode().strip()


def expect(condition, problem):
    """Stop with one plain sentence when a check fails."""
    if not condition:
        raise RuntimeError(problem)


def main():
    """Compare what an app reaches before and after the rules."""
    name = f"usc-firewall-{uuid4().hex[:8]}"
    server = f"{name}-server"

    def inside(*args, **options):
        return docker("exec", "-i", server, *args, **options)

    def reached(network):
        """List the doors that an app in this network can open."""
        doors = {"AWS": (AWS, 80), "server SSH": (address, 22), "other SSH": (OTHER, 22), "web": (OTHER, 80)}
        tries = "; ".join(f"nc -z -w 2 {host} {port} && echo '{door}'" for door, (host, port) in doors.items())
        return set(inside("docker", "run", "--rm", "--network", network, APP_IMAGE, "sh", "-c", f"{tries}; true").splitlines())

    try:
        # Its own small network, so the stand-in can have the real AWS address.
        docker("network", "create", "--subnet", "169.254.169.0/24", name)
        for host in (AWS, OTHER):
            docker("run", "-d", "--init", "--name", f"{name}-{host[-3:]}", "--network", name, "--ip", host, APP_IMAGE, "sh", "-c", LISTEN)
        docker("run", "-d", "--privileged", "--name", server, "--network", name, "-e", "DOCKER_TLS_CERTDIR=", SERVER_IMAGE)
        for _ in range(60):
            if inside("docker", "info", "-f", "{{.ServerVersion}}", check=False):
                break
            time.sleep(1)
        inside("docker", "load", "-q", data=docker("save", APP_IMAGE))
        inside("docker", "network", "create", "apps")
        docker("exec", "-d", server, "sh", "-c", LISTEN)
        address = inside("hostname", "-i").split()[0]

        everything = {"AWS", "server SSH", "other SSH", "web"}
        for network in ("apps", "bridge"):
            expect(reached(network) == everything, "The test itself is wrong: a door is closed before the rules")
        rules = (ROOT / "deploy/firewall/app-firewall.sh").read_bytes()
        for _ in range(2):  # Every update installs them again.
            inside("sh", "-s", data=rules)
        for network in ("apps", "bridge"):
            expect(reached(network) == {"other SSH", "web"}, f"The rules are wrong in the network {network}")
        expect(inside("iptables", "-t", "raw", "-S", "PREROUTING").count("-j APPS") == 2, "The rules are there twice")
        inside("nc", "-z", "-w", "2", AWS, "80")
        docker("exec", f"{name}-{OTHER[-3:]}", "nc", "-z", "-w", "2", address, "22")
        print("PASS: Apps can't reach the server's SSH or AWS sign-in. Everything else still works.")
    finally:
        parts = docker("ps", "-aq", "--filter", f"name={name}", check=False).split()
        if parts:
            docker("rm", "-fv", *parts, check=False)
        docker("network", "rm", name, check=False)


if __name__ == "__main__":
    main()

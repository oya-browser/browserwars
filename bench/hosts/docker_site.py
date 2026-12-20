"""Provision a digest-pinned WebArena container exclusively for the current trial."""

import asyncio
import os
import re
import shutil
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx

from constants import (
    ARENA_IMAGE,
    ARENA_ORIGIN,
    DOCKER_TIMEOUT,
    POLL_INTERVAL,
    PULL_TIMEOUT,
    RESET_TIMEOUT,
)
from relay import OriginMismatch, Relay, client_for, ready


# supervisorctl status exits 3 for both normal and abnormal completion. The
# pinned image's Supervisor API reports the initializer's actual exit code.
INIT_STATUS = """
from supervisor.childutils import getRPCInterface
server = getRPCInterface({"SUPERVISOR_SERVER_URL": "unix:///run/supervisord.sock"})
job = server.supervisor.getProcessInfo("env-ctrl-init")
print(job["statename"], job["exitstatus"])
"""
INIT_SUCCESS = "EXITED 0"
INIT_ACTIVE = {"STARTING", "RUNNING"}


class SetupError(Exception):
    """Only fixed, safe messages reach the user. Docker output stays private."""


async def command(*args, timeout=DOCKER_TIMEOUT):
    """Bound CLI work and reap the subprocess even on task cancellation."""
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        async with asyncio.timeout(timeout):
            out, _ = await proc.communicate()
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
    if proc.returncode:
        raise SetupError("Docker command failed.")
    return out.decode().strip()


async def docker_cli():
    """A loopback mapping must belong to Docker on the same machine as this runner."""
    binary = shutil.which("docker")
    desktop = Path("/Applications/Docker.app/Contents/Resources/bin/docker")
    if not binary and desktop.is_file():
        binary = str(desktop)
    if not binary:
        raise SetupError("Install Docker and start its engine on the runner.")
    host = None if os.getenv("DOCKER_CONTEXT") else os.getenv("DOCKER_HOST")
    if not host:
        host = await command(binary, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        desktop_socket = Path.home() / ".docker/run/docker.sock"
        if (
            not os.getenv("DOCKER_CONTEXT")
            and host == "unix:///var/run/docker.sock"
            and not Path("/var/run/docker.sock").exists()
            and desktop_socket.is_socket()
        ):
            host = "unix://" + str(desktop_socket)
    if not host.startswith(("unix:///", "npipe://")):
        raise SetupError("Run the CLI on the Docker host using a local Docker context.")
    return binary, "--host", host


async def _wait_initialized(docker, container):
    """Keep the cache flush inside fixture setup, before any synthetic login or host launch."""
    while True:
        try:
            status = await command(*docker, "exec", container, "python3", "-c", INIT_STATUS)
        except SetupError:
            # The supervisor socket is absent early in boot. The outer reset deadline bounds retries.
            await asyncio.sleep(POLL_INTERVAL)
            continue
        if status == INIT_SUCCESS:
            break
        if status.partition(" ")[0] not in INIT_ACTIVE:
            raise SetupError("WebArena initialization failed.")
        await asyncio.sleep(POLL_INTERVAL)


async def _wait_service(docker, container):
    """Retry transient service startup errors under the same reset deadline as initialization."""
    while True:
        try:
            await command(*docker, "exec", container, "env-ctrl", "status")
            return
        except SetupError:
            await asyncio.sleep(POLL_INTERVAL)


async def _initialize(docker, container):
    await command(*docker, "start", container)
    mapping = await command(*docker, "port", container, "80/tcp")
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", mapping):
        raise SetupError("Expected a loopback-only WebArena port.")
    port = int(mapping.split(":")[1])
    await _wait_initialized(docker, container)
    await _wait_service(docker, container)
    mismatch = False
    try:
        async with asyncio.timeout(RESET_TIMEOUT - DOCKER_TIMEOUT):
            while True:
                try:
                    if await ready(port):
                        return port
                except OriginMismatch:
                    # During initialization the previous origin can still be visible.
                    # Retry only the original loopback endpoint, never the redirect.
                    mismatch = True
                except httpx.TransportError:
                    pass
                await asyncio.sleep(POLL_INTERVAL)
    except TimeoutError:
        if mismatch:
            raise SetupError(
                "WebArena opened a different origin. No paid trial started. "
                "Check the benchmark origin and retry."
            ) from None
        raise


async def _release(docker, name, container):
    if not container:
        # A cancelled create may have finished on the daemon after the CLI exited.
        container = await command(
            *docker,
            "ps",
            "-aq",
            "--no-trunc",
            "--filter",
            "label=browserwars.trial=" + name,
            "--filter",
            "name=^/" + name + "$",
        )
        if not container:
            return
    if not re.fullmatch("[0-9a-f]{64}", container):
        raise SetupError("Could not verify trial container ID.")
    await command(*docker, "rm", "-fv", container)


async def _remove_network(docker, name, network):
    if not network:
        network = await command(
            *docker, "network", "ls", "-q", "--no-trunc", "--filter", "label=browserwars.trial=" + name
        )
        if not network:
            return
    if not re.fullmatch("[0-9a-f]{64}", network):
        raise SetupError("Could not verify trial network ID.")
    await command(*docker, "network", "rm", network)


@asynccontextmanager
async def fresh_site(record):
    """Create from the cached image or pull on first use. Never reuse trial data."""
    docker = await docker_cli()
    name = "browserwars-" + uuid4().hex
    container = network = None
    print("Preparing a fresh WebArena site. Docker may download the image on first use.", file=sys.stderr)
    try:
        network = await command(*docker, "network", "create", "--label", "browserwars.trial=" + name, name)
        if not re.fullmatch("[0-9a-f]{64}", network):
            raise SetupError("Invalid Docker network ID.")
        container = await command(
            *docker,
            "create",
            "--network",
            network,
            "--env",
            "WA_ENV_CTRL_EXTERNAL_SITE_URL=" + ARENA_ORIGIN + "/",
            "--platform",
            "linux/amd64",
            "--pull=missing",
            "--name",
            name,
            "--label",
            "browserwars.trial=" + name,
            "--publish",
            "127.0.0.1::80",
            ARENA_IMAGE,
            timeout=PULL_TIMEOUT,
        )
        if not re.fullmatch("[0-9a-f]{64}", container):
            raise SetupError("Invalid Docker container ID.")
        print("Initializing WebArena and checking synthetic login.", file=sys.stderr)
        async with asyncio.timeout(RESET_TIMEOUT):
            port = await _initialize(docker, container)
        async with client_for(port) as client:
            print("WebArena ready. Starting the cloud trial.", file=sys.stderr)
            yield Relay(client)
    finally:
        try:
            try:
                await _release(docker, name, container)
            finally:
                await _remove_network(docker, name, network)
            print("WebArena cleanup complete.", file=sys.stderr)
        except Exception:
            record["cleanup_failed"] = True
            print("Check Docker cleanup for trial", name, file=sys.stderr)

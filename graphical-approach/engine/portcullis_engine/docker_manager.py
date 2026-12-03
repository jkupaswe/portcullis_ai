"""Docker / Memgraph container lifecycle manager.

Spins up a Memgraph Docker container with the flags specified in
engine_workflow.md, waits for Bolt readiness, and tears it down when the
analysis is finished.

Supports reusing an already-running Memgraph instance (detected via Bolt
probe) and host networking for environments where bridge networking is
unavailable.
"""

from __future__ import annotations

import logging
import platform
import shutil
import socket
import subprocess
import time
import uuid

logger = logging.getLogger(__name__)

MEMGRAPH_IMAGE = "memgraph/memgraph-mage:latest"
CONTAINER_PREFIX = "portcullis-memgraph"


class MemgraphManager:
    """Manage a disposable Memgraph Docker container.

    Parameters
    ----------
    bolt_port:
        Host port for the Memgraph Bolt protocol.
    sidecar_mode:
        When *True*, skip Docker lifecycle management and wait for an
        externally-managed Memgraph instance (e.g. a Cloud Run sidecar
        container) to become ready on ``bolt_port``.
    memgraph_host:
        Hostname of the Memgraph instance.  Defaults to ``localhost``.
    """

    def __init__(
        self,
        bolt_port: int = 7687,
        sidecar_mode: bool = False,
        memgraph_host: str = "localhost",
    ) -> None:
        self.bolt_port = bolt_port
        self.sidecar_mode = sidecar_mode
        self.memgraph_host = memgraph_host
        self.container_name = f"{CONTAINER_PREFIX}-{uuid.uuid4().hex[:8]}"
        self._started = False
        self._external = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, timeout: int = 60) -> None:
        """Start a Memgraph container, or reuse one already listening."""
        # Fast path: reuse an already-running Memgraph
        if self._bolt_is_ready():
            logger.info(
                "Memgraph already reachable on %s:%d – reusing.",
                self.memgraph_host,
                self.bolt_port,
            )
            self._external = True
            return

        if self.sidecar_mode:
            # In sidecar mode we never start Docker ourselves — just wait.
            logger.info(
                "Sidecar mode: waiting for Memgraph on %s:%d …",
                self.memgraph_host,
                self.bolt_port,
            )
            self._wait_for_bolt(timeout)
            self._external = True
            logger.info("Memgraph sidecar is ready.")
            return

        if not shutil.which("docker"):
            raise EnvironmentError(
                "Docker CLI not found on PATH. Install Docker to continue."
            )

        logger.info(
            "Starting Memgraph container %s on port %d …",
            self.container_name,
            self.bolt_port,
        )

        # --network=host only works on Linux; macOS Docker Desktop
        # requires explicit port mapping via -p.
        if platform.system() == "Linux":
            net_args = ["--network=host"]
        else:
            net_args = ["-p", f"{self.bolt_port}:7687"]

        cmd = [
            "docker",
            "run",
            "-d",
            "--name",
            self.container_name,
            *net_args,
            MEMGRAPH_IMAGE,
            f"--bolt-port=7687",
            "--storage-wal-enabled=false",
            "--storage-snapshot-interval-sec=0",
            "--storage-snapshot-retention-count=1",
            "--storage-mode=IN_MEMORY_TRANSACTIONAL",
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise RuntimeError(
                f"Failed to start Memgraph container:\n{result.stderr.strip()}"
            )
        self._started = True
        logger.debug("Container ID: %s", result.stdout.strip()[:12])

        # Wait for Bolt readiness
        self._wait_for_bolt(timeout)
        logger.info("Memgraph is ready (Bolt on localhost:%d).", self.bolt_port)

    def stop(self) -> None:
        """Stop and remove the container (unless externally managed)."""
        if self._external or not self._started:
            return
        logger.info("Destroying Memgraph container %s …", self.container_name)
        subprocess.run(
            ["docker", "rm", "-f", self.container_name],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self._started = False

    @property
    def bolt_uri(self) -> str:
        return f"bolt://{self.memgraph_host}:{self.bolt_port}"

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _bolt_is_ready(self) -> bool:
        """Return True if Memgraph is already accepting Bolt queries."""
        from neo4j import GraphDatabase

        try:
            driver = GraphDatabase.driver(self.bolt_uri, auth=("", ""))
            try:
                with driver.session() as session:
                    session.run("RETURN 1").consume()
                return True
            except Exception:
                return False
            finally:
                driver.close()
        except Exception:
            return False

    def _wait_for_bolt(self, timeout: int) -> None:
        """Block until Memgraph's Bolt endpoint is fully ready.

        A raw TCP check is not sufficient because Docker's port-forwarding
        becomes available before Memgraph finishes loading modules.
        We therefore perform a real Bolt-level handshake + trivial query
        to confirm the server is actually accepting commands.
        """
        from neo4j import GraphDatabase
        from neo4j.exceptions import ServiceUnavailable, SessionExpired

        deadline = time.monotonic() + timeout

        # Phase 1: wait for TCP port to open (fast, avoids noisy driver logs)
        tcp_ready = False
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(
                    (self.memgraph_host, self.bolt_port), timeout=2,
                ):
                    tcp_ready = True
                    break
            except OSError:
                time.sleep(0.5)

        if not tcp_ready:
            raise TimeoutError(
                f"Memgraph TCP port {self.bolt_port} never opened within {timeout}s."
            )

        # Phase 2: wait for Bolt protocol readiness (actual query)
        logger.debug("TCP port open – waiting for Bolt protocol readiness …")
        driver = GraphDatabase.driver(self.bolt_uri, auth=("", ""))
        try:
            while time.monotonic() < deadline:
                try:
                    with driver.session() as session:
                        session.run("RETURN 1").consume()
                    return  # success
                except (ServiceUnavailable, SessionExpired, OSError, Exception) as exc:
                    logger.debug("Bolt not ready yet: %s", exc)
                    time.sleep(1)
        finally:
            driver.close()

        raise TimeoutError(
            f"Memgraph did not become ready within {timeout}s on port {self.bolt_port}."
        )

"""Bounded, read-only system metadata acquisition for forensic intake."""
from __future__ import annotations

import platform
import socket
from datetime import datetime, timezone

import psutil

ACQUISITION_TOOL = "JMY-RAS"
ACQUISITION_VERSION = "0.8.0"


def collect_system_metadata() -> dict:
    """Collect a fixed allowlist of host metadata; never reads user files or secrets."""
    memory = psutil.virtual_memory()
    return {
        "schema_version": 1,
        "acquisition": {
            "tool": ACQUISITION_TOOL,
            "tool_version": ACQUISITION_VERSION,
            "acquired_at": datetime.now(timezone.utc).isoformat(),
            "source": "api-server-host",
            "mode": "read-only-system-metadata",
        },
        "system": {
            "hostname": socket.gethostname(),
            "operating_system": platform.system(),
            "os_release": platform.release(),
            "os_version": platform.version(),
            "architecture": platform.machine(),
            "processor": platform.processor(),
            "python_version": platform.python_version(),
            "cpu_count_logical": psutil.cpu_count(logical=True),
            "memory_total_bytes": memory.total,
        },
        "scope": {
            "included": [
                "hostname",
                "operating_system",
                "os_release",
                "os_version",
                "architecture",
                "processor",
                "python_version",
                "logical_cpu_count",
                "total_memory_bytes",
            ],
            "excluded": [
                "user_files",
                "environment_variables",
                "credentials",
                "process_command_lines",
                "network_payloads",
                "browser_data",
            ],
        },
    }

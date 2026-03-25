"""Xray utilities: process check, start/stop (optional)."""

from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path

from vpn_bot.config.settings import Settings

log = logging.getLogger(__name__)


class XrayUtils:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def is_process_running(self) -> bool:
        """Check if Xray process is running by executable path or port."""
        if not self._settings.xray_executable_path:
            # Fallback: check if gRPC port is open
            try:
                import socket
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(1)
                result = sock.connect_ex(("127.0.0.1", 10085))  # assuming local
                sock.close()
                return result == 0
            except Exception:
                return False

        try:
            # Check process by name/path
            proc = await asyncio.create_subprocess_exec(
                "pgrep", "-f", self._settings.xray_executable_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            return proc.returncode == 0 and bool(stdout.strip())
        except Exception:
            log.warning("Failed to check Xray process")
            return False

    async def start_xray(self) -> bool:
        """Optional: start Xray process."""
        if not self._settings.xray_executable_path:
            log.warning("XRAY_EXECUTABLE_PATH not set, cannot start")
            return False

        path = Path(self._settings.xray_executable_path)
        if not path.exists():
            log.error("Xray executable not found: %s", path)
            return False

        try:
            proc = await asyncio.create_subprocess_exec(
                str(path), "run", "-c", "/path/to/config.json",  # adjust config path
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.sleep(2)  # wait a bit
            return proc.returncode is None or proc.returncode == 0
        except Exception:
            log.exception("Failed to start Xray")
            return False

    async def stop_xray(self) -> bool:
        """Optional: stop Xray process."""
        if not self._settings.xray_executable_path:
            return False

        try:
            proc = await asyncio.create_subprocess_exec(
                "pkill", "-f", self._settings.xray_executable_path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
            return proc.returncode == 0
        except Exception:
            log.exception("Failed to stop Xray")
            return False
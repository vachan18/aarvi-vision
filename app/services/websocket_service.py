"""WebSocket Real-Time Video Streaming Pipeline ([D1] Issue #42).

Provides high-throughput bidirectional WebSocket streaming for video frames,
instant inference response push, and fallback capabilities.
"""
import asyncio
import base64
import json
import logging
import threading
import time
from typing import Any, Dict, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class RecognitionWebSocketHandler:
    """Processes incoming binary or JSON frames over WebSockets and yields recognition results."""

    def __init__(self, app_context_provider: Optional[Any] = None) -> None:
        self.app_context_provider = app_context_provider

    def process_raw_frame(self, data: bytes, client_id: str = "ws_client") -> Dict[str, Any]:
        """Decode image bytes and execute recognition pipeline."""
        start_t = time.perf_counter()

        # Decode image from binary buffer
        np_arr = np.frombuffer(data, dtype=np.uint8)
        frame_bgr = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if frame_bgr is None:
            return {"status": "error", "error": {"code": 400, "message": "Failed to decode binary image frame."}}

        from app.services.recognition_service import RecognitionService

        # Run recognition
        if self.app_context_provider:
            with self.app_context_provider():
                result = RecognitionService.recognize_faces(frame_bgr)
        else:
            result = RecognitionService.recognize_faces(frame_bgr)

        duration_ms = round((time.perf_counter() - start_t) * 1000.0, 2)
        result["latency_ms"] = duration_ms
        return result

    def process_message(self, message: Any, client_id: str = "ws_client") -> str:
        """Handle incoming WebSocket message (binary or text JSON) and return JSON string."""
        try:
            if isinstance(message, bytes):
                # Binary JPEG/WebP frame
                res = self.process_raw_frame(message, client_id=client_id)
                return json.dumps(res)
            elif isinstance(message, str):
                # JSON text message
                data = json.loads(message)
                if data.get("action") == "ping":
                    return json.dumps({"status": "pong", "timestamp": time.time()})

                image_raw = data.get("image") or data.get("frame")
                if not image_raw:
                    return json.dumps({"status": "error", "error": {"message": "Missing 'image' in payload"}})

                # Handle base64 data URL
                if "base64," in image_raw:
                    image_raw = image_raw.split("base64,")[1]

                img_bytes = base64.b64decode(image_raw)
                res = self.process_raw_frame(img_bytes, client_id=client_id)
                return json.dumps(res)
            else:
                return json.dumps({"status": "error", "error": {"message": "Unsupported message type"}})
        except Exception as exc:
            logger.exception("Error processing WebSocket frame: %s", exc)
            return json.dumps({"status": "error", "error": {"code": 500, "message": "Failed to process image frame."}})


class RecognitionWebSocketServer:
    """Standalone WebSocket server runner powered by Python's websockets library."""

    def __init__(self, host: str = "127.0.0.1", port: int = 5001, app: Optional[Any] = None) -> None:
        self.host = host
        self.port = port
        self.app = app
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self.handler = RecognitionWebSocketHandler(app_context_provider=app.app_context if app else None)

    async def _connection_handler(self, websocket) -> None:
        client_ip = getattr(websocket, "remote_address", ("unknown", 0))[0]
        logger.info("WebSocket client connected from %s", client_ip)
        try:
            async for message in websocket:
                response_json = self.handler.process_message(message, client_id=client_ip)
                await websocket.send(response_json)
        except Exception as exc:
            logger.debug("WebSocket client disconnected: %s", exc)
        finally:
            logger.info("WebSocket connection closed for %s", client_ip)

    def _run_server(self) -> None:
        import websockets

        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        async def main():
            self._server = await websockets.serve(self._connection_handler, self.host, self.port)
            self._running = True
            logger.info("Recognition WebSocket server listening on ws://%s:%d", self.host, self.port)
            await self._server.wait_closed()

        try:
            self._loop.run_until_complete(main())
        except Exception as exc:
            logger.error("WebSocket server encountered error: %s", exc)
        finally:
            self._running = False

    def start(self) -> None:
        """Start the WebSocket server in a background daemon thread."""
        if self._running:
            return
        self._thread = threading.Thread(target=self._run_server, daemon=True, name="ws-server")
        self._thread.start()
        # Wait up to 1.5s for the server loop to bind and report running
        start_wait = time.time()
        while not self._running and (time.time() - start_wait < 1.5):
            time.sleep(0.02)

    def stop(self) -> None:
        """Gracefully shut down the WebSocket server."""
        if self._server and self._loop:
            self._loop.call_soon_threadsafe(self._server.close)
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running


_global_ws_server: Optional[RecognitionWebSocketServer] = None


def get_ws_server(app: Optional[Any] = None) -> Optional[RecognitionWebSocketServer]:
    global _global_ws_server
    if _global_ws_server is None and app:
        host = app.config.get("HOST", "127.0.0.1")
        port = app.config.get("WS_PORT", 5001)
        _global_ws_server = RecognitionWebSocketServer(host=host, port=port, app=app)
    return _global_ws_server


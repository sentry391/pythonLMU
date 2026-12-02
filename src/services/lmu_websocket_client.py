"""LMU WebSocket Client"""
import asyncio
import json
from typing import Optional, Callable, Dict, Any
from loguru import logger
import websockets


class LmuWebSocketClient:
    """WebSocket client for receiving real-time LMU data"""
    
    def __init__(self, uri: str = "ws://localhost:6398"):
        self.uri = uri
        self._websocket: Optional[websockets.WebSocketClientProtocol] = None
        self._running = False
        self._callbacks: Dict[str, Callable] = {}
        
    @property
    def is_connected(self) -> bool:
        if self._websocket is None:
            return False
        # websockets v11+ uses .close_code (None = open)
        if hasattr(self._websocket, 'close_code'):
            return self._websocket.close_code is None
        # websockets v10 uses .closed
        if hasattr(self._websocket, 'closed'):
            return not self._websocket.closed
        # Fallback for older versions
        if hasattr(self._websocket, 'open'):
            return self._websocket.open
        return False
    
    async def connect(self) -> bool:
        """Connect to WebSocket server"""
        try:
            logger.info(f"[WebSocket] Attempting to connect to {self.uri}...")
            self._websocket = await websockets.connect(
                self.uri, 
                ping_interval=30,
                ping_timeout=10,
                close_timeout=5
            )
            self._running = True
            logger.info(f"[WebSocket] Connected to {self.uri}")
            return True
        except Exception as e:
            logger.warning(f"[WebSocket] Connection failed to {self.uri}: {e}")
            return False
    
    async def disconnect(self):
        """Disconnect from WebSocket server"""
        self._running = False
        if self._websocket:
            await self._websocket.close()
            self._websocket = None
            logger.info("[WebSocket] Disconnected")
    
    def on_message(self, callback: Callable[[str], None]):
        """Register callback for all messages"""
        self._callbacks['message'] = callback
    
    def on_session_info(self, callback: Callable[[Dict[str, Any]], None]):
        """Register callback for session info messages"""
        self._callbacks['session_info'] = callback
    
    def on_standings(self, callback: Callable[[list], None]):
        """Register callback for standings messages"""
        self._callbacks['standings'] = callback
    
    async def start_listening(self):
        """Start listening for messages"""
        if not self.is_connected:
            if not await self.connect():
                logger.warning("[WebSocket] Could not connect, will retry in background...")
                # Start background retry loop
                asyncio.create_task(self._background_connect())
                return
        
        await self._listen_loop()
    
    async def _background_connect(self):
        """Background connection retry"""
        for attempt in range(10):  # Max 10 attempts
            await asyncio.sleep(2)
            if await self.connect():
                logger.info(f"[WebSocket] Reconnected on attempt {attempt + 1}")
                await self._listen_loop()
                return
            logger.debug(f"[WebSocket] Reconnect attempt {attempt + 1} failed...")
        logger.warning("[WebSocket] Max reconnection attempts reached")
    
    async def _listen_loop(self):
        """Main listening loop"""
        while self._running and self.is_connected:
            try:
                message = await self._websocket.recv()
                await self._handle_message(message)
            except websockets.ConnectionClosed:
                logger.warning("[WebSocket] Connection closed, reconnecting...")
                await asyncio.sleep(2)
                await self.connect()
            except Exception as e:
                logger.error(f"[WebSocket] Error: {e}")
                await asyncio.sleep(1)
    
    async def _handle_message(self, message: str):
        """Process incoming message"""
        try:
            data = json.loads(message)
            msg_type = data.get('type', '')
            
            if msg_type == 'sessionInfo':
                if 'session_info' in self._callbacks:
                    self._callbacks['session_info'](data.get('body', {}))
            
            elif msg_type == 'standings':
                if 'standings' in self._callbacks:
                    self._callbacks['standings'](data.get('body', []))
            
            elif msg_type == 'standingsHistory':
                if 'message' in self._callbacks:
                    self._callbacks['message'](message)
            
            if 'message' in self._callbacks:
                self._callbacks['message'](message)
                
        except json.JSONDecodeError:
            logger.warning(f"[WebSocket] Invalid JSON: {message[:100]}")
        except Exception as e:
            logger.error(f"[WebSocket] Message handling error: {e}")
    
    async def send(self, message: Dict[str, Any]):
        """Send message to server"""
        if self.is_connected:
            await self._websocket.send(json.dumps(message))
    
    async def send_command(self, command: str, **kwargs):
        """Send command to server"""
        await self.send({"type": command, **kwargs})
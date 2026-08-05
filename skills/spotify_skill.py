"""
JARVIS Agent — Spotify Skill
Integration for music playback, playlist management, and discovery.
"""

import os
import json
import asyncio
import webbrowser
import http.server
import socketserver
import urllib.parse
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from typing import List, Optional, Dict, Any
from dotenv import load_dotenv

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
from core.auth import auth_manager
import config

log = get_logger(__name__)

# Scopes for Spotify Integration
SPOTIFY_SCOPES = [
    "user-library-read",
    "user-library-modify",
    "playlist-read-private",
    "playlist-modify-public",
    "playlist-modify-private",
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing"
]

class SpotifySkill(BaseSkill):
    def __init__(self):
        self._sp = None
        self._token_info = None
        self.token_path = auth_manager.get_user_data_path("spotify_token.json")

    @property
    def name(self) -> str:
        return "spotify"

    @property
    def description(self) -> str:
        return "Control Spotify: play music, search for tracks/artists, manage playlists, and get recommendations."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": [
                                "authenticate", "play", "pause", "next", "previous", 
                                "search", "create_playlist", "add_to_playlist", "get_playlists"
                            ],
                            "description": "The Spotify action to perform."
                        },
                        "query": {
                            "type": "string",
                            "description": "Search query for tracks, artists, or albums."
                        },
                        "playlist_name": {
                            "type": "string",
                            "description": "Name for a new playlist."
                        },
                        "playlist_id": {
                            "type": "string",
                            "description": "ID of an existing playlist."
                        },
                        "track_uri": {
                            "type": "string",
                            "description": "Spotify URI of the track to add or play."
                        }
                    },
                    "required": ["action"]
                }
            }
        }

    async def _authenticate(self) -> bool:
        """Handle Spotify OAuth2 authentication flow with 127.0.0.1 compliance."""
        load_dotenv()
        client_id = os.getenv("SPOTIPY_CLIENT_ID") or config.SPOTIPY_CLIENT_ID
        client_secret = os.getenv("SPOTIPY_CLIENT_SECRET") or config.SPOTIPY_CLIENT_SECRET
        redirect_uri = "http://127.0.0.1:8080/spotify/callback"

        if not client_id or not client_secret:
            return False

        sp_oauth = SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=" ".join(SPOTIFY_SCOPES),
            cache_path=self.token_path,
            open_browser=False
        )

        token_info = await asyncio.to_thread(sp_oauth.get_cached_token)
        if token_info:
            if sp_oauth.is_token_expired(token_info):
                token_info = await asyncio.to_thread(sp_oauth.refresh_access_token, token_info['refresh_token'])
            self._sp = spotipy.Spotify(auth=token_info['access_token'])
            return True

        auth_url = sp_oauth.get_authorize_url()
        log.info(f"Opening browser for Spotify authentication: {auth_url}")
        webbrowser.open(auth_url)

        code = await self._listen_for_code()
        if not code: return False

        try:
            token_info = await asyncio.to_thread(sp_oauth.get_access_token, code, as_dict=True)
            if token_info:
                self._sp = spotipy.Spotify(auth=token_info['access_token'])
                return True
            return False
        except Exception as e:
            log.error(f"Spotify OAuth error: {e}")
            return False

    async def _listen_for_code(self) -> Optional[str]:
        code = None
        class CallbackHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                nonlocal code
                query = urllib.parse.urlparse(self.path).query
                params = urllib.parse.parse_qs(query)
                code = params.get("code", [None])[0]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Auth successful. Close window.")
            def log_message(self, format, *args): pass

        server = socketserver.TCPServer(("127.0.0.1", 8080), CallbackHandler)
        timeout = 60
        start_time = asyncio.get_event_loop().time()
        while not code and (asyncio.get_event_loop().time() - start_time < timeout):
            server.handle_request()
            await asyncio.sleep(0.1)
        server.server_close()
        return code

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        action = kwargs.get("action")
        if not await self._authenticate():
            return SkillResult(success=False, data="", error="Spotify authentication failed.")

        try:
            sp = self._sp
            if action == "authenticate":
                return SkillResult(success=True, data="Spotify connected.")

            elif action == "play":
                query = kwargs.get("query")
                if query:
                    res = await asyncio.to_thread(sp.search, q=query, limit=1, type="track")
                    if res['tracks']['items']:
                        uri = res['tracks']['items'][0]['uri']
                        await asyncio.to_thread(sp.start_playback, uris=[uri])
                        return SkillResult(success=True, data=f"Playing {res['tracks']['items'][0]['name']}")
                    return SkillResult(success=False, data="", error="Track not found.")
                else:
                    await asyncio.to_thread(sp.start_playback)
                    return SkillResult(success=True, data="Resumed playback.")

            elif action == "pause":
                await asyncio.to_thread(sp.pause_playback)
                return SkillResult(success=True, data="Paused.")

            elif action == "next":
                await asyncio.to_thread(sp.next_track)
                return SkillResult(success=True, data="Skipped.")

            elif action == "search":
                query = kwargs.get("query")
                res = await asyncio.to_thread(sp.search, q=query, limit=5, type="track")
                output = [f"{t['name']} - {t['artists'][0]['name']}" for t in res['tracks']['items']]
                return SkillResult(success=True, data="\n".join(output) if output else "No results.")

            elif action == "get_playlists":
                res = await asyncio.to_thread(sp.current_user_playlists, limit=10)
                output = [p['name'] for p in res['items']]
                return SkillResult(success=True, data="\n".join(output))

            else:
                return SkillResult(success=False, data="", error=f"Unknown action: {action}")

        except Exception as e:
            return SkillResult(success=False, data="", error=f"Spotify Error: {str(e)}")

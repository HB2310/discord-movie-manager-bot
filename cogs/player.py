import time
import asyncio
import discord
import yt_dlp
from discord.ext import commands
from utils.time_parser import format_timestamp
from config import DEFAULT_SKIP_SECONDS


# yt-dlp options — extract audio stream URL without downloading
YTDL_OPTS = {
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",
}

# FFmpeg options for streaming
def build_ffmpeg_opts(start_seconds: int = 0) -> dict:
    return {
        "before_options": (
            f"-reconnect 1 -reconnect_streamed 1 "
            f"-reconnect_delay_max 5 "
            f"-ss {int(start_seconds)}"
        ),
        "options": "-vn",
    }


class MoviePlayer:
    """
    Manages audio playback for a single guild.
    Handles play, pause, resume, seek forward/back, and stop.
    """

    def __init__(self, vc: discord.VoiceClient):
        self.vc = vc
        self.stream_url: str | None = None
        self.title: str = "Unknown"
        self.duration: int = 0          # total seconds
        self.position: float = 0        # seconds offset we started from
        self.play_start_wall: float = 0 # time.time() when we hit play
        self.is_paused: bool = False
        self.paused_position: float = 0

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    async def load(self, query: str) -> bool:
        """
        Resolve a YouTube search query or URL to a direct stream URL.
        Returns True on success.
        """
        loop = asyncio.get_event_loop()
        try:
            data = await loop.run_in_executor(
                None, self._extract_info, query
            )
        except Exception as e:
            print(f"[player] yt-dlp error: {e}")
            return False

        self.stream_url = data.get("url")
        self.title = data.get("title", query)
        self.duration = data.get("duration", 0)
        return bool(self.stream_url)

    def play(self, start: float = 0):
        """Start (or restart) playback from `start` seconds."""
        if not self.stream_url:
            return
        self._stop_current()
        self.position = start
        self.is_paused = False
        self.play_start_wall = time.time()
        source = discord.FFmpegPCMAudio(
            self.stream_url, **build_ffmpeg_opts(start)
        )
        self.vc.play(source)

    def pause(self):
        if self.vc.is_playing() and not self.is_paused:
            self.paused_position = self.current_position
            self.vc.pause()
            self.is_paused = True

    def resume(self):
        if self.vc.is_paused() and self.is_paused:
            self.position = self.paused_position
            self.play_start_wall = time.time()
            self.vc.resume()
            self.is_paused = False

    def skip_forward(self, seconds: int = DEFAULT_SKIP_SECONDS):
        new_pos = min(self.current_position + seconds, self.duration or float("inf"))
        self.play(start=new_pos)

    def skip_back(self, seconds: int = DEFAULT_SKIP_SECONDS):
        new_pos = max(self.current_position - seconds, 0)
        self.play(start=new_pos)

    def seek_to(self, seconds: float):
        clamped = max(0, min(seconds, self.duration or seconds))
        self.play(start=clamped)

    def stop(self):
        self._stop_current()
        self.stream_url = None
        self.title = "Unknown"
        self.position = 0

    # ------------------------------------------------------------------ #
    # Properties                                                           #
    # ------------------------------------------------------------------ #

    @property
    def current_position(self) -> float:
        """Live position in seconds, accounting for pausing."""
        if self.is_paused:
            return self.paused_position
        if self.play_start_wall:
            return self.position + (time.time() - self.play_start_wall)
        return 0

    @property
    def status_line(self) -> str:
        state = "⏸️ Paused" if self.is_paused else "▶️ Playing"
        pos = format_timestamp(self.current_position)
        dur = format_timestamp(self.duration) if self.duration else "?"
        return f"{state} — **{self.title}** `[{pos} / {dur}]`"

    # ------------------------------------------------------------------ #
    # Internals                                                            #
    # ------------------------------------------------------------------ #

    def _stop_current(self):
        if self.vc.is_playing() or self.vc.is_paused():
            self.vc.stop()

    @staticmethod
    def _extract_info(query: str) -> dict:
        with yt_dlp.YoutubeDL(YTDL_OPTS) as ydl:
            info = ydl.extract_info(query, download=False)
            # If it's a search result, grab first entry
            if "entries" in info:
                info = info["entries"][0]
            return info


# ------------------------------------------------------------------ #
# Cog — keeps one MoviePlayer per guild                               #
# ------------------------------------------------------------------ #

class PlayerCog(commands.Cog, name="Player"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.players: dict[int, MoviePlayer] = {}  # guild_id -> MoviePlayer

    def get_player(self, guild_id: int) -> MoviePlayer | None:
        return self.players.get(guild_id)

    def create_player(self, vc: discord.VoiceClient) -> MoviePlayer:
        p = MoviePlayer(vc)
        self.players[vc.guild.id] = p
        return p

    def remove_player(self, guild_id: int):
        self.players.pop(guild_id, None)


async def setup(bot: commands.Bot):
    await bot.add_cog(PlayerCog(bot))

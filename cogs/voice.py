import io
import time
import asyncio
import struct
import discord
import whisper
import numpy as np
from discord.ext import commands
from config import WHISPER_MODEL, AUDIO_BUFFER_DURATION, MIN_AUDIO_LENGTH
from utils.time_parser import extract_time, format_timestamp
from config import DEFAULT_SKIP_SECONDS


# Load Whisper once at import time
print(f"[voice] Loading Whisper model: {WHISPER_MODEL}")
stt_model = whisper.load_model(WHISPER_MODEL)
print("[voice] Whisper ready.")


class MovieAudioSink(discord.AudioSink):
    """
    Receives raw PCM audio per user from Discord.
    Buffers it per user, then fires a callback after AUDIO_BUFFER_DURATION seconds.
    """

    def __init__(self, callback):
        super().__init__()
        self.callback = callback          # async fn(user, pcm_bytes)
        self._buffers: dict[int, bytearray] = {}
        self._timers: dict[int, asyncio.TimerHandle] = {}
        self._loop = asyncio.get_event_loop()

    def write(self, data: discord.VoiceData):
        user = data.user
        if user is None or user.bot:
            return

        uid = user.id
        if uid not in self._buffers:
            self._buffers[uid] = bytearray()

        # Discord sends 20ms stereo 48kHz 16-bit PCM
        self._buffers[uid] += data.data

        # Reset the flush timer every time we get audio
        if uid in self._timers:
            self._timers[uid].cancel()

        self._timers[uid] = self._loop.call_later(
            AUDIO_BUFFER_DURATION,
            lambda u=user: asyncio.ensure_future(self._flush(u))
        )

    async def _flush(self, user: discord.Member):
        uid = user.id
        pcm = bytes(self._buffers.pop(uid, b""))
        self._timers.pop(uid, None)

        # Ignore very short clips (background noise)
        duration = len(pcm) / (48000 * 2 * 2)  # 48kHz, stereo, 16-bit
        if duration < MIN_AUDIO_LENGTH:
            return

        await self.callback(user, pcm)

    def cleanup(self):
        for t in self._timers.values():
            t.cancel()
        self._buffers.clear()
        self._timers.clear()


def pcm_to_numpy(pcm_bytes: bytes) -> np.ndarray:
    """
    Convert raw Discord PCM (48kHz, stereo, 16-bit LE) to
    mono float32 numpy array at 16kHz (what Whisper wants).
    """
    # Parse 16-bit signed samples
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    samples /= 32768.0  # normalize to [-1, 1]

    # Stereo → mono
    if len(samples) % 2 == 0:
        samples = samples.reshape(-1, 2).mean(axis=1)

    # Downsample 48kHz → 16kHz (simple decimation by factor 3)
    samples = samples[::3]

    return samples


def transcribe(pcm_bytes: bytes) -> str:
    """Run Whisper on raw PCM bytes. Returns transcribed text."""
    audio = pcm_to_numpy(pcm_bytes)
    result = stt_model.transcribe(audio, fp16=False, language="en")
    return result["text"].strip()


class VoiceCog(commands.Cog, name="Voice"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.sinks: dict[int, MovieAudioSink] = {}  # guild_id -> sink
        self.listening: dict[int, bool] = {}         # guild_id -> active?

    # ------------------------------------------------------------------ #
    # Commands                                                             #
    # ------------------------------------------------------------------ #

    @commands.command(name="join")
    async def join(self, ctx: commands.Context):
        """Join your voice channel and start listening."""
        if not ctx.author.voice:
            return await ctx.send("❌ You need to be in a voice channel first.")

        channel = ctx.author.voice.channel

        if ctx.voice_client:
            await ctx.voice_client.move_to(channel)
        else:
            vc = await channel.connect()

        self.listening[ctx.guild.id] = True
        await self._start_sink(ctx)
        await ctx.send(f"🎙️ Joined **{channel.name}** and listening for voice commands.")

    @commands.command(name="leave")
    async def leave(self, ctx: commands.Context):
        """Leave the voice channel."""
        if ctx.voice_client:
            self._stop_sink(ctx.guild.id)
            await ctx.voice_client.disconnect()
            self.listening[ctx.guild.id] = False
            await ctx.send("👋 Left the voice channel.")
        else:
            await ctx.send("❌ I'm not in a voice channel.")

    # ------------------------------------------------------------------ #
    # Sink management                                                      #
    # ------------------------------------------------------------------ #

    async def _start_sink(self, ctx: commands.Context):
        guild_id = ctx.guild.id

        async def on_audio(user: discord.Member, pcm: bytes):
            await self._handle_audio(ctx, user, pcm)

        sink = MovieAudioSink(callback=on_audio)
        self.sinks[guild_id] = sink
        ctx.voice_client.listen(sink)

    def _stop_sink(self, guild_id: int):
        sink = self.sinks.pop(guild_id, None)
        if sink:
            sink.cleanup()

    # ------------------------------------------------------------------ #
    # Audio processing                                                     #
    # ------------------------------------------------------------------ #

    async def _handle_audio(self, ctx: commands.Context, user: discord.Member, pcm: bytes):
        """Called when we have a chunk of audio from a user. Runs STT then routes."""
        loop = asyncio.get_event_loop()

        try:
            # Run blocking Whisper in a thread pool so we don't freeze the bot
            text = await loop.run_in_executor(None, transcribe, pcm)
        except Exception as e:
            print(f"[voice] Whisper error for {user}: {e}")
            return

        if not text:
            return

        print(f"[voice] {user.display_name} said: {text}")
        await self._route_command(ctx, user, text.lower())

    # ------------------------------------------------------------------ #
    # Command routing                                                      #
    # ------------------------------------------------------------------ #

    async def _route_command(self, ctx: commands.Context, user: discord.Member, text: str):
        """Map transcribed text to player actions."""
        player_cog = self.bot.get_cog("Player")
        if not player_cog:
            return

        player = player_cog.get_player(ctx.guild.id)

        # ---- Playback controls (require active player) ----

        if any(w in text for w in ["pause", "hold on", "wait"]):
            if player:
                player.pause()
                await ctx.send(f"⏸️ Paused by **{user.display_name}** — `{player.status_line}`")
            return

        if any(w in text for w in ["resume", "continue", "unpause", "play"]):
            if player and player.is_paused:
                player.resume()
                await ctx.send(f"▶️ Resumed by **{user.display_name}**")
            return

        if any(w in text for w in ["skip", "forward", "ahead", "fast forward"]):
            if player:
                seconds = extract_time(text) or DEFAULT_SKIP_SECONDS
                player.skip_forward(seconds)
                await ctx.send(
                    f"⏩ **{user.display_name}** skipped +{seconds}s — "
                    f"`{format_timestamp(player.current_position)}`"
                )
            return

        if any(w in text for w in ["back", "rewind", "go back", "behind"]):
            if player:
                seconds = extract_time(text) or DEFAULT_SKIP_SECONDS
                player.skip_back(seconds)
                await ctx.send(
                    f"⏪ **{user.display_name}** rewound -{seconds}s — "
                    f"`{format_timestamp(player.current_position)}`"
                )
            return

        if "jump to" in text or "go to" in text or "seek to" in text:
            if player:
                seconds = extract_time(text)
                if seconds is not None:
                    player.seek_to(seconds)
                    await ctx.send(
                        f"⏭️ **{user.display_name}** jumped to "
                        f"`{format_timestamp(seconds)}`"
                    )
            return

        if any(w in text for w in ["stop", "end", "quit", "cancel"]):
            if player:
                player.stop()
                player_cog.remove_player(ctx.guild.id)
                await ctx.send(f"⏹️ Stopped by **{user.display_name}**")
            return

        if "volume up" in text or "louder" in text:
            await ctx.send("🔊 Volume up noted — adjust via your Discord client.")
            return

        if "volume down" in text or "quieter" in text:
            await ctx.send("🔉 Volume down noted — adjust via your Discord client.")
            return

        if "where are we" in text or "how far" in text or "what time" in text:
            if player:
                await ctx.send(f"🕐 {player.status_line}")
            return

        # ---- Search commands ----

        if "play" in text and player is None:
            # "play inception" → triggers a search + play
            query = text.replace("play", "").strip()
            if query:
                await ctx.send(f"🔍 **{user.display_name}** requested: *{query}* — searching...")
                await self._voice_play(ctx, query)
            return

    async def _voice_play(self, ctx: commands.Context, query: str):
        """Search YouTube and start playing — called from voice command."""
        # Delegate to the play command in commands.py via bot dispatch
        await ctx.invoke(self.bot.get_command("play"), query=query)


async def setup(bot: commands.Bot):
    await bot.add_cog(VoiceCog(bot))

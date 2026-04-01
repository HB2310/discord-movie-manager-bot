import os
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
TMDB_API_KEY = os.getenv("TMDB_API_KEY")

# Whisper model size: "tiny", "base", "small", "medium", "large"
# base = good balance of speed vs accuracy on a gaming laptop
WHISPER_MODEL = "base"

# Default seek amount in seconds when no number is spoken
DEFAULT_SKIP_SECONDS = 10

# How many seconds of silence before Whisper processes the audio
SILENCE_THRESHOLD = 1.5

# Minimum audio length (seconds) to bother running Whisper on
MIN_AUDIO_LENGTH = 0.5

# How long (seconds) to buffer a user's audio before processing
AUDIO_BUFFER_DURATION = 4

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"

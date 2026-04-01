import requests
from config import TMDB_API_KEY, TMDB_BASE_URL, TMDB_IMAGE_BASE


def search_movie(query: str) -> list[dict]:
    """Search TMDB for movies matching query. Returns list of results."""
    url = f"{TMDB_BASE_URL}/search/movie"
    params = {
        "api_key": TMDB_API_KEY,
        "query": query,
        "language": "en-US",
        "page": 1
    }
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    results = resp.json().get("results", [])
    return results[:5]  # top 5


def get_movie_details(tmdb_id: int) -> dict:
    """Get full details for a movie by TMDB ID."""
    url = f"{TMDB_BASE_URL}/movie/{tmdb_id}"
    params = {"api_key": TMDB_API_KEY, "language": "en-US"}
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    return resp.json()


def format_movie_embed_data(movie: dict) -> dict:
    """Pull out the fields we care about for a Discord embed."""
    return {
        "title": movie.get("title", "Unknown"),
        "year": movie.get("release_date", "")[:4],
        "overview": movie.get("overview", "No description."),
        "rating": movie.get("vote_average", 0),
        "poster": TMDB_IMAGE_BASE + movie["poster_path"] if movie.get("poster_path") else None,
        "id": movie.get("id"),
    }


def get_trending(time_window: str = "week") -> list[dict]:
    """Get trending movies. time_window = 'day' or 'week'."""
    url = f"{TMDB_BASE_URL}/trending/movie/{time_window}"
    params = {"api_key": TMDB_API_KEY}
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    return resp.json().get("results", [])[:5]

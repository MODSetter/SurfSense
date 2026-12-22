__all__ = ["API_URL", "GRADIUM", "MODELS", "STUDIO_URL"]

API_URL = "https://api.gradium.ai/api"
# The connection's `auth_kind`: it signs in with `x-api-key` and speaks this API.
GRADIUM = "gradium"
# Gradium's default Full-Duplex TTS model.
MODELS = ("full-duplex-tts",)
# Where its voices are picked: Gradium lists none at a route the app reads.
STUDIO_URL = "https://studio.gradium.ai/"

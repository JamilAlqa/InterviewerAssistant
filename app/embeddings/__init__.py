from app.config import get_settings
from app.embeddings.base import EMBEDDING_DIM, Embedder


def get_embedder(model: str | None = None) -> Embedder:
    """The app's embedder, chosen by the embed_model setting (default: bge-large, run locally).

    Vectors from different models cannot be compared, so changing this setting means
    re-embedding everything already stored.
    """
    from app.embeddings.local import MODEL_DIMS, LocalEmbedder

    name = model or get_settings().embed_model
    if name.startswith("amazon.titan-embed"):
        from app.embeddings.titan import TitanEmbedder

        return TitanEmbedder(model_id=name)
    if name in MODEL_DIMS:
        if MODEL_DIMS[name] != EMBEDDING_DIM:
            raise ValueError(
                f"{name} gives {MODEL_DIMS[name]} numbers per text, but the database stores "
                f"{EMBEDDING_DIM:,}; it can be evaluated, not used by the app"
            )
        return LocalEmbedder(name, dim=EMBEDDING_DIM)
    raise ValueError(f"unknown embedding model {name!r}")

# utils package
#
# The model managers load lazily, so `from utils import system_check`
# stays standard-library-only: the setup wizard imports it before any of
# Memex's own packages are installed.
__all__ = ["OllamaManager", "EmbeddingManager", "ModelInfo"]


def __getattr__(name):
    if name in __all__:
        from utils import model_manager
        return getattr(model_manager, name)
    raise AttributeError(f"module 'utils' has no attribute {name!r}")

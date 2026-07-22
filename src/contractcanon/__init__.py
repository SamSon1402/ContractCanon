"""ContractCanon — turn messy carrier contracts into one clean, validated canonical schema."""
from .schema.canonical import SCHEMA_VERSION, CanonicalContract

__version__ = "0.3.2"
__all__ = ["SCHEMA_VERSION", "CanonicalContract", "__version__"]

from abc import ABC, abstractmethod
from collections.abc import Iterator


class RegistryAdapter(ABC):
    """
    Global pluggable interface for official country business registries
    (e.g., Ecuador Supercias/SRI, Mexico DENUE, Peru SUNAT, UK Companies House, France SIRENE).
    """
    country_code: str
    source_name: str

    @abstractmethod
    def parse_file(self, file_path: str, limit: int | None = None) -> Iterator[dict]:
        """Yield normalized GoldenCompany dicts from a local CSV/Parquet registry dump."""
        raise NotImplementedError

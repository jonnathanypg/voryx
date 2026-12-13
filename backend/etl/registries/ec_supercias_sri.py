from collections.abc import Iterator
import duckdb

from etl.registries.base import RegistryAdapter
from app.services.web_enricher import normalize_phone_e164


class EcuadorSuperciasAdapter(RegistryAdapter):
    """
    Official Registry Adapter for Ecuador Supercias (bi_compania.csv) & SRI.
    Automatically classifies RUC 3rd digit 9/6 as legal_entity (LOPDP compliant).
    """
    country_code = "EC"
    source_name = "ec_supercias"

    def parse_file(self, file_path: str, limit: int | None = None) -> Iterator[dict]:
        con = duckdb.connect()
        con.execute("SET memory_limit='512MB';")
        lim_clause = f"LIMIT {limit}" if limit else ""
        query = f"""
        SELECT * FROM read_csv_auto('{file_path}', ignore_errors=true)
        {lim_clause}
        """
        rel = con.execute(query)
        cols = [d[0].lower() for d in rel.description]
        for row in rel.fetchall():
            data = dict(zip(cols, row))
            ruc = str(data.get("ruc", "")).strip()
            name = str(data.get("nombre", data.get("razon_social", ""))).strip()
            if not name:
                continue
            # LOPDP Ecuador: 3rd digit 9 (private corp) or 6 (public) = legal_entity
            entity_type = "legal_entity" if (len(ruc) >= 3 and ruc[2] in ("9", "6")) else "natural_person"
            phone = normalize_phone_e164(str(data.get("telefono", "")), "EC") if data.get("telefono") else None
            yield {
                "country_code": "EC",
                "registry_id": ruc or None,
                "entity_type": entity_type,
                "legal_name": name,
                "trade_name": name,
                "isic_code": str(data.get("ciiu_n6", data.get("ciiu", "")))[:16] or None,
                "region": data.get("provincia"),
                "city": data.get("ciudad", data.get("canton")),
                "address_normalized": data.get("calle"),
                "primary_phone_e164": phone,
                "phones_e164": [phone] if phone else [],
                "confidence_score": 0.95,
            }

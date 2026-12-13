from typing import Literal
from pydantic import BaseModel, Field
import instructor
from openai import AsyncOpenAI

from app.config import get_settings

settings = get_settings()


class CompanyClassification(BaseModel):
    isic_code: str = Field(..., description="ISIC Rev. 4 4-digit industry code, e.g. 6201")
    industry_en: str = Field(..., description="Normalized industry name in English")
    industry_es: str = Field(..., description="Normalized industry name in Spanish")
    business_model: Literal["B2B", "B2C", "B2B2C"] = Field(..., description="Primary business model")
    estimated_size: Literal["micro", "small", "medium", "enterprise"] = Field(..., description="Estimated company size")
    icp_score: int = Field(..., ge=0, le=100, description="Ideal Customer Profile score 0-100 for B2B automation/SaaS")
    summary_en: str = Field(..., description="Concise 1-2 sentence business summary in English")
    summary_es: str = Field(..., description="Concise 1-2 sentence business summary in Spanish")


async def classify_company_with_ai(
    company_name: str,
    country_code: str,
    clean_text: str,
    tech_stack: list[str] | None = None,
    provider: str | None = None,
) -> CompanyClassification:
    """
    Classify a company using OpenAI GPT or Google Gemini via API (same providers as Aikrofy).
    Uses instructor + Pydantic for guaranteed structured output.
    """
    chosen = (provider or settings.default_llm_provider).lower()
    prompt = (
        f"Analyze this company and classify it accurately for B2B lead intelligence.\n"
        f"Company: {company_name}\n"
        f"Country: {country_code}\n"
        f"Detected Tech Stack: {', '.join(tech_stack or []) or 'Unknown'}\n"
        f"Website / Profile Text:\n{clean_text[:3000]}"
    )

    if chosen == "gemini" and settings.gemini_api_key:
        from google import genai
        client = instructor.from_genai(
            genai.Client(api_key=settings.gemini_api_key),
            mode=instructor.Mode.GENAI_STRUCTURED_OUTPUTS,
        )
        return client.chat.completions.create(
            model=settings.gemini_model,
            messages=[{"role": "user", "content": prompt}],
            response_model=CompanyClassification,
        )

    if settings.openai_api_key:
        aclient = instructor.from_openai(AsyncOpenAI(api_key=settings.openai_api_key))
        return await aclient.chat.completions.create(
            model=settings.openai_model,
            temperature=0,
            messages=[
                {"role": "system", "content": "You are a precise global B2B market intelligence analyst."},
                {"role": "user", "content": prompt},
            ],
            response_model=CompanyClassification,
        )

    # Deterministic fallback when no API key is configured in local dev/tests
    return CompanyClassification(
        isic_code="7490",
        industry_en="Business Services",
        industry_es="Servicios Empresariales",
        business_model="B2B",
        estimated_size="small",
        icp_score=65,
        summary_en=f"{company_name} operates in {country_code}.",
        summary_es=f"{company_name} opera en {country_code}.",
    )


async def generate_embedding(text_input: str) -> list[float] | None:
    """Generate compact 512-dim embedding via OpenAI API (saves 66% storage on Neon Free)."""
    if not settings.openai_api_key:
        return None
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    resp = await client.embeddings.create(
        model=settings.openai_embedding_model,
        input=text_input[:4000],
        dimensions=512,
    )
    return resp.data[0].embedding

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))            # nom d'origine du fichier
    file_path: Mapped[str] = mapped_column(String(500))           # où il est stocké sur le disque
    content_type: Mapped[str | None] = mapped_column(String(100)) # application/pdf, image/png...
    page_count: Mapped[int | None] = mapped_column(Integer)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    extraction_method: Mapped[str | None] = mapped_column(String(20))  # "native" ou "ocr"
    ocr_confidence: Mapped[float | None] = mapped_column(Float)   # confiance moyenne Tesseract (0-100)

    # Classification
    category: Mapped[str | None] = mapped_column(String(50))      # facture, attestation, formulaire, autre
    category_confidence: Mapped[float | None] = mapped_column(Float)   # 0 à 1
    category_reason: Mapped[str | None] = mapped_column(Text)     # justification donnée par l'IA
    classification_method: Mapped[str | None] = mapped_column(String(30))  # llm, keywords_fallback...
    classification_time_ms: Mapped[int | None] = mapped_column(Integer)

    # Extraction des informations
    fields: Mapped[dict | None] = mapped_column(JSONB)            # champs extraits (numéro, date, montants...)
    field_checks: Mapped[list | None] = mapped_column(JSONB)      # résultats des contrôles métier
    extraction_status: Mapped[str | None] = mapped_column(String(20))  # llm, error, none
    extraction_error: Mapped[str | None] = mapped_column(Text)
    extraction_time_ms: Mapped[int | None] = mapped_column(Integer)
    llm_model: Mapped[str | None] = mapped_column(String(60))     # modèle Gemini qui a répondu

    status: Mapped[str] = mapped_column(String(20), default="uploaded")
    processing_time_ms: Mapped[int | None] = mapped_column(Integer)  # temps total
    file_hash: Mapped[str | None] = mapped_column(String(64), index=True)   # empreinte SHA-256 du fichier
    duplicate_of: Mapped[int | None] = mapped_column(Integer)              # id de l'original si doublon
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)  # qui l'a importé
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, func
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
    category: Mapped[str | None] = mapped_column(String(50))      # facture, attestation... (plus tard)
    status: Mapped[str] = mapped_column(String(20), default="uploaded")
    processing_time_ms: Mapped[int | None] = mapped_column(Integer)  # pour nos indicateurs
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

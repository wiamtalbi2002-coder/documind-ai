from fastapi import APIRouter

from app.categories import as_public_dict

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
def list_categories():
    """Catalogue des catégories : libellé, famille, icône et champs à afficher."""
    return as_public_dict()
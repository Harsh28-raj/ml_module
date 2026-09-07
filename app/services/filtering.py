from sqlalchemy import or_
from app.config import settings

def get_source_filter(model):
    """
    Returns a SQLAlchemy filter condition based on the DATA_MODE setting.
    If DATA_MODE == "hybrid", it returns records where source is 'real' or 'demo'.
    Otherwise, it forces the query to only match records where `source == DATA_MODE`.
    """
    if settings.DATA_MODE == "hybrid":
        return or_(model.source == "real", model.source == "demo")
    return model.source == settings.DATA_MODE

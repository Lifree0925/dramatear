"""SQLAlchemy 模型；必须在此显式导入，Alembic autogenerate 才能发现。"""

from app.models.card import Card
from app.models.debt import Debt
from app.models.hook import Hook
from app.models.model_service import ModelService
from app.models.project import Project
from app.models.settings import ModelSettings
from app.models.show import Show
from app.models.task import Task
from app.models.template import Template
from app.models.video import Video

__all__ = [
    "Card",
    "Debt",
    "Hook",
    "ModelService",
    "ModelSettings",
    "Project",
    "Show",
    "Task",
    "Template",
    "Video",
]

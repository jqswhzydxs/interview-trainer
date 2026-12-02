"""Metadata registration for migrations. Business code imports its own module models."""

from backend.catalog.models import *
from backend.learning.models import *
from backend.review.models import *
from backend.importer.models import *
from backend.sync.models import *
from backend.ai.models import *
from backend.images.models import *
from backend.resume.models import (  # noqa: F401 - metadata registration
    ResumeDocument,
    ResumeDirectory,
    ResumeQuestion,
    ResumeQuestionImport,
)
from backend.resume.models import ResumeTopic as ResumeAnalysisTopic
from backend.knowledge import models as knowledge_models  # separate metadata; explicit 0010 DDL
from backend.knowledge import path_models  # separate metadata; explicit 0011 DDL

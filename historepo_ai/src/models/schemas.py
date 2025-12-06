from pydantic import BaseModel
from typing import List, Optional

class CommitLegend(BaseModel):
    commit_hash: str
    author: str
    date: str
    message: str
    changes: List[str]

class RepositoryMetadata(BaseModel):
    name: str
    owner: str
    description: Optional[str] = None
    url: str
    stars: int
    forks: int

class AnalysisResult(BaseModel):
    commit_legends: List[CommitLegend]
    repository_metadata: RepositoryMetadata
    insights: List[str]
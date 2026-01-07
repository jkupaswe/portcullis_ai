"""
Agentic Router - Server-side orchestration for sub-agents.

Implements the "Router Pattern" for efficient multi-agent coordination:
- Single MCP interface to VS Code
- Internal routing to specialized sub-agents
- Composite tool execution to minimize round trips
- Async job pattern for long-running analyses
"""
import asyncio
import sys
import time
import hashlib
from typing import Dict, List, Any, Optional, Callable, Awaitable
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import threading

# Job states for async pattern
class JobState(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


@dataclass
class AnalysisJob:
    """Represents an async analysis job."""
    job_id: str
    state: JobState
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    progress: float = 0.0
    message: str = ""
    cancel_requested: bool = False  # Flag to signal cancellation


@dataclass
class SubAgentConfig:
    """Configuration for a specialized sub-agent."""
    name: str
    description: str
    tools: List[str]
    timeout_seconds: int = 60
    priority: int = 0  # Higher = more important


class AgenticRouter:
    """
    Routes requests to specialized sub-agents based on intent.
    
    Implements embedding-guided tool routing to select the most
    relevant subset of tools for each query, keeping context lean.
    
    Sub-Agents:
    1. Graph Analyst - Topology analysis using rustworkx
    2. Git Historian - Temporal analysis of commit history
    3. Risk Assessor - Safety checks and Chesterton's Fence
    4. Legend Generator - LLM-powered narrative creation
    """
    
    # Timeout to prevent exceeding MCP limits
    MAX_TOOL_TIMEOUT = 55  # Leave 5s buffer for network
    
    def __init__(self):
        self._jobs: Dict[str, AnalysisJob] = {}
        self._job_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=4)
        
        # Sub-agent configurations
        self._sub_agents: Dict[str, SubAgentConfig] = {
            "graph_analyst": SubAgentConfig(
                name="Graph Analyst",
                description="Topology analysis, dependency graphs, circular dependencies",
                tools=["get_dependency_metrics", "find_circular_dependencies", "analyze_symbol_impact"],
                timeout_seconds=45,
                priority=2
            ),
            "git_historian": SubAgentConfig(
                name="Git Historian",
                description="Commit history, churn analysis, temporal patterns",
                tools=["get_symbol_evolution", "get_file_history", "get_recent_changes"],
                timeout_seconds=30,
                priority=1
            ),
            "risk_assessor": SubAgentConfig(
                name="Risk Assessor",
                description="Safety checks, Chesterton's Fence, zombie detection",
                tools=["analyze_patch_risk", "check_zombie_pattern", "validate_refactor_safety", "get_chestertons_fences"],
                timeout_seconds=40,
                priority=3
            ),
            "legend_generator": SubAgentConfig(
                name="Legend Generator",
                description="LLM-powered narrative history generation",
                tools=["get_living_legend", "get_file_summary"],
                timeout_seconds=60,
                priority=0
            )
        }
        
        # Intent keywords for routing
        self._intent_keywords: Dict[str, List[str]] = {
            "graph_analyst": ["dependency", "graph", "circular", "cycle", "import", "coupling", "topology"],
            "git_historian": ["history", "evolution", "commit", "change", "when", "who", "author", "timeline"],
            "risk_assessor": ["risk", "safe", "danger", "revert", "zombie", "fence", "refactor", "break"],
            "legend_generator": ["story", "narrative", "legend", "explain", "why", "purpose", "context"]
        }
    
    def route_query(self, query: str, available_tools: List[str]) -> List[str]:
        """
        Route a query to the most relevant subset of tools.
        
        Uses keyword matching for fast routing. In production,
        this would use embeddings for semantic similarity.
        
        Args:
            query: User's natural language query
            available_tools: All tools exposed by the MCP server
            
        Returns:
            Filtered list of relevant tools
        """
        query_lower = query.lower()
        scores: Dict[str, int] = {}
        
        for agent_name, keywords in self._intent_keywords.items():
            score = sum(1 for kw in keywords if kw in query_lower)
            if score > 0:
                scores[agent_name] = score
        
        if not scores:
            # Default to risk assessor for safety
            selected_agent = "risk_assessor"
        else:
            # Select highest scoring agent
            selected_agent = max(scores, key=scores.get)
        
        config = self._sub_agents[selected_agent]
        relevant_tools = [t for t in available_tools if any(
            tool_name in t for tool_name in config.tools
        )]
        
        print(f"[AgenticRouter] Routed to {config.name}: {relevant_tools}", file=sys.stderr)
        return relevant_tools
    
    async def execute_composite_analysis(
        self,
        analysis_type: str,
        parameters: Dict[str, Any],
        tool_handlers: Dict[str, Callable[..., Awaitable[Any]]]
    ) -> Dict[str, Any]:
        """
        Execute a composite analysis that bundles multiple tool calls.
        
        This reduces round trips between client and server by
        executing the full workflow server-side.
        
        Args:
            analysis_type: Type of composite analysis
            parameters: Parameters for the analysis
            tool_handlers: Map of tool names to their async handlers
            
        Returns:
            Aggregated results from all sub-analyses
        """
        composites = {
            "full_safety_check": [
                ("get_symbol_evolution", {"symbol_name": parameters.get("symbol_name")}),
                ("get_chestertons_fences", {"file_path": parameters.get("file_path")}),
                ("analyze_patch_risk", {"file_path": parameters.get("file_path"), "diff_content": parameters.get("diff", "")}),
                ("validate_refactor_safety", {"symbol_name": parameters.get("symbol_name")})
            ],
            "architecture_audit": [
                ("get_dependency_metrics", {}),
                ("get_unstable_symbols", {"threshold": 0.5}),
                ("get_breaking_changes_since", {"since_commit": parameters.get("since_commit", "HEAD~50")})
            ],
            "file_deep_dive": [
                ("get_living_legend", {"file_path": parameters.get("file_path")}),
                ("get_file_history", {"file_path": parameters.get("file_path")}),
                ("predict_change_impact", {"file_path": parameters.get("file_path")})
            ]
        }
        
        if analysis_type not in composites:
            return {"error": f"Unknown composite analysis: {analysis_type}"}
        
        steps = composites[analysis_type]
        results = {}
        errors = []
        
        for tool_name, tool_params in steps:
            if tool_name not in tool_handlers:
                errors.append(f"Tool {tool_name} not available")
                continue
            
            try:
                # Merge default params with step params
                merged_params = {**parameters, **tool_params}
                result = await asyncio.wait_for(
                    tool_handlers[tool_name](merged_params),
                    timeout=self.MAX_TOOL_TIMEOUT / len(steps)
                )
                results[tool_name] = result
            except asyncio.TimeoutError:
                errors.append(f"Tool {tool_name} timed out")
            except Exception as e:
                errors.append(f"Tool {tool_name} failed: {str(e)}")
        
        return {
            "analysis_type": analysis_type,
            "results": results,
            "errors": errors if errors else None,
            "completed_steps": len(results),
            "total_steps": len(steps)
        }
    
    def create_job(self, job_type: str) -> str:
        """Create a new async job and return its ID."""
        job_id = hashlib.sha256(f"{job_type}-{time.time()}".encode()).hexdigest()[:16]
        
        with self._job_lock:
            self._jobs[job_id] = AnalysisJob(
                job_id=job_id,
                state=JobState.PENDING,
                created_at=datetime.now(timezone.utc),
                message=f"Job {job_type} created"
            )
        
        return job_id
    
    def start_job(
        self,
        job_id: str,
        work_fn: Callable[[], Any]
    ):
        """Start executing a job in the background."""
        def run_job():
            with self._job_lock:
                if job_id not in self._jobs:
                    return
                self._jobs[job_id].state = JobState.RUNNING
                self._jobs[job_id].started_at = datetime.now(timezone.utc)
            
            try:
                result = work_fn()
                with self._job_lock:
                    self._jobs[job_id].state = JobState.COMPLETED
                    self._jobs[job_id].completed_at = datetime.now(timezone.utc)
                    self._jobs[job_id].result = result
                    self._jobs[job_id].progress = 1.0
            except Exception as e:
                with self._job_lock:
                    self._jobs[job_id].state = JobState.FAILED
                    self._jobs[job_id].completed_at = datetime.now(timezone.utc)
                    self._jobs[job_id].error = str(e)
        
        self._executor.submit(run_job)
    
    def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get the current status of a job."""
        with self._job_lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            
            return {
                "job_id": job.job_id,
                "state": job.state.value,
                "progress": job.progress,
                "message": job.message,
                "result": job.result if job.state == JobState.COMPLETED else None,
                "error": job.error if job.state == JobState.FAILED else None,
                "elapsed_seconds": (
                    (job.completed_at or datetime.now(timezone.utc)) - job.created_at
                ).total_seconds() if job.started_at else 0
            }
    
    def update_job_progress(self, job_id: str, progress: float, message: str = ""):
        """Update job progress for long-running tasks."""
        with self._job_lock:
            if job_id in self._jobs:
                self._jobs[job_id].progress = progress
                if message:
                    self._jobs[job_id].message = message

    def cancel_job(self, job_id: str) -> bool:
        """Request cancellation of a running job.

        Returns True if the job was found and cancellation was requested.
        The job will check this flag and stop at the next opportunity.
        """
        with self._job_lock:
            job = self._jobs.get(job_id)
            if not job:
                return False

            if job.state in (JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED):
                return False  # Already terminal

            job.cancel_requested = True
            job.state = JobState.CANCELLED
            job.completed_at = datetime.now(timezone.utc)
            job.message = "Cancelled by user"
            print(f"[AgenticRouter] Job {job_id} cancellation requested", file=sys.stderr)
            return True

    def is_job_cancelled(self, job_id: str) -> bool:
        """Check if a job has been cancelled.

        Called by long-running tasks to check if they should stop.
        """
        with self._job_lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            return job.cancel_requested or job.state == JobState.CANCELLED

    def get_active_analysis_progress(self) -> Optional[Dict[str, Any]]:
        """Get the progress of any active analysis job.

        Returns the most recent running 'full_analysis' job's progress,
        or None if no analysis is running.
        """
        with self._job_lock:
            # Find any running full_analysis jobs
            for job in self._jobs.values():
                if job.state == JobState.RUNNING:
                    return {
                        "job_id": job.job_id,
                        "progress": job.progress,
                        "message": job.message
                    }
            # Check for recently completed jobs (within last 5 seconds)
            from datetime import timedelta
            now = datetime.now(timezone.utc)
            for job in self._jobs.values():
                if job.state == JobState.COMPLETED and job.completed_at:
                    if (now - job.completed_at) < timedelta(seconds=5):
                        return {
                            "job_id": job.job_id,
                            "progress": 1.0,
                            "message": "Complete"
                        }
        return None

    def cleanup_old_jobs(self, max_age_seconds: int = 3600):
        """Remove completed/failed jobs older than max_age."""
        now = datetime.now(timezone.utc)
        with self._job_lock:
            to_remove = []
            for job_id, job in self._jobs.items():
                if job.state in (JobState.COMPLETED, JobState.FAILED):
                    age = (now - job.created_at).total_seconds()
                    if age > max_age_seconds:
                        to_remove.append(job_id)

            for job_id in to_remove:
                del self._jobs[job_id]

    def clear_all_jobs(self):
        """Clear all jobs. Called when cache is cleared to reset state."""
        with self._job_lock:
            job_count = len(self._jobs)
            self._jobs.clear()
            print(f"[AgenticRouter] Cleared all {job_count} jobs", file=sys.stderr)


# Global router instance
_router: Optional[AgenticRouter] = None


def get_agentic_router() -> AgenticRouter:
    """Get or create the global agentic router."""
    print(f"[AgenticTools]   Getting Router!", file=sys.stderr)

    global _router
    if _router is None:
        _router = AgenticRouter()
    print(f"[AgenticTools]   Successfully  Router!", file=sys.stderr)

    return _router
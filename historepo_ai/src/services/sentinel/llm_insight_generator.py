"""
LLM Insight Generator - Extracts meaningful context from diffs and commits.

Uses the LLM to understand:
- Why changes were made (from commit messages)
- What patterns indicate risk (from code diffs)
- Historical context that humans would recognize
"""
import sys
import re
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from datetime import datetime, timezone

from services.llm_service import LLMService
from .revert_detector import RevertInfo
from .oscillation_tracker import OscillationMetrics, SymbolChurnRecord


@dataclass
class DiffInsight:
    """Insight extracted from a code diff."""
    change_type: str  # "refactor", "bugfix", "feature", "optimization", "revert"
    risk_indicators: List[str]
    affected_patterns: List[str]  # e.g., "error handling", "concurrency", "caching"
    summary: str
    confidence: float
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "change_type": self.change_type,
            "risk_indicators": self.risk_indicators,
            "affected_patterns": self.affected_patterns,
            "summary": self.summary,
            "confidence": self.confidence
        }


@dataclass
class CommitInsight:
    """Insight extracted from a commit message."""
    intent: str  # "fix", "add", "remove", "refactor", "revert", "hotfix"
    urgency: str  # "critical", "high", "normal", "low"
    referenced_issues: List[str]
    mentioned_reasons: List[str]
    is_breaking: bool
    breaking_reason: Optional[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "intent": self.intent,
            "urgency": self.urgency,
            "referenced_issues": self.referenced_issues,
            "mentioned_reasons": self.mentioned_reasons,
            "is_breaking": self.is_breaking,
            "breaking_reason": self.breaking_reason
        }


@dataclass
class HistoricalRiskInsight:
    """Combined insight about historical risk for a symbol/file."""
    symbol_or_file: str
    risk_level: str  # "critical", "high", "medium", "low", "none"
    risk_score: float
    
    # Key findings
    key_concerns: List[str]
    historical_problems: List[str]
    revert_summary: Optional[str]
    oscillation_summary: Optional[str]
    
    # Recommendations
    recommendations: List[str]
    
    # LLM-generated narrative
    narrative: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol_or_file": self.symbol_or_file,
            "risk_level": self.risk_level,
            "risk_score": self.risk_score,
            "key_concerns": self.key_concerns,
            "historical_problems": self.historical_problems,
            "revert_summary": self.revert_summary,
            "oscillation_summary": self.oscillation_summary,
            "recommendations": self.recommendations,
            "narrative": self.narrative
        }


class LLMInsightGenerator:
    """
    Generates insights from code changes using LLM analysis.
    
    Key capabilities:
    1. Extract intent from commit messages
    2. Identify risk patterns in diffs
    3. Generate human-readable risk narratives
    4. Combine multiple signals into actionable insights
    """
    
    # Keywords that indicate urgency/severity
    CRITICAL_KEYWORDS = {
        "critical", "urgent", "hotfix", "security", "vulnerability",
        "crash", "data loss", "production", "outage", "incident"
    }
    
    HIGH_KEYWORDS = {
        "bug", "fix", "broken", "error", "fail", "issue",
        "regression", "revert", "rollback"
    }
    
    BREAKING_KEYWORDS = {
        "breaking", "incompatible", "migration", "deprecated",
        "removed", "changed api", "signature change"
    }
    
    def __init__(self, llm_service: Optional[LLMService] = None):
        self.llm_service = llm_service
    
    # ==================== Commit Message Analysis ====================
    
    def analyze_commit_message(self, message: str) -> CommitInsight:
        """
        Analyze a commit message to extract intent and context.
        
        Uses pattern matching first, falls back to LLM for complex cases.
        """
        message_lower = message.lower()
        
        # Detect intent
        intent = self._detect_intent(message_lower)
        
        # Detect urgency
        urgency = self._detect_urgency(message_lower)
        
        # Extract referenced issues
        issues = self._extract_issue_references(message)
        
        # Extract reasons
        reasons = self._extract_reasons(message)
        
        # Check for breaking changes
        is_breaking, breaking_reason = self._detect_breaking_change(message_lower)
        
        return CommitInsight(
            intent=intent,
            urgency=urgency,
            referenced_issues=issues,
            mentioned_reasons=reasons,
            is_breaking=is_breaking,
            breaking_reason=breaking_reason
        )
    
    def _detect_intent(self, message: str) -> str:
        """Detect the primary intent of the commit."""
        if any(kw in message for kw in ["revert", "rollback", "undo"]):
            return "revert"
        if any(kw in message for kw in ["hotfix", "urgent fix", "emergency"]):
            return "hotfix"
        if any(kw in message for kw in ["fix", "bug", "issue", "error", "crash"]):
            return "fix"
        if any(kw in message for kw in ["refactor", "cleanup", "reorganize", "restructure"]):
            return "refactor"
        if any(kw in message for kw in ["remove", "delete", "deprecate"]):
            return "remove"
        if any(kw in message for kw in ["add", "feat", "feature", "implement", "new"]):
            return "add"
        return "modify"
    
    def _detect_urgency(self, message: str) -> str:
        """Detect urgency level from message."""
        if any(kw in message for kw in self.CRITICAL_KEYWORDS):
            return "critical"
        if any(kw in message for kw in self.HIGH_KEYWORDS):
            return "high"
        return "normal"
    
    def _extract_issue_references(self, message: str) -> List[str]:
        """Extract issue/ticket references from message."""
        patterns = [
            r'#(\d+)',                    # #123
            r'(?:issue|bug|ticket)\s*#?(\d+)',  # issue #123
            r'[A-Z]+-\d+',                # JIRA-123
            r'GH-\d+'                      # GH-123
        ]
        
        issues = []
        for pattern in patterns:
            matches = re.findall(pattern, message, re.IGNORECASE)
            issues.extend(matches if isinstance(matches[0] if matches else '', str) else [m[0] for m in matches])
        
        return list(set(issues))
    
    def _extract_reasons(self, message: str) -> List[str]:
        """Extract stated reasons from message."""
        reasons = []
        
        # Look for "because", "due to", "caused by" patterns
        reason_patterns = [
            r'because\s+(.+?)(?:\.|$)',
            r'due to\s+(.+?)(?:\.|$)',
            r'caused by\s+(.+?)(?:\.|$)',
            r'to fix\s+(.+?)(?:\.|$)',
            r'to prevent\s+(.+?)(?:\.|$)',
            r'to avoid\s+(.+?)(?:\.|$)'
        ]
        
        for pattern in reason_patterns:
            matches = re.findall(pattern, message, re.IGNORECASE)
            reasons.extend(matches)
        
        return [r.strip() for r in reasons if r.strip()]
    
    def _detect_breaking_change(self, message: str) -> Tuple[bool, Optional[str]]:
        """Detect if commit indicates breaking changes."""
        for kw in self.BREAKING_KEYWORDS:
            if kw in message:
                # Try to extract the reason
                pattern = f'{kw}[:\s]+(.+?)(?:\\.|$)'
                match = re.search(pattern, message, re.IGNORECASE)
                reason = match.group(1).strip() if match else kw
                return True, reason
        
        return False, None
    
    # ==================== Diff Analysis ====================
    
    def analyze_diff(
        self,
        diff_content: str,
        file_path: str,
        commit_message: str
    ) -> DiffInsight:
        """
        Analyze a code diff to extract risk patterns.
        
        Uses heuristics first, optionally enhanced by LLM.
        """
        # Detect change type
        change_type = self._classify_change_type(diff_content, commit_message)
        
        # Identify risk indicators
        risk_indicators = self._identify_risk_indicators(diff_content)
        
        # Identify affected patterns
        patterns = self._identify_affected_patterns(diff_content, file_path)
        
        # Generate summary
        summary = self._generate_diff_summary(
            diff_content, file_path, change_type, risk_indicators
        )
        
        # Calculate confidence
        confidence = self._calculate_diff_confidence(diff_content, risk_indicators)
        
        return DiffInsight(
            change_type=change_type,
            risk_indicators=risk_indicators,
            affected_patterns=patterns,
            summary=summary,
            confidence=confidence
        )
    
    def _classify_change_type(self, diff: str, message: str) -> str:
        """Classify the type of change."""
        message_lower = message.lower()
        
        if "revert" in message_lower:
            return "revert"
        if any(kw in message_lower for kw in ["fix", "bug", "error"]):
            return "bugfix"
        if any(kw in message_lower for kw in ["refactor", "clean", "reorganize"]):
            return "refactor"
        if any(kw in message_lower for kw in ["optim", "perf", "speed", "fast"]):
            return "optimization"
        if any(kw in message_lower for kw in ["add", "feat", "new", "implement"]):
            return "feature"
        
        # Analyze diff content
        additions = diff.count('\n+')
        deletions = diff.count('\n-')
        
        if deletions > additions * 2:
            return "cleanup"
        if additions > deletions * 2:
            return "feature"
        
        return "modification"
    
    def _identify_risk_indicators(self, diff: str) -> List[str]:
        """Identify risk indicators in the diff."""
        indicators = []
        
        # Check for removed safety code
        if re.search(r'^-\s*(try|catch|except|finally|if\s+\w+\s*(is\s+)?None)', diff, re.MULTILINE):
            indicators.append("Removed error handling")
        
        # Check for removed validation
        if re.search(r'^-\s*(assert|validate|check|verify)', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Removed validation")
        
        # Check for removed logging
        if re.search(r'^-\s*(log|print|console\.log|logger)', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Removed logging")
        
        # Check for lock/mutex changes
        if re.search(r'[+-]\s*(lock|mutex|semaphore|synchronized)', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Concurrency changes")
        
        # Check for timeout/delay changes
        if re.search(r'[+-]\s*(sleep|timeout|delay|wait)', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Timing changes")
        
        # Check for API key/secret changes
        if re.search(r'[+-].*(api[_\s]?key|secret|password|token|credential)', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Credential changes")
        
        # Check for database changes
        if re.search(r'[+-]\s*(commit|rollback|transaction|cursor)', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Database transaction changes")
        
        # Check for removed tests
        if re.search(r'^-\s*(def\s+test_|@test|it\(|describe\()', diff, re.MULTILINE | re.IGNORECASE):
            indicators.append("Removed tests")
        
        return indicators
    
    def _identify_affected_patterns(self, diff: str, file_path: str) -> List[str]:
        """Identify what code patterns are affected."""
        patterns = []
        
        # Error handling
        if re.search(r'(try|catch|except|throw|raise)', diff, re.IGNORECASE):
            patterns.append("error_handling")
        
        # Caching
        if re.search(r'(cache|memoize|lru_cache|redis|memcache)', diff, re.IGNORECASE):
            patterns.append("caching")
        
        # Authentication
        if re.search(r'(auth|login|token|jwt|session)', diff, re.IGNORECASE):
            patterns.append("authentication")
        
        # Rate limiting
        if re.search(r'(rate.?limit|throttle|quota)', diff, re.IGNORECASE):
            patterns.append("rate_limiting")
        
        # Database
        if re.search(r'(query|select|insert|update|delete|join)', diff, re.IGNORECASE):
            patterns.append("database")
        
        # API endpoints
        if re.search(r'(@(get|post|put|delete|patch)|route|endpoint)', diff, re.IGNORECASE):
            patterns.append("api_endpoint")
        
        return patterns
    
    def _generate_diff_summary(
        self,
        diff: str,
        file_path: str,
        change_type: str,
        risk_indicators: List[str]
    ) -> str:
        """Generate a human-readable summary of the diff."""
        additions = diff.count('\n+')
        deletions = diff.count('\n-')
        
        summary_parts = [f"A {change_type} in `{file_path}`"]
        
        if additions > 0 or deletions > 0:
            summary_parts.append(f"with +{additions}/-{deletions} lines")
        
        if risk_indicators:
            summary_parts.append(f"involving {', '.join(risk_indicators[:3])}")
        
        return " ".join(summary_parts) + "."
    
    def _calculate_diff_confidence(
        self,
        diff: str,
        risk_indicators: List[str]
    ) -> float:
        """Calculate confidence in the diff analysis."""
        base_confidence = 0.7
        
        # More risk indicators = higher confidence in risk assessment
        if len(risk_indicators) >= 3:
            base_confidence += 0.2
        elif len(risk_indicators) >= 1:
            base_confidence += 0.1
        
        # Longer diffs are harder to analyze
        lines = diff.count('\n')
        if lines > 200:
            base_confidence -= 0.2
        elif lines > 100:
            base_confidence -= 0.1
        
        return max(0.3, min(1.0, base_confidence))
    
    # ==================== Historical Risk Narrative ====================
    
    async def generate_risk_narrative(
        self,
        symbol_or_file: str,
        reverts: List[RevertInfo],
        oscillation: Optional[OscillationMetrics],
        churn_records: List[SymbolChurnRecord],
        graph_context: Optional[Dict[str, Any]] = None
    ) -> HistoricalRiskInsight:
        """
        Generate a comprehensive risk narrative for a symbol or file.
        
        Combines revert history, oscillation data, and graph context
        to produce an actionable risk assessment.
        """
        # Calculate risk score
        risk_score = self._calculate_historical_risk_score(
            reverts, oscillation, churn_records, graph_context
        )
        
        # Determine risk level
        risk_level = self._score_to_level(risk_score)
        
        # Extract key concerns
        concerns = self._extract_key_concerns(
            reverts, oscillation, churn_records, graph_context
        )
        
        # Extract historical problems
        problems = self._extract_historical_problems(reverts)
        
        # Generate summaries
        revert_summary = self._summarize_reverts(reverts) if reverts else None
        oscillation_summary = self._summarize_oscillation(oscillation, churn_records) if oscillation else None
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            risk_level, concerns, reverts, oscillation
        )
        
        # Generate narrative
        if self.llm_service:
            narrative = await self._llm_generate_narrative(
                symbol_or_file, risk_level, concerns, problems,
                revert_summary, oscillation_summary, recommendations
            )
        else:
            narrative = self._generate_fallback_narrative(
                symbol_or_file, risk_level, concerns, problems,
                revert_summary, oscillation_summary
            )
        
        return HistoricalRiskInsight(
            symbol_or_file=symbol_or_file,
            risk_level=risk_level,
            risk_score=risk_score,
            key_concerns=concerns,
            historical_problems=problems,
            revert_summary=revert_summary,
            oscillation_summary=oscillation_summary,
            recommendations=recommendations,
            narrative=narrative
        )
    
    def _calculate_historical_risk_score(
        self,
        reverts: List[RevertInfo],
        oscillation: Optional[OscillationMetrics],
        churn_records: List[SymbolChurnRecord],
        graph_context: Optional[Dict[str, Any]]
    ) -> float:
        """Calculate combined risk score from multiple signals."""
        score = 0.0
        
        # Revert history (0-0.4)
        if reverts:
            revert_score = min(0.4, len(reverts) * 0.15)
            # Recent reverts count more
            recent_reverts = sum(1 for r in reverts if r.is_recent(days=30))
            revert_score += min(0.1, recent_reverts * 0.05)
            score += revert_score
        
        # Oscillation (0-0.3)
        if oscillation:
            osc_score = oscillation.oscillation_index * 0.3
            score += min(0.3, osc_score)
        
        # Churn frequency (0-0.2)
        if churn_records:
            recent_churn = sum(1 for r in churn_records 
                             if r.is_recent_change(days=30))
            churn_score = min(0.2, recent_churn * 0.04)
            score += churn_score
        
        # Graph hotspot (0-0.1)
        if graph_context:
            if graph_context.get("is_hotspot", False):
                score += 0.1
            if graph_context.get("has_circular_deps", False):
                score += 0.05
        
        return min(1.0, score)
    
    def _score_to_level(self, score: float) -> str:
        """Convert risk score to level."""
        if score >= 0.7:
            return "critical"
        elif score >= 0.5:
            return "high"
        elif score >= 0.3:
            return "medium"
        elif score >= 0.1:
            return "low"
        return "none"
    
    def _extract_key_concerns(
        self,
        reverts: List[RevertInfo],
        oscillation: Optional[OscillationMetrics],
        churn_records: List[SymbolChurnRecord],
        graph_context: Optional[Dict[str, Any]]
    ) -> List[str]:
        """Extract key concerns from all signals."""
        concerns = []
        
        if reverts:
            if len(reverts) >= 3:
                concerns.append(f"Reverted {len(reverts)} times - historically problematic")
            elif len(reverts) >= 1:
                concerns.append(f"Has been reverted before")
            
            # Check for recent reverts
            recent = [r for r in reverts if r.is_recent(days=30)]
            if recent:
                concerns.append(f"Recently reverted ({len(recent)} time(s) in last 30 days)")
        
        if oscillation and oscillation.oscillation_index > 0.5:
            concerns.append(f"High oscillation (index: {oscillation.oscillation_index:.2f})")
            if oscillation.is_flapping:
                concerns.append("Code is actively flapping between states")
        
        if churn_records:
            recent_churn = [r for r in churn_records if r.is_recent_change(days=14)]
            if len(recent_churn) >= 3:
                concerns.append(f"Modified {len(recent_churn)} times in last 2 weeks (friction churn)")
        
        if graph_context:
            if graph_context.get("is_hotspot"):
                concerns.append(f"Is a dependency hotspot ({graph_context.get('dependent_count', 0)} dependents)")
            if graph_context.get("has_circular_deps"):
                concerns.append("Involved in circular dependencies")
        
        return concerns
    
    def _extract_historical_problems(self, reverts: List[RevertInfo]) -> List[str]:
        """Extract historical problems from revert reasons."""
        problems = []
        
        for revert in reverts:
            if revert.reason:
                problems.append(f"{revert.timestamp.strftime('%Y-%m-%d')}: {revert.reason}")
        
        return problems[:5]  # Keep top 5
    
    def _summarize_reverts(self, reverts: List[RevertInfo]) -> str:
        """Summarize revert history."""
        if not reverts:
            return ""
        
        count = len(reverts)
        recent = sum(1 for r in reverts if r.is_recent(days=90))
        
        reasons = [r.reason for r in reverts if r.reason]
        common_reasons = list(set(reasons))[:3]
        
        parts = [f"Reverted {count} time(s)"]
        if recent > 0:
            parts.append(f"({recent} in last 90 days)")
        if common_reasons:
            parts.append(f"for: {'; '.join(common_reasons)}")
        
        return " ".join(parts)
    
    def _summarize_oscillation(
        self,
        oscillation: OscillationMetrics,
        churn_records: List[SymbolChurnRecord]
    ) -> str:
        """Summarize oscillation data."""
        parts = [f"Oscillation index: {oscillation.oscillation_index:.2f}"]
        
        if oscillation.is_flapping:
            parts.append("(actively flapping)")
        elif oscillation.oscillation_index > 0.5:
            parts.append("(high volatility)")
        
        if churn_records:
            parts.append(f"with {len(churn_records)} change events tracked")
        
        return " ".join(parts)
    
    def _generate_recommendations(
        self,
        risk_level: str,
        concerns: List[str],
        reverts: List[RevertInfo],
        oscillation: Optional[OscillationMetrics]
    ) -> List[str]:
        """Generate actionable recommendations."""
        recommendations = []
        
        if risk_level in ["critical", "high"]:
            recommendations.append("⚠️ Exercise extreme caution when modifying this code")
            recommendations.append("Review the historical revert reasons before making changes")
        
        if reverts:
            # Check for specific patterns in revert reasons
            reasons_text = " ".join(r.reason or "" for r in reverts).lower()
            
            if "concurrency" in reasons_text or "race" in reasons_text:
                recommendations.append("Previous issues with concurrency - ensure thread safety")
            if "timeout" in reasons_text or "performance" in reasons_text:
                recommendations.append("Previous performance issues - benchmark any changes")
            if "null" in reasons_text or "none" in reasons_text:
                recommendations.append("Previous null/None handling issues - add defensive checks")
        
        if oscillation and oscillation.is_flapping:
            recommendations.append("Code is oscillating - consider reaching team consensus before changes")
            recommendations.append("Check if conflicting requirements are causing the oscillation")
        
        if "dependency hotspot" in " ".join(concerns).lower():
            recommendations.append("High-impact symbol - update all dependents together")
            recommendations.append("Consider adding deprecation warnings before breaking changes")
        
        if not recommendations:
            recommendations.append("Standard code review practices should suffice")
        
        return recommendations
    
    async def _llm_generate_narrative(
        self,
        symbol_or_file: str,
        risk_level: str,
        concerns: List[str],
        problems: List[str],
        revert_summary: Optional[str],
        oscillation_summary: Optional[str],
        recommendations: List[str]
    ) -> str:
        """Use LLM to generate a compelling risk narrative."""
        if not self.llm_service:
            return self._generate_fallback_narrative(
                symbol_or_file, risk_level, concerns, problems,
                revert_summary, oscillation_summary
            )
        
        prompt = f"""You are a senior code reviewer with deep knowledge of this codebase's history.
Generate a concise but compelling "Living Legend" narrative for a developer about to modify this code.

Symbol/File: {symbol_or_file}
Risk Level: {risk_level.upper()}

Key Concerns:
{chr(10).join(f"- {c}" for c in concerns) if concerns else "- None identified"}

Historical Problems:
{chr(10).join(f"- {p}" for p in problems) if problems else "- No recorded issues"}

Revert History: {revert_summary or "No reverts"}

Oscillation Status: {oscillation_summary or "Stable"}

Write a 2-3 paragraph narrative that:
1. Explains WHY this code has this risk level (historical context)
2. Warns about specific past failures that could recur
3. Ends with the most important thing to remember

Be direct and practical. This will be shown to developers in their IDE."""

        try:
            response = await self.llm_service._provider.complete(prompt)
            return response.content.strip()
        except Exception as e:
            print(f"[LLMInsightGenerator] LLM narrative failed: {e}", file=sys.stderr)
            return self._generate_fallback_narrative(
                symbol_or_file, risk_level, concerns, problems,
                revert_summary, oscillation_summary
            )
    
    def _generate_fallback_narrative(
        self,
        symbol_or_file: str,
        risk_level: str,
        concerns: List[str],
        problems: List[str],
        revert_summary: Optional[str],
        oscillation_summary: Optional[str]
    ) -> str:
        """Generate a narrative without LLM."""
        parts = []
        
        # Opening
        if risk_level == "critical":
            parts.append(f"⚠️ **CRITICAL RISK**: `{symbol_or_file}` has a troubled history that demands extreme caution.")
        elif risk_level == "high":
            parts.append(f"🔴 **HIGH RISK**: `{symbol_or_file}` has significant historical issues.")
        elif risk_level == "medium":
            parts.append(f"🟡 **MEDIUM RISK**: `{symbol_or_file}` has some historical concerns.")
        else:
            parts.append(f"🟢 `{symbol_or_file}` appears stable with minimal historical issues.")
        
        # Concerns
        if concerns:
            parts.append("\n\n**Key Concerns:**")
            for c in concerns[:4]:
                parts.append(f"\n- {c}")
        
        # History
        if revert_summary:
            parts.append(f"\n\n**Revert History:** {revert_summary}")
        
        if oscillation_summary:
            parts.append(f"\n\n**Stability:** {oscillation_summary}")
        
        # Problems
        if problems:
            parts.append("\n\n**Past Failures:**")
            for p in problems[:3]:
                parts.append(f"\n- {p}")
        
        return "".join(parts)
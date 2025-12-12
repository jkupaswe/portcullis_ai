"""
Semantic Query Service - High-level API for symbol analysis.

This service provides the user-facing API that accepts human-friendly
queries and returns structured, insightful results.

Key Features:
- Natural language symbol lookup
- Impact analysis with risk scoring
- Dependency visualization data
- Change tracking across commits
"""
import sys
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from datetime import datetime

from models.semantic_anchor import (
    SemanticAnchor, ResolutionContext, ResolvedSymbol,
    SymbolKind, DependencyNode, DependencyEdge,
    InteractionType, SemanticDependencyGraph
)
from services.scip.symbol_resolver import SymbolResolver, SymbolMatch


@dataclass
class ImpactAnalysisResult:
    """Result of analyzing the impact of changing a symbol."""
    symbol: ResolvedSymbol
    risk_level: str  # "critical", "high", "medium", "low", "none"
    risk_score: float  # 0.0 to 1.0
    
    # Dependent counts by type
    direct_dependents: int
    transitive_dependents: int
    
    # Breakdown by interaction type
    instantiations: int
    calls: int
    imports: int
    type_references: int
    
    # Affected files
    affected_files: List[str]
    
    # Risk explanation
    explanation: str
    recommendations: List[str]
    
    # Full dependency graph
    dependency_graph: SemanticDependencyGraph
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol.to_dict(),
            "risk": {
                "level": self.risk_level,
                "score": self.risk_score,
                "explanation": self.explanation,
                "recommendations": self.recommendations
            },
            "dependents": {
                "direct": self.direct_dependents,
                "transitive": self.transitive_dependents,
                "by_type": {
                    "instantiations": self.instantiations,
                    "calls": self.calls,
                    "imports": self.imports,
                    "type_references": self.type_references
                }
            },
            "affected_files": self.affected_files,
            "dependency_graph": self.dependency_graph.to_dict()
        }


class SemanticQueryService:
    """
    High-level service for semantic code queries.
    
    This is the primary interface for the Copilot agent.
    It accepts human-friendly inputs and returns structured insights.
    """
    
    def __init__(
        self,
        scip_index: Dict[str, Any],
        repo_path: str = "."
    ):
        """
        Initialize the query service.
        
        Args:
            scip_index: The SCIP index for the repository
            repo_path: Repository root path
        """
        self.repo_path = repo_path
        self._resolver = SymbolResolver(scip_index, repo_path)
        self._index = scip_index
    
    def find_symbol(
        self,
        name: str,
        kind: Optional[str] = None,
        file_path: Optional[str] = None,
        module: Optional[str] = None
    ) -> Optional[ResolvedSymbol]:
        """
        Find a symbol by human-friendly criteria.
        
        Args:
            name: Symbol name (e.g., "SemanticAwareCompressionEngine")
            kind: Optional kind filter ("class", "function", "method", etc.)
            file_path: Optional file path to narrow search
            module: Optional module path
        
        Returns:
            ResolvedSymbol if found, None otherwise
        """
        symbol_kind = None
        if kind:
            try:
                symbol_kind = SymbolKind(kind.lower())
            except ValueError:
                pass
        
        return self._resolver.resolve(
            name=name,
            kind=symbol_kind,
            file_path=file_path,
            module=module
        )
    
    def analyze_impact(
        self,
        name: str,
        kind: Optional[str] = None,
        file_path: Optional[str] = None
    ) -> Optional[ImpactAnalysisResult]:
        """
        Analyze the impact of changing a symbol.
        
        This is the key method that fixes the "No Risk" false negative.
        It properly resolves the symbol and traces all dependencies.
        
        Args:
            name: Symbol name
            kind: Optional kind filter
            file_path: Optional file path
        
        Returns:
            ImpactAnalysisResult with risk assessment and dependencies
        """
        # Step 1: Resolve the symbol
        resolved = self.find_symbol(name, kind, file_path)
        
        if not resolved:
            print(f"[SemanticQuery] Could not resolve symbol: {name}", file=sys.stderr)
            return None
        
        print(f"[SemanticQuery] Resolved '{name}' to: {resolved.scip_id}", file=sys.stderr)
        print(f"[SemanticQuery] Confidence: {resolved.confidence}", file=sys.stderr)
        
        # Step 2: Build dependency graph
        graph = self._resolver.build_dependency_graph(resolved)
        
        print(f"[SemanticQuery] Found {graph.total_edges} dependencies", file=sys.stderr)
        
        # Step 3: Analyze the edges
        references = self._resolver.find_all_references(resolved)
        
        # Count by type
        instantiations = 0
        calls = 0
        imports = 0
        type_refs = 0
        affected_files = set()
        
        for ref in references:
            if ref["is_definition"]:
                continue
            
            affected_files.add(ref["file"])
            interaction = ref.get("interaction", "unknown")
            
            if interaction == InteractionType.INSTANTIATION.value:
                instantiations += 1
            elif interaction == InteractionType.CALL.value:
                calls += 1
            elif interaction == InteractionType.IMPORT.value:
                imports += 1
            elif interaction == InteractionType.TYPE_REFERENCE.value:
                type_refs += 1
        
        direct_dependents = len([r for r in references if not r["is_definition"]])
        
        # Step 4: Calculate risk
        risk_level, risk_score, explanation, recommendations = self._calculate_risk(
            resolved=resolved,
            direct_dependents=direct_dependents,
            instantiations=instantiations,
            calls=calls,
            imports=imports,
            type_refs=type_refs,
            affected_files=list(affected_files)
        )
        
        return ImpactAnalysisResult(
            symbol=resolved,
            risk_level=risk_level,
            risk_score=risk_score,
            direct_dependents=direct_dependents,
            transitive_dependents=0,  # Would need deeper analysis
            instantiations=instantiations,
            calls=calls,
            imports=imports,
            type_references=type_refs,
            affected_files=list(affected_files),
            explanation=explanation,
            recommendations=recommendations,
            dependency_graph=graph
        )
    
    def _calculate_risk(
        self,
        resolved: ResolvedSymbol,
        direct_dependents: int,
        instantiations: int,
        calls: int,
        imports: int,
        type_refs: int,
        affected_files: List[str]
    ) -> Tuple[str, float, str, List[str]]:
        """Calculate risk level and generate explanation."""
        
        # Base risk from dependent count
        if direct_dependents == 0:
            base_risk = 0.0
        elif direct_dependents <= 2:
            base_risk = 0.2
        elif direct_dependents <= 5:
            base_risk = 0.4
        elif direct_dependents <= 10:
            base_risk = 0.6
        elif direct_dependents <= 20:
            base_risk = 0.8
        else:
            base_risk = 1.0
        
        # Adjust for interaction types
        risk_multiplier = 1.0
        
        # Instantiations are high impact (object creation)
        if instantiations > 0:
            risk_multiplier += 0.1 * min(instantiations, 5)
        
        # Type references indicate API surface
        if type_refs > 0:
            risk_multiplier += 0.05 * min(type_refs, 10)
        
        risk_score = min(base_risk * risk_multiplier, 1.0)
        
        # Determine level
        if risk_score >= 0.8:
            risk_level = "critical"
        elif risk_score >= 0.6:
            risk_level = "high"
        elif risk_score >= 0.4:
            risk_level = "medium"
        elif risk_score >= 0.2:
            risk_level = "low"
        else:
            risk_level = "none"
        
        # Generate explanation
        symbol_name = resolved.display_name or resolved.anchor.name
        explanation_parts = []
        
        if direct_dependents == 0:
            explanation_parts.append(f"'{symbol_name}' has no detected dependencies.")
        else:
            explanation_parts.append(
                f"'{symbol_name}' is used in {direct_dependents} location(s) "
                f"across {len(affected_files)} file(s)."
            )
            
            if instantiations > 0:
                explanation_parts.append(
                    f"It is instantiated {instantiations} time(s), indicating direct usage."
                )
            
            if type_refs > 0:
                explanation_parts.append(
                    f"It appears in {type_refs} type annotation(s), suggesting API surface."
                )
        
        explanation = " ".join(explanation_parts)
        
        # Generate recommendations
        recommendations = []
        
        if risk_level == "critical":
            recommendations.append("Consider creating an alias or adapter before modifying.")
            recommendations.append("Add deprecation warnings before removal.")
            recommendations.append("Update all affected files in the same commit.")
        elif risk_level == "high":
            recommendations.append("Test all affected files after modification.")
            recommendations.append("Consider backward compatibility measures.")
        elif risk_level == "medium":
            recommendations.append("Review usages before making breaking changes.")
        elif risk_level == "low":
            recommendations.append("Standard testing should be sufficient.")
        else:
            recommendations.append("This symbol appears to be safe to modify.")
        
        return risk_level, risk_score, explanation, recommendations
    
    def get_dependents(
        self,
        name: str,
        kind: Optional[str] = None,
        file_path: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Get all symbols that depend on a given symbol.
        
        Returns a list of dependents with interaction details.
        """
        resolved = self.find_symbol(name, kind, file_path)
        if not resolved:
            return []
        
        references = self._resolver.find_all_references(resolved)
        
        # Filter out definitions and format results
        dependents = []
        for ref in references:
            if ref["is_definition"]:
                continue
            
            dependents.append({
                "file": ref["file"],
                "line": ref["line"],
                "interaction": ref.get("interaction", "unknown"),
                "snippet": ref.get("snippet", ""),
                "is_import": ref.get("is_import", False)
            })
        
        return dependents
    
    def search_symbols(
        self,
        query: str,
        kind: Optional[str] = None,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Search for symbols matching a query string.
        
        Useful for exploring the codebase or finding related symbols.
        """
        results = []
        query_lower = query.lower()
        
        for name, matches in self._resolver._symbol_by_name.items():
            if query_lower in name:
                for match in matches[:3]:  # Limit per name
                    if kind:
                        try:
                            if match.kind != SymbolKind(kind.lower()):
                                continue
                        except ValueError:
                            pass
                    
                    results.append({
                        "name": match.display_name,
                        "kind": match.kind.value,
                        "file": match.file_path,
                        "line": match.line_number,
                        "scip_id": match.scip_id
                    })
        
        # Sort by relevance (exact matches first)
        results.sort(key=lambda r: (
            0 if r["name"].lower() == query_lower else 1,
            r["name"]
        ))
        
        return results[:limit]
    
    def get_symbol_info(
        self,
        name: str,
        kind: Optional[str] = None,
        file_path: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Get detailed information about a symbol.
        """
        resolved = self.find_symbol(name, kind, file_path)
        if not resolved:
            return None
        
        references = self._resolver.find_all_references(resolved)
        dependents = [r for r in references if not r["is_definition"]]
        
        return {
            "name": resolved.display_name or resolved.anchor.name,
            "kind": resolved.anchor.kind.value,
            "file": resolved.anchor.file_path,
            "line": resolved.anchor.line_number,
            "scip_id": resolved.scip_id,
            "confidence": resolved.confidence,
            "alternatives": resolved.alternatives,
            "dependent_count": len(dependents),
            "used_in_files": list(set(r["file"] for r in dependents))
        }
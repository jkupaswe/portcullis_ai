"""TypeScript/JavaScript symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_typescript as tstypescript
    HAS_TYPESCRIPT = True
except ImportError:
    HAS_TYPESCRIPT = False
    Language = None


class TypeScriptExtractor(TreeSitterExtractor):
    """Extract symbols from TypeScript/JavaScript code."""
    
    def __init__(self, is_tsx: bool = False):
        self.is_tsx = is_tsx
        super().__init__()
    
    def _get_language(self):
        if not HAS_TYPESCRIPT:
            raise ImportError("tree-sitter-typescript required. Install: pip install tree-sitter-typescript")
        
        if self.is_tsx:
            return Language(tstypescript.language_tsx())
        return Language(tstypescript.language_typescript())
    
    def get_language_name(self) -> str:
        return "tsx" if self.is_tsx else "typescript"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract TypeScript symbols."""
        
        # Functions and methods
        if node.type in ('function_declaration', 'method_definition', 'arrow_function'):
            func_info = self._extract_function(node, code)
            if func_info:
                symbols["functions"].append(func_info)
        
        # Classes
        elif node.type == 'class_declaration':
            class_info = self._extract_class(node, code)
            if class_info:
                symbols["classes"].append(class_info)
        
        # Interfaces
        elif node.type == 'interface_declaration':
            interface_info = self._extract_interface(node, code)
            if interface_info:
                symbols["classes"].append(interface_info)
        
        # Type aliases
        elif node.type == 'type_alias_declaration':
            type_info = self._extract_type_alias(node, code)
            if type_info:
                symbols["classes"].append(type_info)
        
        # Imports
        elif node.type == 'import_statement':
            import_infos = self._extract_import(node, code)
            symbols["imports"].extend(import_infos)
        
        # Constants and variables
        elif node.type == 'lexical_declaration':
            var_infos = self._extract_variables(node, code)
            for var_info in var_infos:
                if var_info.modifiers and 'const' in var_info.modifiers:
                    symbols["constants"].append(var_info)
                else:
                    symbols["variables"].append(var_info)
        
        # Enums
        elif node.type == 'enum_declaration':
            enum_info = self._extract_enum(node, code)
            if enum_info:
                symbols["classes"].append(enum_info)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _extract_function(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract function information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_async = any(child.type == 'async' for child in node.children)
        
        # Extract parameters
        params_node = self._find_child_by_type(node, 'formal_parameters')
        parameters = []
        if params_node:
            for param in params_node.children:
                if param.type == 'identifier':
                    parameters.append(self._get_text(param, code))
                elif param.type == 'required_parameter':
                    param_name = self._find_child_by_type(param, 'identifier')
                    if param_name:
                        parameters.append(self._get_text(param_name, code))
        
        # Extract return type
        return_type = None
        type_annotation = self._find_child_by_type(node, 'type_annotation')
        if type_annotation:
            return_type = self._get_text(type_annotation, code).lstrip(': ')
        
        # Check for export
        is_exported = node.parent and node.parent.type == 'export_statement'
        
        # Check modifiers
        modifiers = set()
        for child in node.children:
            if child.type in ('public', 'private', 'protected', 'static', 'readonly'):
                modifiers.add(child.type)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.FUNCTION,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=parameters,
            return_type=return_type,
            is_async=is_async,
            is_exported=is_exported,
            modifiers=modifiers
        )
    
    def _extract_class(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract class information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = node.parent and node.parent.type == 'export_statement'
        
        # Extract heritage
        bases = []
        heritage = self._find_child_by_type(node, 'class_heritage')
        if heritage:
            for clause in heritage.children:
                if clause.type in ('extends_clause', 'implements_clause'):
                    for child in clause.children:
                        if child.type in ('identifier', 'type_identifier'):
                            bases.append(self._get_text(child, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=bases,
            is_exported=is_exported
        )
    
    def _extract_interface(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract interface information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        is_exported = node.parent and node.parent.type == 'export_statement'
        
        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.INTERFACE,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            is_exported=is_exported
        )
    
    def _extract_type_alias(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract type alias information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None

        is_exported = node.parent and node.parent.type == 'export_statement'

        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.TYPE,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            is_exported=is_exported
        )
    
    def _extract_enum(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract enum information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None

        is_exported = node.parent and node.parent.type == 'export_statement'

        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.ENUM,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            is_exported=is_exported
        )
    
    def _extract_import(self, node, code: str) -> List[SymbolInfo]:
        """Extract import information."""
        imports = []
        
        import_clause = self._find_child_by_type(node, 'import_clause')
        if import_clause:
            # Default import
            identifier = self._find_child_by_type(import_clause, 'identifier')
            if identifier:
                imports.append(SymbolInfo(
                    name=self._get_text(identifier, code),
                    type=SymbolType.IMPORT,
                    line_number=identifier.start_point[0] + 1,
                    column=identifier.start_point[1]
                ))

            # Named imports
            named_imports = self._find_child_by_type(import_clause, 'named_imports')
            if named_imports:
                for spec in self._find_children_by_type(named_imports, 'import_specifier'):
                    name_node = self._find_child_by_type(spec, 'identifier')
                    if name_node:
                        imports.append(SymbolInfo(
                            name=self._get_text(name_node, code),
                            type=SymbolType.IMPORT,
                            line_number=name_node.start_point[0] + 1,
                            column=name_node.start_point[1]
                        ))
        
        return imports
    
    def _extract_variables(self, node, code: str) -> List[SymbolInfo]:
        """Extract variable declarations."""
        variables = []
        
        kind = None
        for child in node.children:
            if child.type in ('const', 'let', 'var'):
                kind = child.type
                break
        
        is_exported = node.parent and node.parent.type == 'export_statement'
        
        for declarator in self._find_children_by_type(node, 'variable_declarator'):
            name_node = self._find_child_by_type(declarator, 'identifier')
            if name_node:
                modifiers = {kind} if kind else set()
                variables.append(SymbolInfo(
                    name=self._get_text(name_node, code),
                    type=SymbolType.CONSTANT if kind == 'const' else SymbolType.VARIABLE,
                    line_number=name_node.start_point[0] + 1,
                    column=name_node.start_point[1],
                    modifiers=modifiers,
                    is_exported=is_exported
                ))
        
        return variables


class JavaScriptExtractor(TypeScriptExtractor):
    """Extract symbols from JavaScript code."""
    
    def __init__(self, is_jsx: bool = False):
        super().__init__(is_tsx=is_jsx)
    
    def get_language_name(self) -> str:
        return "jsx" if self.is_tsx else "javascript"
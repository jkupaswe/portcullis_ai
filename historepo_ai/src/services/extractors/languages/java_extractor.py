"""Java symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional, Set
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_java as tsjava
    HAS_JAVA = True
except ImportError:
    HAS_JAVA = False
    Language = None


class JavaExtractor(TreeSitterExtractor):
    """Extract symbols from Java code."""
    
    def _get_language(self):
        if not HAS_JAVA:
            raise ImportError("tree-sitter-java required. Install: pip install tree-sitter-java")
        return Language(tsjava.language())
    
    def get_language_name(self) -> str:
        return "java"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract Java symbols."""
        
        # Method declarations
        if node.type == 'method_declaration':
            method_info = self._extract_method(node, code)
            if method_info:
                symbols["functions"].append(method_info)
        
        # Constructor declarations
        elif node.type == 'constructor_declaration':
            constructor_info = self._extract_constructor(node, code)
            if constructor_info:
                symbols["functions"].append(constructor_info)
        
        # Class declarations
        elif node.type == 'class_declaration':
            class_info = self._extract_class(node, code)
            if class_info:
                symbols["classes"].append(class_info)
        
        # Interface declarations
        elif node.type == 'interface_declaration':
            interface_info = self._extract_interface(node, code)
            if interface_info:
                symbols["classes"].append(interface_info)
        
        # Enum declarations
        elif node.type == 'enum_declaration':
            enum_info = self._extract_enum(node, code)
            if enum_info:
                symbols["classes"].append(enum_info)
        
        # Import declarations
        elif node.type == 'import_declaration':
            import_info = self._extract_import(node, code)
            if import_info:
                symbols["imports"].append(import_info)
        
        # Field declarations (class-level variables)
        elif node.type == 'field_declaration':
            field_infos = self._extract_fields(node, code)
            for field in field_infos:
                if 'final' in field.modifiers and 'static' in field.modifiers:
                    symbols["constants"].append(field)
                else:
                    symbols["variables"].append(field)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _extract_modifiers(self, node) -> Set[str]:
        """Extract modifiers from a declaration."""
        modifiers = set()
        for child in node.children:
            if child.type == 'modifiers':
                for mod in child.children:
                    if mod.type in ('public', 'private', 'protected', 'static', 
                                   'final', 'abstract', 'synchronized', 'native',
                                   'transient', 'volatile'):
                        modifiers.add(mod.type)
        return modifiers
    
    def _extract_method(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract method information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node)
        
        # Extract return type
        return_type = None
        type_node = None
        for child in node.children:
            if child.type in ('type_identifier', 'void_type', 'generic_type', 
                             'array_type', 'integral_type', 'floating_point_type',
                             'boolean_type'):
                type_node = child
                break
        if type_node:
            return_type = self._get_text(type_node, code)
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(node, 'formal_parameters')
        if params_node:
            for param in params_node.children:
                if param.type == 'formal_parameter':
                    param_name = self._find_child_by_type(param, 'identifier')
                    if param_name:
                        parameters.append(self._get_text(param_name, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.METHOD,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=parameters,
            return_type=return_type,
            modifiers=modifiers,
            is_exported='public' in modifiers
        )

    def _extract_constructor(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract constructor information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None

        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node)

        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(node, 'formal_parameters')
        if params_node:
            for param in params_node.children:
                if param.type == 'formal_parameter':
                    param_name = self._find_child_by_type(param, 'identifier')
                    if param_name:
                        parameters.append(self._get_text(param_name, code))

        return SymbolInfo(
            name=f"{name} (constructor)",
            type=SymbolType.METHOD,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=parameters,
            modifiers=modifiers,
            is_exported='public' in modifiers
        )
    
    def _extract_class(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract class information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node)
        
        # Extract superclass and interfaces
        bases = []
        superclass = self._find_child_by_type(node, 'superclass')
        if superclass:
            type_id = self._find_child_by_type(superclass, 'type_identifier')
            if type_id:
                bases.append(f"extends {self._get_text(type_id, code)}")
        
        interfaces = self._find_child_by_type(node, 'super_interfaces')
        if interfaces:
            for child in interfaces.children:
                if child.type == 'type_identifier':
                    bases.append(f"implements {self._get_text(child, code)}")
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=bases,
            modifiers=modifiers,
            is_exported='public' in modifiers
        )

    def _extract_interface(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract interface information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None

        modifiers = self._extract_modifiers(node)

        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.INTERFACE,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            modifiers=modifiers,
            is_exported='public' in modifiers
        )

    def _extract_enum(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract enum information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None

        modifiers = self._extract_modifiers(node)

        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.ENUM,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            modifiers=modifiers,
            is_exported='public' in modifiers
        )
    
    def _extract_import(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract import information."""
        # Get the full import path
        scoped_id = self._find_child_by_type(node, 'scoped_identifier')
        if scoped_id:
            return SymbolInfo(
                name=self._get_text(scoped_id, code),
                type=SymbolType.IMPORT,
                line_number=scoped_id.start_point[0] + 1,
                column=scoped_id.start_point[1]
            )
        return None

    def _extract_fields(self, node, code: str) -> List[SymbolInfo]:
        """Extract field declarations."""
        fields = []
        modifiers = self._extract_modifiers(node)

        for child in node.children:
            if child.type == 'variable_declarator':
                name_node = self._find_child_by_type(child, 'identifier')
                if name_node:
                    fields.append(SymbolInfo(
                        name=self._get_text(name_node, code),
                        type=SymbolType.VARIABLE,
                        line_number=name_node.start_point[0] + 1,
                        column=name_node.start_point[1],
                        modifiers=modifiers
                    ))

        return fields
"""C# symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional, Set
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_c_sharp as tscsharp
    HAS_CSHARP = True
except ImportError:
    HAS_CSHARP = False
    Language = None


class CSharpExtractor(TreeSitterExtractor):
    """Extract symbols from C# code."""
    
    def _get_language(self):
        if not HAS_CSHARP:
            raise ImportError("tree-sitter-c-sharp required. Install: pip install tree-sitter-c-sharp")
        return Language(tscsharp.language())
    
    def get_language_name(self) -> str:
        return "csharp"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract C# symbols."""
        
        # Method declarations
        if node.type == 'method_declaration':
            method_info = self._extract_method(node, code)
            if method_info:
                symbols["functions"].append(method_info)
        
        # Constructor declarations
        elif node.type == 'constructor_declaration':
            ctor_info = self._extract_constructor(node, code)
            if ctor_info:
                symbols["functions"].append(ctor_info)
        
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
        
        # Struct declarations
        elif node.type == 'struct_declaration':
            struct_info = self._extract_struct(node, code)
            if struct_info:
                symbols["classes"].append(struct_info)
        
        # Enum declarations
        elif node.type == 'enum_declaration':
            enum_info = self._extract_enum(node, code)
            if enum_info:
                symbols["classes"].append(enum_info)
        
        # Record declarations
        elif node.type == 'record_declaration':
            record_info = self._extract_record(node, code)
            if record_info:
                symbols["classes"].append(record_info)
        
        # Namespace declarations
        elif node.type in ('namespace_declaration', 'file_scoped_namespace_declaration'):
            ns_info = self._extract_namespace(node, code)
            if ns_info:
                symbols["classes"].append(ns_info)
        
        # Using directives
        elif node.type == 'using_directive':
            using_info = self._extract_using(node, code)
            if using_info:
                symbols["imports"].append(using_info)
        
        # Field/property declarations
        elif node.type == 'field_declaration':
            self._extract_field(node, code, symbols)
        
        elif node.type == 'property_declaration':
            prop_info = self._extract_property(node, code)
            if prop_info:
                symbols["variables"].append(prop_info)
        
        # Delegate declarations
        elif node.type == 'delegate_declaration':
            delegate_info = self._extract_delegate(node, code)
            if delegate_info:
                symbols["classes"].append(delegate_info)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _extract_modifiers(self, node, code: str) -> Set[str]:
        """Extract modifiers from a declaration."""
        modifiers = set()
        for child in node.children:
            if child.type == 'modifier':
                modifiers.add(self._get_text(child, code))
        return modifiers
    
    def _extract_method(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract method declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node, code)
        
        # Check for async
        is_async = 'async' in modifiers
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(node, 'parameter_list')
        if params_node:
            for param in params_node.children:
                if param.type == 'parameter':
                    param_name = self._find_child_by_type(param, 'identifier')
                    if param_name:
                        parameters.append(self._get_text(param_name, code))
        
        # Extract return type
        return_type = None
        for child in node.children:
            if child.type in ('predefined_type', 'identifier', 'generic_name', 
                              'nullable_type', 'array_type', 'qualified_name'):
                return_type = self._get_text(child, code)
                break
        
        # Check if exported (public)
        is_exported = 'public' in modifiers
        
        return SymbolInfo(
            name=name,
            type=SymbolType.METHOD,
            line_number=node.start_point[0] + 1,
            parameters=parameters,
            return_type=return_type,
            is_async=is_async,
            is_exported=is_exported,
            modifiers=modifiers
        )
    
    def _extract_constructor(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract constructor declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node, code)
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(node, 'parameter_list')
        if params_node:
            for param in params_node.children:
                if param.type == 'parameter':
                    param_name = self._find_child_by_type(param, 'identifier')
                    if param_name:
                        parameters.append(self._get_text(param_name, code))
        
        return SymbolInfo(
            name=f"{name}(constructor)",
            type=SymbolType.METHOD,
            line_number=node.start_point[0] + 1,
            parameters=parameters,
            modifiers=modifiers
        )
    
    def _extract_class(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract class declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node, code)
        
        # Extract base types
        bases = []
        base_list = self._find_child_by_type(node, 'base_list')
        if base_list:
            for child in base_list.children:
                if child.type in ('identifier', 'generic_name', 'qualified_name'):
                    bases.append(self._get_text(child, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1,
            parameters=bases,
            is_exported='public' in modifiers,
            modifiers=modifiers
        )
    
    def _extract_interface(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract interface declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        modifiers = self._extract_modifiers(node, code)
        
        # Extract base interfaces
        bases = []
        base_list = self._find_child_by_type(node, 'base_list')
        if base_list:
            for child in base_list.children:
                if child.type in ('identifier', 'generic_name', 'qualified_name'):
                    bases.append(self._get_text(child, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.INTERFACE,
            line_number=node.start_point[0] + 1,
            parameters=bases,
            modifiers=modifiers
        )
    
    def _extract_struct(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract struct declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1,
            modifiers=self._extract_modifiers(node, code)
        )
    
    def _extract_enum(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract enum declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.ENUM,
            line_number=node.start_point[0] + 1,
            modifiers=self._extract_modifiers(node, code)
        )
    
    def _extract_record(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract record declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        modifiers = self._extract_modifiers(node, code)
        modifiers.add('record')
        
        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1,
            modifiers=modifiers
        )
    
    def _extract_namespace(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract namespace declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            name_node = self._find_child_by_type(node, 'qualified_name')
        
        if not name_node:
            return None
        
        return SymbolInfo(
            name=f"namespace {self._get_text(name_node, code)}",
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_using(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract using directive."""
        # Find the namespace/type being imported
        for child in node.children:
            if child.type in ('identifier', 'qualified_name'):
                return SymbolInfo(
                    name=self._get_text(child, code),
                    type=SymbolType.IMPORT,
                    line_number=node.start_point[0] + 1
                )
        return None
    
    def _extract_field(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract field declaration."""
        modifiers = self._extract_modifiers(node, code)
        is_const = 'const' in modifiers or 'readonly' in modifiers
        
        var_decl = self._find_child_by_type(node, 'variable_declaration')
        if var_decl:
            for child in var_decl.children:
                if child.type == 'variable_declarator':
                    id_node = self._find_child_by_type(child, 'identifier')
                    if id_node:
                        name = self._get_text(id_node, code)
                        if is_const or name.isupper():
                            symbols["constants"].append(SymbolInfo(
                                name=name,
                                type=SymbolType.CONSTANT,
                                line_number=node.start_point[0] + 1,
                                modifiers=modifiers
                            ))
                        else:
                            symbols["variables"].append(SymbolInfo(
                                name=name,
                                type=SymbolType.VARIABLE,
                                line_number=node.start_point[0] + 1,
                                modifiers=modifiers
                            ))
    
    def _extract_property(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract property declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.VARIABLE,
            line_number=node.start_point[0] + 1,
            modifiers=self._extract_modifiers(node, code)
        )
    
    def _extract_delegate(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract delegate declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        modifiers = self._extract_modifiers(node, code)
        modifiers.add('delegate')
        
        return SymbolInfo(
            name=self._get_text(name_node, code),
            type=SymbolType.TYPE,
            line_number=node.start_point[0] + 1,
            modifiers=modifiers
        )
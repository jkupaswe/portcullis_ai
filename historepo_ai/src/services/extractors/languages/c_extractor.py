"""C symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional, Set
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_c as tsc
    HAS_C = True
except ImportError:
    HAS_C = False
    Language = None


class CExtractor(TreeSitterExtractor):
    """Extract symbols from C code."""
    
    def _get_language(self):
        if not HAS_C:
            raise ImportError("tree-sitter-c required. Install: pip install tree-sitter-c")
        return Language(tsc.language())
    
    def get_language_name(self) -> str:
        return "c"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract C symbols."""
        
        # Function definitions
        if node.type == 'function_definition':
            func_info = self._extract_function(node, code)
            if func_info:
                symbols["functions"].append(func_info)
        
        # Function declarations (prototypes)
        elif node.type == 'declaration':
            self._extract_declaration(node, code, symbols)
        
        # Struct definitions
        elif node.type == 'struct_specifier':
            struct_info = self._extract_struct(node, code)
            if struct_info:
                symbols["classes"].append(struct_info)
        
        # Enum definitions
        elif node.type == 'enum_specifier':
            enum_info = self._extract_enum(node, code)
            if enum_info:
                symbols["classes"].append(enum_info)
        
        # Union definitions
        elif node.type == 'union_specifier':
            union_info = self._extract_union(node, code)
            if union_info:
                symbols["classes"].append(union_info)
        
        # Typedef
        elif node.type == 'type_definition':
            typedef_info = self._extract_typedef(node, code)
            if typedef_info:
                symbols["classes"].append(typedef_info)
        
        # Preproc includes
        elif node.type == 'preproc_include':
            include_info = self._extract_include(node, code)
            if include_info:
                symbols["imports"].append(include_info)
        
        # Preproc defines (constants)
        elif node.type == 'preproc_def':
            define_info = self._extract_define(node, code)
            if define_info:
                symbols["constants"].append(define_info)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _extract_function(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract function definition."""
        declarator = self._find_child_by_type(node, 'function_declarator')
        if not declarator:
            decl = self._find_child_by_type(node, 'declarator')
            if decl:
                declarator = self._find_child_by_type(decl, 'function_declarator')
        
        if not declarator:
            return None
        
        # Get function name
        name = None
        for child in declarator.children:
            if child.type == 'identifier':
                name = self._get_text(child, code)
                break
            elif child.type == 'pointer_declarator':
                id_node = self._find_child_by_type(child, 'identifier')
                if id_node:
                    name = self._get_text(id_node, code)
                    break
        
        if not name:
            return None
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(declarator, 'parameter_list')
        if params_node:
            for param in params_node.children:
                if param.type == 'parameter_declaration':
                    param_declarator = self._find_child_by_type(param, 'identifier')
                    if not param_declarator:
                        ptr_decl = self._find_child_by_type(param, 'pointer_declarator')
                        if ptr_decl:
                            param_declarator = self._find_child_by_type(ptr_decl, 'identifier')
                    if param_declarator:
                        parameters.append(self._get_text(param_declarator, code))
        
        # Extract return type
        return_type = None
        for child in node.children:
            if child.type in ('primitive_type', 'type_identifier', 'sized_type_specifier'):
                return_type = self._get_text(child, code)
                break
        
        # Check for static
        modifiers = set()
        storage_spec = self._find_child_by_type(node, 'storage_class_specifier')
        if storage_spec:
            modifiers.add(self._get_text(storage_spec, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.FUNCTION,
            line_number=node.start_point[0] + 1,
            parameters=parameters,
            return_type=return_type,
            modifiers=modifiers
        )
    
    def _extract_declaration(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract variable/function declarations."""
        # Check if it's a function declaration
        for child in node.children:
            if child.type == 'function_declarator':
                name_node = self._find_child_by_type(child, 'identifier')
                if name_node:
                    symbols["functions"].append(SymbolInfo(
                        name=self._get_text(name_node, code),
                        type=SymbolType.FUNCTION,
                        line_number=node.start_point[0] + 1
                    ))
                return
        
        # Check for variable declarations
        init_list = self._find_child_by_type(node, 'init_declarator')
        if init_list:
            id_node = self._find_child_by_type(init_list, 'identifier')
            if id_node:
                name = self._get_text(id_node, code)
                is_const = False
                for child in node.children:
                    if child.type == 'type_qualifier' and self._get_text(child, code) == 'const':
                        is_const = True
                        break
                
                if is_const or name.isupper():
                    symbols["constants"].append(SymbolInfo(
                        name=name,
                        type=SymbolType.CONSTANT,
                        line_number=node.start_point[0] + 1
                    ))
                else:
                    symbols["variables"].append(SymbolInfo(
                        name=name,
                        type=SymbolType.VARIABLE,
                        line_number=node.start_point[0] + 1
                    ))
    
    def _extract_struct(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract struct definition."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        return SymbolInfo(
            name=f"struct {self._get_text(name_node, code)}",
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_enum(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract enum definition."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        return SymbolInfo(
            name=f"enum {self._get_text(name_node, code)}",
            type=SymbolType.ENUM,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_union(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract union definition."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        return SymbolInfo(
            name=f"union {self._get_text(name_node, code)}",
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_typedef(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract typedef definition."""
        # Find the typedef name (usually last identifier)
        type_declarator = self._find_child_by_type(node, 'type_declarator')
        if type_declarator:
            name_node = self._find_child_by_type(type_declarator, 'type_identifier')
            if name_node:
                return SymbolInfo(
                    name=f"typedef {self._get_text(name_node, code)}",
                    type=SymbolType.TYPE,
                    line_number=node.start_point[0] + 1
                )
        return None
    
    def _extract_include(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract #include directive."""
        path_node = self._find_child_by_type(node, 'string_literal')
        if not path_node:
            path_node = self._find_child_by_type(node, 'system_lib_string')
        
        if path_node:
            return SymbolInfo(
                name=self._get_text(path_node, code),
                type=SymbolType.IMPORT,
                line_number=node.start_point[0] + 1
            )
        return None
    
    def _extract_define(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract #define macro."""
        name_node = self._find_child_by_type(node, 'identifier')
        if name_node:
            return SymbolInfo(
                name=self._get_text(name_node, code),
                type=SymbolType.CONSTANT,
                line_number=node.start_point[0] + 1
            )
        return None
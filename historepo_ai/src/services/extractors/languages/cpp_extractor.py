"""C++ symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional, Set
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_cpp as tscpp
    HAS_CPP = True
except ImportError:
    HAS_CPP = False
    Language = None


class CppExtractor(TreeSitterExtractor):
    """Extract symbols from C++ code."""
    
    def _get_language(self):
        if not HAS_CPP:
            raise ImportError("tree-sitter-cpp required. Install: pip install tree-sitter-cpp")
        return Language(tscpp.language())
    
    def get_language_name(self) -> str:
        return "cpp"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract C++ symbols."""
        
        # Function definitions
        if node.type == 'function_definition':
            func_info = self._extract_function(node, code)
            if func_info:
                symbols["functions"].append(func_info)
        
        # Class definitions
        elif node.type == 'class_specifier':
            class_info = self._extract_class(node, code)
            if class_info:
                symbols["classes"].append(class_info)
        
        # Struct definitions
        elif node.type == 'struct_specifier':
            struct_info = self._extract_struct(node, code)
            if struct_info:
                symbols["classes"].append(struct_info)
        
        # Enum definitions
        elif node.type in ('enum_specifier', 'scoped_enum_specifier'):
            enum_info = self._extract_enum(node, code)
            if enum_info:
                symbols["classes"].append(enum_info)
        
        # Namespace definitions
        elif node.type == 'namespace_definition':
            ns_info = self._extract_namespace(node, code)
            if ns_info:
                symbols["classes"].append(ns_info)
        
        # Template declarations
        elif node.type == 'template_declaration':
            self._extract_template(node, code, symbols)
        
        # Using declarations/directives
        elif node.type in ('using_declaration', 'namespace_alias_definition'):
            using_info = self._extract_using(node, code)
            if using_info:
                symbols["imports"].append(using_info)
        
        # Include directives
        elif node.type == 'preproc_include':
            include_info = self._extract_include(node, code)
            if include_info:
                symbols["imports"].append(include_info)
        
        # Variable declarations
        elif node.type == 'declaration':
            self._extract_declaration(node, code, symbols)
        
        # Preproc defines
        elif node.type == 'preproc_def':
            define_info = self._extract_define(node, code)
            if define_info:
                symbols["constants"].append(define_info)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _extract_function(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract function/method definition."""
        declarator = self._find_child_by_type(node, 'function_declarator')
        if not declarator:
            decl = self._find_child_by_type(node, 'declarator')
            if decl:
                declarator = self._find_child_by_type(decl, 'function_declarator')
        
        if not declarator:
            return None
        
        # Get function name (may be qualified)
        name = None
        for child in declarator.children:
            if child.type == 'identifier':
                name = self._get_text(child, code)
                break
            elif child.type == 'qualified_identifier':
                name = self._get_text(child, code)
                break
            elif child.type == 'field_identifier':
                name = self._get_text(child, code)
                break
            elif child.type == 'destructor_name':
                name = self._get_text(child, code)
                break
            elif child.type == 'operator_name':
                name = f"operator{self._get_text(child, code)}"
                break
        
        if not name:
            return None
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(declarator, 'parameter_list')
        if params_node:
            for param in params_node.children:
                if param.type in ('parameter_declaration', 'optional_parameter_declaration'):
                    param_decl = self._find_child_by_type(param, 'identifier')
                    if not param_decl:
                        ptr_decl = self._find_child_by_type(param, 'pointer_declarator')
                        if ptr_decl:
                            param_decl = self._find_child_by_type(ptr_decl, 'identifier')
                        ref_decl = self._find_child_by_type(param, 'reference_declarator')
                        if ref_decl:
                            param_decl = self._find_child_by_type(ref_decl, 'identifier')
                    if param_decl:
                        parameters.append(self._get_text(param_decl, code))
        
        # Extract return type
        return_type = None
        for child in node.children:
            if child.type in ('primitive_type', 'type_identifier', 'qualified_identifier', 
                              'template_type', 'auto'):
                return_type = self._get_text(child, code)
                break
        
        # Check modifiers
        modifiers = set()
        for child in node.children:
            if child.type == 'storage_class_specifier':
                modifiers.add(self._get_text(child, code))
            elif child.type == 'virtual':
                modifiers.add('virtual')
        
        # Check for const qualifier on methods
        if self._find_child_by_type(declarator, 'const'):
            modifiers.add('const')
        
        return SymbolInfo(
            name=name,
            type=SymbolType.FUNCTION,
            line_number=node.start_point[0] + 1,
            parameters=parameters,
            return_type=return_type,
            modifiers=modifiers
        )
    
    def _extract_class(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract class definition."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        
        # Extract base classes
        bases = []
        base_clause = self._find_child_by_type(node, 'base_class_clause')
        if base_clause:
            for child in base_clause.children:
                if child.type == 'type_identifier':
                    bases.append(self._get_text(child, code))
                elif child.type == 'qualified_identifier':
                    bases.append(self._get_text(child, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1,
            parameters=bases
        )
    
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
        
        prefix = "enum class" if node.type == 'scoped_enum_specifier' else "enum"
        return SymbolInfo(
            name=f"{prefix} {self._get_text(name_node, code)}",
            type=SymbolType.ENUM,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_namespace(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract namespace definition."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            # Anonymous namespace
            return SymbolInfo(
                name="namespace <anonymous>",
                type=SymbolType.CLASS,
                line_number=node.start_point[0] + 1
            )
        
        return SymbolInfo(
            name=f"namespace {self._get_text(name_node, code)}",
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_template(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract template declaration."""
        # Find the templated entity
        for child in node.children:
            if child.type == 'function_definition':
                func_info = self._extract_function(child, code)
                if func_info:
                    func_info.modifiers.add('template')
                    symbols["functions"].append(func_info)
            elif child.type == 'class_specifier':
                class_info = self._extract_class(child, code)
                if class_info:
                    class_info.modifiers.add('template')
                    symbols["classes"].append(class_info)
    
    def _extract_using(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract using declaration/directive."""
        return SymbolInfo(
            name=self._get_text(node, code).strip(),
            type=SymbolType.IMPORT,
            line_number=node.start_point[0] + 1
        )
    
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
    
    def _extract_declaration(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract variable declarations."""
        # Check for function declarations
        for child in node.children:
            if child.type == 'function_declarator':
                name_node = self._find_child_by_type(child, 'identifier')
                if not name_node:
                    name_node = self._find_child_by_type(child, 'qualified_identifier')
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
                    if child.type == 'type_qualifier' and self._get_text(child, code) in ('const', 'constexpr'):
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
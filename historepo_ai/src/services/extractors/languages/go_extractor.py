"""Go symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional, Set
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_go as tsgo
    HAS_GO = True
except ImportError:
    HAS_GO = False
    Language = None


class GoExtractor(TreeSitterExtractor):
    """Extract symbols from Go code."""
    
    def _get_language(self):
        if not HAS_GO:
            raise ImportError("tree-sitter-go required. Install: pip install tree-sitter-go")
        return Language(tsgo.language())
    
    def get_language_name(self) -> str:
        return "go"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract Go symbols."""
        
        # Function declarations
        if node.type == 'function_declaration':
            func_info = self._extract_function(node, code)
            if func_info:
                symbols["functions"].append(func_info)
        
        # Method declarations (functions with receivers)
        elif node.type == 'method_declaration':
            method_info = self._extract_method(node, code)
            if method_info:
                symbols["functions"].append(method_info)
        
        # Type declarations (struct, interface, type alias)
        elif node.type == 'type_declaration':
            type_infos = self._extract_types(node, code)
            symbols["classes"].extend(type_infos)
        
        # Import declarations
        elif node.type == 'import_declaration':
            import_infos = self._extract_imports(node, code)
            symbols["imports"].extend(import_infos)
        
        # Constant declarations
        elif node.type == 'const_declaration':
            const_infos = self._extract_consts(node, code)
            symbols["constants"].extend(const_infos)
        
        # Variable declarations
        elif node.type == 'var_declaration':
            var_infos = self._extract_vars(node, code)
            symbols["variables"].extend(var_infos)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _is_exported(self, name: str) -> bool:
        """Check if a name is exported (starts with uppercase)."""
        return len(name) > 0 and name[0].isupper()
    
    def _extract_function(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract function information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(node, 'parameter_list')
        if params_node:
            for param in params_node.children:
                if param.type == 'parameter_declaration':
                    for child in param.children:
                        if child.type == 'identifier':
                            parameters.append(self._get_text(child, code))
        
        # Extract return type
        return_type = None
        result_node = self._find_child_by_type(node, 'result')
        if result_node:
            return_type = self._get_text(result_node, code)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.FUNCTION,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=parameters,
            return_type=return_type,
            is_exported=self._is_exported(name)
        )
    
    def _extract_method(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract method information (function with receiver)."""
        name_node = self._find_child_by_type(node, 'field_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        
        # Extract receiver type
        receiver_type = None
        receiver = self._find_child_by_type(node, 'parameter_list')
        if receiver:
            for child in receiver.children:
                if child.type == 'parameter_declaration':
                    type_node = self._find_child_by_type(child, 'type_identifier')
                    if type_node:
                        receiver_type = self._get_text(type_node, code)
                        break
                    pointer_type = self._find_child_by_type(child, 'pointer_type')
                    if pointer_type:
                        receiver_type = self._get_text(pointer_type, code)
                        break
        
        # Extract parameters (second parameter list)
        parameters = []
        param_lists = self._find_children_by_type(node, 'parameter_list')
        if len(param_lists) > 1:
            params_node = param_lists[1]
            for param in params_node.children:
                if param.type == 'parameter_declaration':
                    for child in param.children:
                        if child.type == 'identifier':
                            parameters.append(self._get_text(child, code))
        
        # Extract return type
        return_type = None
        result_node = self._find_child_by_type(node, 'result')
        if result_node:
            return_type = self._get_text(result_node, code)
        
        full_name = f"({receiver_type}).{name}" if receiver_type else name
        
        return SymbolInfo(
            name=full_name,
            type=SymbolType.METHOD,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=parameters,
            return_type=return_type,
            is_exported=self._is_exported(name)
        )
    
    def _extract_types(self, node, code: str) -> List[SymbolInfo]:
        """Extract type declarations."""
        types = []
        
        for child in node.children:
            if child.type == 'type_spec':
                name_node = self._find_child_by_type(child, 'type_identifier')
                if not name_node:
                    continue
                
                name = self._get_text(name_node, code)
                
                # Determine type kind
                type_kind = SymbolType.TYPE
                for type_child in child.children:
                    if type_child.type == 'struct_type':
                        type_kind = SymbolType.CLASS
                        break
                    elif type_child.type == 'interface_type':
                        type_kind = SymbolType.INTERFACE
                        break
                
                types.append(SymbolInfo(
                    name=name,
                    type=type_kind,
                    line_number=name_node.start_point[0] + 1,
                    column=name_node.start_point[1],
                    is_exported=self._is_exported(name)
                ))
        
        return types
    
    def _extract_imports(self, node, code: str) -> List[SymbolInfo]:
        """Extract import declarations."""
        imports = []
        
        for child in node.children:
            if child.type == 'import_spec':
                path_node = self._find_child_by_type(child, 'interpreted_string_literal')
                if path_node:
                    path = self._get_text(path_node, code).strip('"')
                    
                    # Check for alias
                    alias = None
                    alias_node = self._find_child_by_type(child, 'package_identifier')
                    if alias_node:
                        alias = self._get_text(alias_node, code)
                    
                    name = f"{alias} = {path}" if alias else path
                    imports.append(SymbolInfo(
                        name=name,
                        type=SymbolType.IMPORT,
                        line_number=path_node.start_point[0] + 1,
                        column=path_node.start_point[1]
                    ))
            
            elif child.type == 'import_spec_list':
                # Multiple imports
                for spec in child.children:
                    if spec.type == 'import_spec':
                        path_node = self._find_child_by_type(spec, 'interpreted_string_literal')
                        if path_node:
                            path = self._get_text(path_node, code).strip('"')
                            imports.append(SymbolInfo(
                                name=path,
                                type=SymbolType.IMPORT,
                                line_number=path_node.start_point[0] + 1,
                                column=path_node.start_point[1]
                            ))
        
        return imports
    
    def _extract_consts(self, node, code: str) -> List[SymbolInfo]:
        """Extract constant declarations."""
        consts = []
        
        for child in node.children:
            if child.type == 'const_spec':
                for name_node in child.children:
                    if name_node.type == 'identifier':
                        name = self._get_text(name_node, code)
                        consts.append(SymbolInfo(
                            name=name,
                            type=SymbolType.CONSTANT,
                            line_number=name_node.start_point[0] + 1,
                            column=name_node.start_point[1],
                            is_exported=self._is_exported(name)
                        ))
        
        return consts
    
    def _extract_vars(self, node, code: str) -> List[SymbolInfo]:
        """Extract variable declarations."""
        variables = []
        
        for child in node.children:
            if child.type == 'var_spec':
                for name_node in child.children:
                    if name_node.type == 'identifier':
                        name = self._get_text(name_node, code)
                        variables.append(SymbolInfo(
                            name=name,
                            type=SymbolType.VARIABLE,
                            line_number=name_node.start_point[0] + 1,
                            column=name_node.start_point[1],
                            is_exported=self._is_exported(name)
                        ))
        
        return variables
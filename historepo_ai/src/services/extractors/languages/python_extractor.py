"""Python symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_python as tspython
    HAS_PYTHON = True
except ImportError:
    HAS_PYTHON = False
    Language = None


class PythonExtractor(TreeSitterExtractor):
    """Extract symbols from Python code."""
    
    def _get_language(self):
        if not HAS_PYTHON:
            raise ImportError("tree-sitter-python required. Install: pip install tree-sitter-python")
        return Language(tspython.language())
    
    def get_language_name(self) -> str:
        return "python"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract Python symbols."""
        
        # Function definitions
        if node.type in ('function_definition', 'async_function_definition'):
            func_info = self._extract_function(node, code)
            if func_info:
                symbols["functions"].append(func_info)
        
        # Class definitions
        elif node.type == 'class_definition':
            class_info = self._extract_class(node, code)
            if class_info:
                symbols["classes"].append(class_info)
        
        # Imports
        elif node.type in ('import_statement', 'import_from_statement'):
            import_infos = self._extract_import(node, code)
            symbols["imports"].extend(import_infos)
        
        # Top-level assignments
        elif node.type == 'expression_statement' and node.parent and node.parent.type == 'module':
            assignment = self._find_child_by_type(node, 'assignment')
            if assignment:
                var_info = self._extract_variable(assignment, code)
                if var_info:
                    if var_info.name.isupper():
                        symbols["constants"].append(var_info)
                    else:
                        symbols["variables"].append(var_info)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _extract_function(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract function/method information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_async = node.type == 'async_function_definition'
        
        # Extract parameters
        params_node = self._find_child_by_type(node, 'parameters')
        parameters = []
        if params_node:
            for param in params_node.children:
                if param.type == 'identifier':
                    parameters.append(self._get_text(param, code))
                elif param.type in ('typed_parameter', 'default_parameter'):
                    param_name = self._find_child_by_type(param, 'identifier')
                    if param_name:
                        parameters.append(self._get_text(param_name, code))
        
        # Extract return type
        return_type = None
        type_node = self._find_child_by_type(node, 'type')
        if type_node:
            return_type = self._get_text(type_node, code)
        
        # Extract docstring
        docstring = None
        body = self._find_child_by_type(node, 'block')
        if body and body.children:
            first_stmt = body.children[0]
            if first_stmt.type == 'expression_statement':
                string_node = self._find_child_by_type(first_stmt, 'string')
                if string_node:
                    docstring = self._get_text(string_node, code).strip('"\' ')
        
        return SymbolInfo(
            name=name,
            type=SymbolType.FUNCTION,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=parameters,
            return_type=return_type,
            is_async=is_async,
            docstring=docstring
        )
    
    def _extract_class(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract class information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        
        # Extract base classes
        bases = []
        arg_list = self._find_child_by_type(node, 'argument_list')
        if arg_list:
            for arg in arg_list.children:
                if arg.type == 'identifier':
                    bases.append(self._get_text(arg, code))
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=name_node.start_point[0] + 1,
            column=name_node.start_point[1],
            parameters=bases
        )
    
    def _extract_import(self, node, code: str) -> List[SymbolInfo]:
        """Extract import information."""
        imports = []
        
        if node.type == 'import_statement':
            for child in node.children:
                if child.type == 'dotted_name':
                    imports.append(SymbolInfo(
                        name=self._get_text(child, code),
                        type=SymbolType.IMPORT,
                        line_number=child.start_point[0] + 1,
                        column=child.start_point[1]
                    ))

        elif node.type == 'import_from_statement':
            module_node = self._find_child_by_type(node, 'dotted_name')
            module_name = self._get_text(module_node, code) if module_node else ""

            for child in node.children:
                if child.type == 'dotted_name' and child != module_node:
                    import_name = self._get_text(child, code)
                    full_name = f"from {module_name}: {import_name}" if module_name else import_name
                    imports.append(SymbolInfo(
                        name=full_name,
                        type=SymbolType.IMPORT,
                        line_number=child.start_point[0] + 1,
                        column=child.start_point[1]
                    ))
        
        return imports
    
    def _extract_variable(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract variable/constant information."""
        left = self._find_child_by_type(node, 'identifier')
        if not left:
            return None

        return SymbolInfo(
            name=self._get_text(left, code),
            type=SymbolType.VARIABLE,
            line_number=left.start_point[0] + 1,
            column=left.start_point[1]
        )
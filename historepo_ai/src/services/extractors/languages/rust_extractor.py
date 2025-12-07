"""Rust symbol extractor using Tree-sitter."""
from typing import Dict, List, Optional, Set
from ..tree_sitter_extractor import TreeSitterExtractor
from ..base_extractor import SymbolInfo, SymbolType

try:
    from tree_sitter import Language
    import tree_sitter_rust as tsrust
    HAS_RUST = True
except ImportError:
    HAS_RUST = False
    Language = None


class RustExtractor(TreeSitterExtractor):
    """Extract symbols from Rust code."""
    
    def _get_language(self):
        if not HAS_RUST:
            raise ImportError("tree-sitter-rust required. Install: pip install tree-sitter-rust")
        return Language(tsrust.language())
    
    def get_language_name(self) -> str:
        return "rust"
    
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Extract Rust symbols."""
        
        # Function definitions
        if node.type == 'function_item':
            func_info = self._extract_function(node, code)
            if func_info:
                symbols["functions"].append(func_info)
        
        # Struct definitions
        elif node.type == 'struct_item':
            struct_info = self._extract_struct(node, code)
            if struct_info:
                symbols["classes"].append(struct_info)
        
        # Enum definitions
        elif node.type == 'enum_item':
            enum_info = self._extract_enum(node, code)
            if enum_info:
                symbols["classes"].append(enum_info)
        
        # Trait definitions
        elif node.type == 'trait_item':
            trait_info = self._extract_trait(node, code)
            if trait_info:
                symbols["classes"].append(trait_info)
        
        # Impl blocks
        elif node.type == 'impl_item':
            impl_info = self._extract_impl(node, code)
            if impl_info:
                symbols["classes"].append(impl_info)
        
        # Type aliases
        elif node.type == 'type_item':
            type_info = self._extract_type_alias(node, code)
            if type_info:
                symbols["classes"].append(type_info)
        
        # Use statements (imports)
        elif node.type == 'use_declaration':
            import_infos = self._extract_use(node, code)
            symbols["imports"].extend(import_infos)
        
        # Constants
        elif node.type == 'const_item':
            const_info = self._extract_const(node, code)
            if const_info:
                symbols["constants"].append(const_info)
        
        # Static variables
        elif node.type == 'static_item':
            static_info = self._extract_static(node, code)
            if static_info:
                symbols["variables"].append(static_info)
        
        # Mod declarations
        elif node.type == 'mod_item':
            mod_info = self._extract_mod(node, code)
            if mod_info:
                symbols["classes"].append(mod_info)
        
        # Recurse
        for child in node.children:
            self._traverse_tree(child, code, symbols)
    
    def _has_pub_modifier(self, node) -> bool:
        """Check if node has pub visibility modifier."""
        for child in node.children:
            if child.type == 'visibility_modifier':
                return True
        return False
    
    def _is_async(self, node) -> bool:
        """Check if function is async."""
        for child in node.children:
            if child.type == 'async':
                return True
        return False
    
    def _extract_function(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract function information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        is_async = self._is_async(node)
        
        # Extract parameters
        parameters = []
        params_node = self._find_child_by_type(node, 'parameters')
        if params_node:
            for param in params_node.children:
                if param.type == 'parameter':
                    pattern = self._find_child_by_type(param, 'identifier')
                    if pattern:
                        parameters.append(self._get_text(pattern, code))
                elif param.type == 'self_parameter':
                    parameters.append('self')
        
        # Extract return type
        return_type = None
        for child in node.children:
            if child.type == 'return_type' or child.type == '->':
                # Get the type after ->
                idx = node.children.index(child)
                if idx + 1 < len(node.children):
                    type_node = node.children[idx + 1] if child.type == '->' else child
                    if type_node.type != 'block':
                        return_type = self._get_text(type_node, code)
                break
        
        modifiers = set()
        if is_async:
            modifiers.add('async')
        if self._find_child_by_type(node, 'unsafe'):
            modifiers.add('unsafe')
        
        return SymbolInfo(
            name=name,
            type=SymbolType.FUNCTION,
            line_number=node.start_point[0] + 1,
            parameters=parameters,
            return_type=return_type,
            is_async=is_async,
            is_exported=is_exported,
            modifiers=modifiers
        )
    
    def _extract_struct(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract struct information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported
        )
    
    def _extract_enum(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract enum information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.ENUM,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported
        )
    
    def _extract_trait(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract trait information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.INTERFACE,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported
        )
    
    def _extract_impl(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract impl block information."""
        # Find what type this impl is for
        type_node = self._find_child_by_type(node, 'type_identifier')
        if not type_node:
            # Could be impl for a generic type
            generic = self._find_child_by_type(node, 'generic_type')
            if generic:
                type_node = self._find_child_by_type(generic, 'type_identifier')
        
        if not type_node:
            return None
        
        type_name = self._get_text(type_node, code)
        
        # Check if it's a trait impl
        trait_name = None
        for child in node.children:
            if child.type == 'type_identifier' and child != type_node:
                # This might be the trait
                if self._find_child_by_type(node, 'for'):
                    trait_name = self._get_text(child, code)
                    break
        
        if trait_name:
            name = f"impl {trait_name} for {type_name}"
        else:
            name = f"impl {type_name}"
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1
        )
    
    def _extract_type_alias(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract type alias information."""
        name_node = self._find_child_by_type(node, 'type_identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.TYPE,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported
        )
    
    def _extract_use(self, node, code: str) -> List[SymbolInfo]:
        """Extract use statement (imports)."""
        imports = []
        
        # Get the full use path
        use_tree = self._find_child_by_type(node, 'use_tree') or \
                   self._find_child_by_type(node, 'scoped_identifier')
        
        if use_tree:
            path = self._get_text(use_tree, code)
            imports.append(SymbolInfo(
                name=path,
                type=SymbolType.IMPORT,
                line_number=node.start_point[0] + 1,
                is_exported=self._has_pub_modifier(node)
            ))
        
        return imports
    
    def _extract_const(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract constant information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        return SymbolInfo(
            name=name,
            type=SymbolType.CONSTANT,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported
        )
    
    def _extract_static(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract static variable information."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        modifiers = set(['static'])
        if self._find_child_by_type(node, 'mutable_specifier'):
            modifiers.add('mut')
        
        return SymbolInfo(
            name=name,
            type=SymbolType.VARIABLE,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported,
            modifiers=modifiers
        )
    
    def _extract_mod(self, node, code: str) -> Optional[SymbolInfo]:
        """Extract module declaration."""
        name_node = self._find_child_by_type(node, 'identifier')
        if not name_node:
            return None
        
        name = self._get_text(name_node, code)
        is_exported = self._has_pub_modifier(node)
        
        return SymbolInfo(
            name=f"mod {name}",
            type=SymbolType.CLASS,
            line_number=node.start_point[0] + 1,
            is_exported=is_exported
        )
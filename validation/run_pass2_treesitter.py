#!/usr/bin/env python3
"""
Pass 2: Tree-sitter Only Analysis
Parse target files with tree-sitter independently (no Portcullis pipeline code).
"""
import json
import os
import re

import tree_sitter_python as tspython
from tree_sitter import Language, Parser

PY_LANGUAGE = Language(tspython.language())
parser = Parser(PY_LANGUAGE)

BASE_DIR = '/home/user/portcullis_ai/historepo_ai/src'

TARGET_FILES = [
    'services/temporal/dependency_tracker.py',
    'services/graph/dependency_graph.py',
    'services/scip/python_scip_extractor.py',
    'services/graph/syntactic_context_classifier.py',
    'services/temporal/breaking_change_detector.py',
]


def analyze_file_treesitter(file_path):
    with open(file_path, 'rb') as f:
        source = f.read()
    tree = parser.parse(source)

    symbols = []
    imports = []
    calls = []
    inheritance = []
    decorators = []
    type_annotations = []
    assignments = []

    def walk(node, class_context=None):
        # Class definitions
        if node.type == 'class_definition':
            name_node = node.child_by_field_name('name')
            cls_name = name_node.text.decode() if name_node else '?'
            symbols.append({
                'type': 'class', 'name': cls_name,
                'line': node.start_point[0] + 1
            })
            # Superclasses
            superclasses = node.child_by_field_name('superclasses')
            if superclasses:
                for child in superclasses.children:
                    if child.type in ('identifier', 'attribute'):
                        inheritance.append({
                            'class_name': cls_name,
                            'base': child.text.decode(),
                            'line': child.start_point[0] + 1,
                        })
            # Recurse into class body with class context
            body = node.child_by_field_name('body')
            if body:
                for child in body.children:
                    walk(child, class_context=cls_name)
            return

        # Function definitions
        if node.type in ('function_definition', 'async_function_definition'):
            name_node = node.child_by_field_name('name')
            func_name = name_node.text.decode() if name_node else '?'
            if class_context:
                symbols.append({
                    'type': 'method', 'name': func_name,
                    'line': node.start_point[0] + 1,
                    'class': class_context,
                })
            else:
                symbols.append({
                    'type': 'function', 'name': func_name,
                    'line': node.start_point[0] + 1,
                })

            # Return type annotation
            ret = node.child_by_field_name('return_type')
            if ret:
                type_annotations.append({
                    'kind': 'return_type',
                    'text': ret.text.decode(),
                    'line': ret.start_point[0] + 1,
                    'function': func_name,
                })

            # Parameter type annotations
            params = node.child_by_field_name('parameters')
            if params:
                for p in params.children:
                    if p.type == 'typed_parameter':
                        type_node = p.child_by_field_name('type')
                        if type_node:
                            type_annotations.append({
                                'kind': 'parameter_type',
                                'text': type_node.text.decode(),
                                'line': type_node.start_point[0] + 1,
                                'function': func_name,
                            })
                    elif p.type == 'typed_default_parameter':
                        type_node = p.child_by_field_name('type')
                        if type_node:
                            type_annotations.append({
                                'kind': 'parameter_type',
                                'text': type_node.text.decode(),
                                'line': type_node.start_point[0] + 1,
                                'function': func_name,
                            })

        # Decorators
        if node.type == 'decorator':
            decorators.append({
                'text': node.text.decode(),
                'line': node.start_point[0] + 1,
            })

        # Imports
        if node.type in ('import_statement', 'import_from_statement'):
            imports.append({
                'text': node.text.decode(),
                'line': node.start_point[0] + 1,
            })

        # Calls
        if node.type == 'call':
            func = node.child_by_field_name('function')
            if func:
                calls.append({
                    'text': func.text.decode(),
                    'line': node.start_point[0] + 1,
                })

        # Recurse (skip already-recursed class bodies)
        if node.type != 'class_definition':
            for child in node.children:
                walk(child, class_context)

    walk(tree.root_node)
    return symbols, imports, calls, inheritance, decorators, type_annotations


def parse_import(import_text):
    """Parse import text to extract module and imported names."""
    result = {'module': '', 'names': [], 'is_relative': False}

    # from X import Y, Z
    m = re.match(r'from\s+(\.+)?(\S*)\s+import\s+(.+)', import_text)
    if m:
        dots = m.group(1) or ''
        module = m.group(2)
        names_str = m.group(3)
        result['is_relative'] = len(dots) > 0
        result['module'] = dots + module
        # Parse names (handle "(" multiline ")" and "as" aliases)
        names_str = names_str.strip().strip('()')
        for name in re.split(r',\s*', names_str):
            name = name.strip()
            if not name or name == '\\':
                continue
            # Handle "X as Y"
            parts = name.split(' as ')
            result['names'].append(parts[0].strip())
        return result

    # import X
    m = re.match(r'import\s+(.+)', import_text)
    if m:
        modules = m.group(1)
        for mod in re.split(r',\s*', modules):
            parts = mod.strip().split(' as ')
            result['module'] = parts[0].strip()
        return result

    return result


def resolve_module_to_file(module_path, source_file, is_relative=False):
    """Try to resolve a Python module path to a target file."""
    # Strip leading dots for relative imports
    dots = 0
    clean_module = module_path
    while clean_module.startswith('.'):
        dots += 1
        clean_module = clean_module[1:]

    # For relative imports, start from source file directory
    if dots > 0 or is_relative:
        source_parts = source_file.split('/')
        # Go up 'dots' directories
        base_parts = source_parts[:-(dots)]  # remove file name + (dots-1) dirs
        if clean_module:
            module_parts = clean_module.split('.')
            candidate = '/'.join(base_parts + module_parts)
        else:
            candidate = '/'.join(base_parts)
    else:
        module_parts = module_path.split('.')
        candidate = '/'.join(module_parts)

    # Check: is this a target file?
    for tf in TARGET_FILES:
        tf_module = tf.replace('/', '.').replace('.py', '')
        cand_module = candidate.replace('/', '.')

        if tf.startswith(candidate + '.py') or tf.startswith(candidate + '/'):
            return tf
        if cand_module == tf_module:
            return tf
        # Check if candidate is a package containing the target
        if tf.startswith(candidate.rstrip('/') + '/'):
            return tf

    # Direct file check
    if candidate + '.py' in TARGET_FILES:
        return candidate + '.py'

    return None


# Analyze all target files
all_data = {}
for tf in TARGET_FILES:
    full_path = os.path.join(BASE_DIR, tf)
    symbols, imports, calls, inheritance, decorators, type_annotations = analyze_file_treesitter(full_path)
    all_data[tf] = {
        'symbols': symbols,
        'imports': imports,
        'calls': calls,
        'inheritance': inheritance,
        'decorators': decorators,
        'type_annotations': type_annotations,
    }

# Build definition map: name -> (file, type)
definition_map = {}
for tf, data in all_data.items():
    for sym in data['symbols']:
        key = sym['name']
        if key not in definition_map:
            definition_map[key] = []
        definition_map[key].append({
            'file': tf,
            'type': sym['type'],
            'line': sym['line'],
        })

# Build cross-file edges
cross_file_edges = []

for tf, data in all_data.items():
    # 1. Import relationships
    for imp in data['imports']:
        parsed = parse_import(imp['text'])
        target_file = resolve_module_to_file(
            parsed['module'], tf, parsed.get('is_relative', False)
        )

        if target_file and target_file != tf and target_file in TARGET_FILES:
            for name in parsed['names']:
                # Verify the name is actually defined in the target file
                if name in definition_map:
                    for defn in definition_map[name]:
                        if defn['file'] == target_file:
                            cross_file_edges.append({
                                'source_file': tf,
                                'source_symbol': name,
                                'source_line': imp['line'],
                                'target_file': target_file,
                                'target_symbol': name,
                                'relationship': 'import',
                            })

            if not parsed['names']:
                # Plain import of module
                cross_file_edges.append({
                    'source_file': tf,
                    'source_symbol': parsed['module'].split('.')[-1],
                    'source_line': imp['line'],
                    'target_file': target_file,
                    'target_symbol': parsed['module'].split('.')[-1],
                    'relationship': 'import',
                })

    # 2. Inheritance relationships
    for inh in data['inheritance']:
        base = inh['base'].split('.')[-1]  # Handle qualified names
        if base in definition_map:
            for defn in definition_map[base]:
                if defn['file'] != tf and defn['type'] == 'class':
                    cross_file_edges.append({
                        'source_file': tf,
                        'source_symbol': inh['class_name'],
                        'source_line': inh['line'],
                        'target_file': defn['file'],
                        'target_symbol': base,
                        'relationship': 'inheritance',
                    })

    # 3. Calls to symbols defined in other target files
    for call in data['calls']:
        call_name = call['text'].split('.')[-1].split('(')[0]  # Get base name
        # Also check if it's a qualified call like ClassName.method()
        parts = call['text'].split('.')

        for part in [call_name] + parts:
            part = part.strip('()')
            if part in definition_map:
                for defn in definition_map[part]:
                    if defn['file'] != tf:
                        rel = 'call'
                        if defn['type'] == 'class':
                            rel = 'instantiation'
                        cross_file_edges.append({
                            'source_file': tf,
                            'source_symbol': call['text'],
                            'source_line': call['line'],
                            'target_file': defn['file'],
                            'target_symbol': part,
                            'relationship': rel,
                        })

    # 4. Type annotations referencing other target file symbols
    for ta in data['type_annotations']:
        # Extract type names from annotations
        type_text = ta['text']
        # Find all identifiers in the type annotation
        type_names = re.findall(r'\b([A-Z]\w+)\b', type_text)
        for tn in type_names:
            if tn in definition_map:
                for defn in definition_map[tn]:
                    if defn['file'] != tf and defn['type'] == 'class':
                        rel = 'type_reference'
                        if ta['kind'] == 'parameter_type':
                            rel = 'parameter_type'
                        elif ta['kind'] == 'return_type':
                            rel = 'return_type'
                        cross_file_edges.append({
                            'source_file': tf,
                            'source_symbol': f"{ta.get('function', '?')}:{ta['kind']}",
                            'source_line': ta['line'],
                            'target_file': defn['file'],
                            'target_symbol': tn,
                            'relationship': rel,
                        })

# Deduplicate edges
seen = set()
unique_edges = []
for e in cross_file_edges:
    key = (e['source_file'], e['source_symbol'], e['source_line'],
           e['target_file'], e['target_symbol'], e['relationship'])
    if key not in seen:
        seen.add(key)
        unique_edges.append(e)

# Flatten symbols for output
all_symbols = []
for tf, data in all_data.items():
    for sym in data['symbols']:
        entry = {
            'file': tf,
            'name': sym['name'],
            'type': sym['type'],
            'line': sym['line'],
        }
        if 'class' in sym:
            entry['class'] = sym['class']
        all_symbols.append(entry)

result = {
    'pass': 'Pass 2: Tree-sitter Only',
    'symbols': all_symbols,
    'cross_file_edges': unique_edges,
    'stats': {
        'total_symbols': len(all_symbols),
        'total_cross_file_edges': len(unique_edges),
        'symbols_per_file': {},
        'edges_per_source_file': {},
    },
    'limitations': [
        'Tree-sitter cannot resolve which definition a call targets across files',
        'Name-based matching may produce false positives for common names',
        'Dynamic calls, re-exports, and getattr() are missed',
        'Conditional imports may be partially captured',
        'Type annotations inside strings (forward refs) are missed',
    ],
}

for sym in all_symbols:
    f = sym['file']
    result['stats']['symbols_per_file'][f] = result['stats']['symbols_per_file'].get(f, 0) + 1
for e in unique_edges:
    f = e['source_file']
    result['stats']['edges_per_source_file'][f] = result['stats']['edges_per_source_file'].get(f, 0) + 1

with open('/home/user/portcullis_ai/validation/pass2_treesitter_only.json', 'w') as f:
    json.dump(result, f, indent=2)

print(f"=== Pass 2 Results ===")
print(f"Total symbols: {len(all_symbols)}")
print(f"Total cross-file edges: {len(unique_edges)}")
print(f"\nSymbols per file:")
for f, count in result['stats']['symbols_per_file'].items():
    print(f"  {f}: {count}")
print(f"\nEdges per source file:")
for f, count in result['stats']['edges_per_source_file'].items():
    print(f"  {f}: {count}")
print(f"\nAll edges:")
for e in unique_edges:
    print(f"  [{e['relationship']}] {e['source_file']}:{e['source_line']} "
          f"{e['source_symbol']} -> {e['target_file']} {e['target_symbol']}")

; Python import binding extraction queries.
; Validated against tree-sitter-python grammar.
;
; Captures: @import.module, @import.name, @import.original, @import.module_as_name
; Processing: Group by parent import_from_statement / import_statement node.

; from module import name
(import_from_statement
  module_name: (dotted_name) @import.module
  name: (dotted_name (identifier) @import.name))

; from module import Name as Alias
(import_from_statement
  module_name: (dotted_name) @import.module
  name: (aliased_import
    name: (dotted_name) @import.original
    alias: (identifier) @import.name))

; from . import name (bare relative)
; from .utils import logger (dotted relative)
; Both use (relative_import) as module_name node.
(import_from_statement
  module_name: (relative_import) @import.module
  name: (dotted_name (identifier) @import.name))

; from .module import Name as Alias (relative, aliased)
(import_from_statement
  module_name: (relative_import) @import.module
  name: (aliased_import
    name: (dotted_name) @import.original
    alias: (identifier) @import.name))

; import module
(import_statement
  name: (dotted_name) @import.module_as_name)

; import module as alias
(import_statement
  name: (aliased_import
    name: (dotted_name) @import.module
    alias: (identifier) @import.name))

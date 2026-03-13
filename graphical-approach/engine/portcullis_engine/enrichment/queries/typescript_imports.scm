; TypeScript/JavaScript import binding extraction queries.
; Validated against tree-sitter-typescript (TSX) grammar.
;
; Captures: @import.module, @import.name, @import.original
; Processing: Group by parent import_statement node.

; Named import with alias: import { Name as Alias } from 'module'
(import_statement
  (import_clause
    (named_imports
      (import_specifier
        name: (identifier) @import.original
        alias: (identifier) @import.name)))
  source: (string (string_fragment) @import.module))

; Named import without alias: import { Name } from 'module'
(import_statement
  (import_clause
    (named_imports
      (import_specifier
        name: (identifier) @import.name)))
  source: (string (string_fragment) @import.module))

; Default import: import Name from 'module'
(import_statement
  (import_clause
    (identifier) @import.name)
  source: (string (string_fragment) @import.module))

; Namespace import: import * as Name from 'module'
(import_statement
  (import_clause
    (namespace_import
      (identifier) @import.name))
  source: (string (string_fragment) @import.module))

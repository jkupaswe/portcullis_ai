; TypeScript import binding extraction queries.
; Validated against tree-sitter-typescript grammar.
; Also used for JavaScript (.js/.jsx) and TSX (.tsx) files.
;
; Captures: @import.module, @import.name, @import.original
; Processing: Group by parent import_statement node.
;
; CRITICAL: Aliased pattern MUST precede non-aliased.
; Tree-sitter matches top-down; if the non-aliased pattern fires
; first on `import { Foo as Bar }`, it captures Foo as @import.name.

; import { Foo as Bar } from './bar'  — aliased named import (FIRST)
(import_statement
  (import_clause
    (named_imports
      (import_specifier
        name: (identifier) @import.original
        alias: (identifier) @import.name)))
  source: (string (string_fragment) @import.module))

; import { Foo } from './bar'  — non-aliased named import
(import_statement
  (import_clause
    (named_imports
      (import_specifier
        name: (identifier) @import.name)))
  source: (string (string_fragment) @import.module))

; import Default from './bar'  — default import
(import_statement
  (import_clause
    (identifier) @import.name)
  source: (string (string_fragment) @import.module))

; import * as Ns from './bar'  — namespace import
(import_statement
  (import_clause
    (namespace_import
      (identifier) @import.name))
  source: (string (string_fragment) @import.module))

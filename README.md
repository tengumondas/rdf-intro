# Notebooks

## IES4 — owl2Shacl local changes

### Inference control in `rdf_validate`
Added an `inference` parameter (default `"none"`) so validation behaviour is explicit rather than assumed. Accepts `"rdfs"`, `"owlrl"`, `"both"`, or `"none"`.

### Severity defaulting to `Warning`
Added `sh:severity sh:Warning` across generated shapes so validation reports issues without hard failures instead of pyshacl defaulting to `sh:Violation`.
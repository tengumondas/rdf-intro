# Notebooks

## IES4 — owl2Shacl local changes

Licensing for IES4 owl2Shacl - https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

Branch to pull IES4 - https://github.com/Semantic-partners/IES4/tree/feature/owl2shacl

Will look into raising PR on the fork. TBD On other details. 

### Inference control in `rdf_validate`
Added an `inference` parameter (default `"none"`) so validation behaviour is explicit rather than assumed. Accepts `"rdfs"`, `"owlrl"`, `"both"`, or `"none"`.

### Severity defaulting to `Warning`
Added `sh:severity sh:Warning` across generated shapes so validation reports issues without hard failures instead of pyshacl defaulting to `sh:Violation`.
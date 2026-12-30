# Planted bugs

A check that never failed proves nothing. Every rule in sections A to G of `RULES.md` has at least one bug here that its check must catch. `tools/bugs` runs them; its first lines say how a patch looks. Make one with `git diff > spec/bugs/A3-torn-record.patch`, then add the header.

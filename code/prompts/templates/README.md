# Prompt Templates

This subdirectory contains all prompt templates we used through the whole study.

`cloze.txt` and `cloze_lib.txt` are the templates used for *LLM-Based Variant Generation* (Section 3.3), the `cloze_lib.txt` is for the *Dependency Constraint* task only which we mention in the paper.

`inject-bug.txt` is the template used to implant *IsoBugs* for baseline benchmark construction in Section 4.1

`adapt.txt`, `infill.txt` and `debug.txt` are templates for adaptation evaluation (for code with *CtxBugs*, without *CtxBugs* and code with *IsoBugs* respectively). The first and third are exactly the same, while for code without *CtxBugs*, we add instruction to infill the `<INFILL>` tokens.

`adapt-cot.txt` is the template for eliciting LLMs' explanations for adaptation.

# Manuals folder

**The three manuals in this folder are synthetic sample documents written for this
project.** They describe a reciprocating air compressor (`MAN-CMP-01.md`), a
centrifugal process pump (`MAN-PMP-02.md`) and a helical gearbox (`MAN-GBX-03.md`).
They were written to exercise the parser and the evaluation, not by a manufacturer,
and they are not safe to use as maintenance procedures for real equipment.

They are here so that a clean clone starts and evaluates without any private data.

## Replace them with your own

1. Delete or move the three sample files (keep this README, it is skipped by the loader).
2. Drop your own `.md` or `.pdf` manuals in this folder.
3. Restart the backend, or set `MANUALS_DIR` to a folder outside the repository:

   ```bash
   MANUALS_DIR=/path/to/real/manuals uvicorn app.main:app
   ```

4. Re-tune the refusal threshold for the new corpus: `eval/run_eval.py` reports the
   risk-coverage curve, and `config.json` holds the number the service uses.

If the folder is empty or missing, the app stops with a message that says exactly
this, instead of a traceback.

## Markdown format (best supported)

```markdown
---
id: MAN-XXX-01
title: Name As It Should Appear In A Citation
category: Compressors
purpose: One sentence on what this manual covers
tools: dial indicator, infrared thermometer
ppe: safety glasses, hearing protection
---

## Page 1
### Safety
- One safety rule per bullet.

### Inspection steps: short title
1. One step per numbered line.

### Possible causes: short title
- Cause title — plain explanation of why it causes the symptom.

### When to stop and escalate
- The condition that means stop and call someone.
```

* `## Page N` starts a page. The page number is what a citation shows, so keep it
  the same as the printed page number in the original document.
* `### Safety`, `### Possible causes: ...`, `### Inspection steps: ...` and
  `### When to stop and escalate` are recognised headings; anything else is stored
  as a note and shown verbatim.
* `Title — plain explanation` (em dash or `" - "`) is what splits a cause into its
  title and its explanation.

## PDF format

PDFs are read page by page with page numbers preserved. Section typing is
*attempted* from short lines that begin with one of the four headings above; where
the PDF does not expose that text as its own line, the passage is stored untyped and
shown word for word under "Relevant passages from your documents". Page citations
stay exact either way. README section 4 explains the effect of that degradation.

# Live chat sketch acceptance

`capture.py` reads an existing saved sketch through the running product. It does
not mock HTTP responses or start model generation. Screenshots are direct browser
captures, with no image substitutions or post-processing.

Install Playwright Python in a separate virtual environment and use the system
Chromium executable. For a saved revision with a parent:

```bash
python docs/technical/evidence/chat-sketches/capture.py \
  --chat-url "$CHAT_URL" \
  --sketch-id "$SKETCH_ID" \
  --compare
```

The script checks image loading, page overflow, hidden technical identifiers,
keyboard zoom/reset, reopening the saved record, pair/overlay comparison and
keyboard movement of the comparison boundary. It captures the real UI at 1440 px
in light/dark themes and at 390 px in light theme. `browser-checks.json` records
measured image widths and compact scaling. Model/source correctness still needs
independent assessment of the saved graph and source evidence.

The optional helper depends on Playwright Python; it does not add that dependency
to the backend runtime or ordinary backend CI.

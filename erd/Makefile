# Builds ERD_Group_6.pdf. Screens need PyQt6: `uv venv .venv && uv pip install --python .venv/bin/python PyQt6`.
PY ?= .venv/bin/python
OUT = ERD_Group_6.pdf
SCREEN_SOURCES = $(wildcard ../app/ui/*.ui) ../app/theme.py

$(OUT): report.tex diagrams/erd.pdf diagrams/schema.png screens/png/Login.png
	pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null
	pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null
	cp report.pdf $(OUT)

screens/png/Login.png: screens/render_screens.py $(SCREEN_SOURCES)
	QT_QPA_PLATFORM=offscreen $(PY) screens/render_screens.py

# The relation schema diagram is drawn from the SQL, so it always matches it.
diagrams/schema.png: diagrams/render_schema.py prototype/PROTOTYPE_schema.sql
	QT_QPA_PLATFORM=offscreen $(PY) diagrams/render_schema.py

# The ERD is drawn in draw.io (diagrams/erd.drawio); this exports it. Needs the drawio desktop app.
diagrams/erd.pdf: diagrams/erd.drawio
	drawio -x -f pdf --crop -o diagrams/erd.pdf diagrams/erd.drawio

# Open one screen live with the app theme, e.g. `make show S=Dashboard`
show:
	$(PY) screens/render_screens.py --show $(S)

# ERD, SQL schema, schema.png and report must describe the same database
verify:
	python3 -I verify_erd.py

# Proves verify_erd.py catches mistakes: breaks every element one way at a time (about 2 minutes)
test-verifier:
	python3 -I test_verify_erd.py

test: verify
	python3 -I prototype/PROTOTYPE_scenarios_test.py
	QT_QPA_PLATFORM=offscreen $(PY) screens/test_screens.py

.PHONY: show test verify test-verifier

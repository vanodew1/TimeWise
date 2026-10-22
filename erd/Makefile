# Builds ERD_Group_X.pdf. Screens need PyQt6: `uv venv .venv && uv pip install --python .venv/bin/python PyQt6`.
PY ?= .venv/bin/python
OUT = ERD_Group_X.pdf
UI = $(wildcard screens/ui/*.ui)

$(OUT): report.tex diagrams/erd.pdf diagrams/schema.pdf screens/png/Login.png
	pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null
	pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null
	cp report.pdf $(OUT)

screens/png/Login.png: screens/render_screens.py $(UI)
	QT_QPA_PLATFORM=offscreen $(PY) screens/render_screens.py

diagrams/erd.pdf: diagrams/erd.tex
	cd diagrams && pdflatex -interaction=nonstopmode -halt-on-error erd.tex >/dev/null

diagrams/schema.pdf: diagrams/build_schema.py prototype/PROTOTYPE_schema.sql
	cd diagrams && python3 -I build_schema.py && pdflatex -interaction=nonstopmode -halt-on-error schema.tex >/dev/null

# Open one screen live with the app theme, e.g. `make show S=Dashboard`
show:
	$(PY) screens/render_screens.py --show $(S)

test:
	python3 -I prototype/PROTOTYPE_scenarios_test.py
	QT_QPA_PLATFORM=offscreen $(PY) screens/test_screens.py

.PHONY: show test
